from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
import os
import sqlite3
import sys
import wave
from contextlib import closing
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any

from project_config import get_value, load_project_config, resolve_path


PROJECT_ROOT = Path(__file__).resolve().parent
DECODE_IMAGE_PATH = PROJECT_ROOT / "third_party" / "wechat-decrypt" / "decode_image.py"
THIRD_PARTY_DIR = DECODE_IMAGE_PATH.parent


def load_decode_image() -> ModuleType:
    spec = importlib.util.spec_from_file_location("wechat_decode_image", DECODE_IMAGE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载图片解密模块: {DECODE_IMAGE_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def scan_image_candidates(attach_dir: Path) -> dict[str, int]:
    total = 0
    v2 = 0
    v1 = 0
    legacy = 0
    if not attach_dir.exists():
        return {"total": 0, "v2": 0, "v1": 0, "legacy": 0}
    for path in attach_dir.glob("*/*/Img/*.dat"):
        total += 1
        try:
            with path.open("rb") as handle:
                header = handle.read(6)
        except OSError:
            continue
        if header == b"\x07\x08V2\x08\x07":
            v2 += 1
        elif header == b"\x07\x08V1\x08\x07":
            v1 += 1
        else:
            legacy += 1
    return {"total": total, "v2": v2, "v1": v1, "legacy": legacy}


def find_v2_ciphertext(attach_dir: Path) -> bytes | None:
    for path in attach_dir.glob("*/*/Img/*.dat"):
        try:
            with path.open("rb") as handle:
                data = handle.read(31)
        except OSError:
            continue
        if data[:6] == b"\x07\x08V2\x08\x07" and len(data) >= 31:
            return data[15:31]
    return None


def try_image_key_from_process(attach_dir: Path) -> str | bytes | None:
    ciphertext = find_v2_ciphertext(attach_dir)
    if ciphertext is None:
        return None
    if str(THIRD_PARTY_DIR) not in sys.path:
        sys.path.insert(0, str(THIRD_PARTY_DIR))
    try:
        import find_image_key
    except Exception:
        return None
    find_image_key.print = lambda *args, **kwargs: None
    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            for pid in find_image_key.get_wechat_pids():
                key = find_image_key.scan_memory_for_aes_key(pid, ciphertext)
                if key:
                    return key
    except Exception:
        return None
    return None


def recover_images(
    attach_dir: Path,
    output_dir: Path,
    *,
    aes_key: str | None,
    xor_key: int,
    force: bool,
    dry_run: bool,
) -> dict[str, Any]:
    scan = scan_image_candidates(attach_dir)
    if dry_run:
        return {"mode": "dry_run", **scan, "aes_key_available": bool(aes_key)}
    if scan["v2"] and not aes_key and not (scan["v1"] or scan["legacy"]):
        raise RuntimeError(
            "缓存全部为 V2 图片，但当前进程没有图片 AES key；"
            "请从 a-login 加载对应环境变量，或使用 --try-image-key。"
        )
    decoder = load_decode_image()
    result = decoder.decode_all_dats(
        str(attach_dir),
        str(output_dir),
        aes_key=aes_key,
        xor_key=xor_key,
        force=force,
        progress_every=200,
    )
    return {"mode": "recover", **result, "aes_key_available": bool(aes_key)}


def iter_media_databases(decrypted_dir: Path) -> list[Path]:
    return sorted((decrypted_dir / "message").glob("media_*.db"))


def scan_voice_candidates(decrypted_dir: Path) -> dict[str, int]:
    rows = 0
    db_errors = 0
    db_files = iter_media_databases(decrypted_dir)
    for path in db_files:
        try:
            with closing(sqlite3.connect(path)) as conn:
                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='VoiceInfo'"
                ).fetchone()
                if exists:
                    rows += int(conn.execute("SELECT COUNT(*) FROM VoiceInfo").fetchone()[0])
        except sqlite3.DatabaseError:
            db_errors += 1
    return {"databases": len(db_files), "voice_rows": rows, "db_errors": db_errors}


def decode_voice_blob(voice_data: bytes, output_path: Path) -> int:
    try:
        import pysilk
    except ImportError as exc:
        raise RuntimeError("批量恢复语音需要可选依赖: pip install silk-python") from exc
    data = bytes(voice_data)
    silk_data = data[1:] if data[:1] == b"\x02" else data
    inp = io.BytesIO(silk_data)
    out = io.BytesIO()
    pysilk.decode(inp, out, 24000)
    pcm = out.getvalue()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    with wave.open(str(temp_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(24000)
        handle.writeframes(pcm)
    temp_path.replace(output_path)
    return len(pcm)


def recover_voices(
    decrypted_dir: Path,
    output_dir: Path,
    *,
    force: bool,
    dry_run: bool,
) -> dict[str, Any]:
    scan = scan_voice_candidates(decrypted_dir)
    if dry_run:
        return {"mode": "dry_run", **scan}
    try:
        import pysilk  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("批量恢复语音需要可选依赖: pip install silk-python") from exc
    decoded = 0
    skipped = 0
    failed = 0
    seen: set[tuple[str, int, int]] = set()
    for db_path in iter_media_databases(decrypted_dir):
        try:
            with closing(sqlite3.connect(db_path)) as conn:
                name_map = {
                    int(rowid): str(user_name or "")
                    for rowid, user_name in conn.execute("SELECT rowid, user_name FROM Name2Id")
                }
                rows = conn.execute(
                    "SELECT chat_name_id, create_time, local_id, voice_data "
                    "FROM VoiceInfo ORDER BY create_time, local_id"
                )
                for chat_name_id, create_time, local_id, voice_data in rows:
                    username = name_map.get(int(chat_name_id or 0), "unknown")
                    identity = (username, int(local_id or 0), int(create_time or 0))
                    if identity in seen:
                        skipped += 1
                        continue
                    seen.add(identity)
                    chat_hash = hashlib.sha256(username.encode("utf-8")).hexdigest()[:16]
                    stamp = datetime.fromtimestamp(int(create_time or 0)).strftime("%Y%m%d_%H%M%S")
                    target = output_dir / chat_hash / f"{stamp}_{int(local_id or 0)}.wav"
                    if target.exists() and not force:
                        skipped += 1
                        continue
                    try:
                        decode_voice_blob(bytes(voice_data or b""), target)
                        decoded += 1
                    except Exception:
                        failed += 1
        except sqlite3.DatabaseError:
            failed += 1
    return {
        "mode": "recover",
        **scan,
        "decoded": decoded,
        "skipped": skipped,
        "failed": failed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="批量恢复微信图片和语音媒体。")
    parser.add_argument("--kind", choices=["images", "voices", "all"], default="images")
    parser.add_argument("--dry-run", action="store_true", help="只统计候选，不写媒体文件。")
    parser.add_argument("--force", action="store_true", help="覆盖已恢复文件。")
    parser.add_argument("--try-image-key", action="store_true", help="从已运行微信进程临时提取图片 AES key；不打印不落盘。")
    parser.add_argument("--attach-dir", type=Path)
    parser.add_argument("--decrypted-dir", type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()

    config = load_project_config(require=True)
    attach_dir = args.attach_dir or resolve_path(config, "media.attach_dir")
    decrypted_dir = args.decrypted_dir or resolve_path(config, "paths.decrypted_dir")
    output_dir = args.output_dir or resolve_path(config, "paths.media_output_dir")
    image_key_env = str(get_value(config, "media.image_aes_key_env", "WECHAT_IMAGE_AES_KEY"))
    image_key = os.environ.get(image_key_env, "").strip() or None
    image_key_source = "environment" if image_key else "none"
    if not image_key and args.try_image_key and args.kind in {"images", "all"}:
        image_key = try_image_key_from_process(attach_dir)
        image_key_source = "process" if image_key else "none"
    xor_key = int(get_value(config, "media.image_xor_key", 136))

    result: dict[str, Any] = {
        "schema_version": 1,
        "run_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "dry_run": args.dry_run,
    }
    if args.kind in {"images", "all"}:
        result["images"] = recover_images(
            attach_dir,
            output_dir / "图片",
            aes_key=image_key,
            xor_key=xor_key,
            force=args.force,
            dry_run=args.dry_run,
        )
        result["images"]["aes_key_source"] = image_key_source
    if args.kind in {"voices", "all"}:
        result["voices"] = recover_voices(
            decrypted_dir,
            output_dir / "语音",
            force=args.force,
            dry_run=args.dry_run,
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "媒体恢复_latest.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
