from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import build_priority_chat_corpus as corpus_builder
import build_topic_viewpoint_index as topic_builder
from project_config import get_value, load_project_config, resolve_path


_CONFIG = load_project_config()
DEFAULT_PRIORITY_JSON = resolve_path(_CONFIG, "paths.priority_list_file")
DEFAULT_OUT_DIR = resolve_path(_CONFIG, "paths.priority_dir")
DEFAULT_EXPORT_DIR = DEFAULT_OUT_DIR / "exports"
DEFAULT_RUN_DIR = DEFAULT_OUT_DIR / "批处理记录"

_LEGACY_PRIORITY_ORDER = [
    "Claude code 训练营第三期",
    "Claude code 训练营第二期",
    "西西酱和她的朋友们2群",
    "西西酱的跨境交流群",
    "【AI】通往AGI之路🌈",
    "【AI】智见未来-AI应用交流",
    "【SEO】Emma的外贸SEO&GEO增长社",
    "大琇的海外营销小屋",
    "【独立站】WordPress Bricks builder交流群",
    "【AI】孟健-OpenClaw实践者社区",
    "Yoga的（季度）跨境操盘手实战圈",
    "跨境百人行",
    "Terry的 AI Agent学习群",
    "dontbesilent 聊赚钱的群",
    "【AI】 清华姜学长AI学习交流群",
    "【联盟】独立站Affiliate VIP （2）韦恩",
    "海外红人营销交流群",
    "王师傅海外营销训练营",
    "海外本地化内容训练营",
    "2026 磊哥出海圈",
]
PRIORITY_ORDER = [str(item) for item in get_value(_CONFIG, "chat.priority_names", [])] or _LEGACY_PRIORITY_ORDER

PHASES = {
    "phase1": set(PRIORITY_ORDER[:8]),
    "phase2": set(PRIORITY_ORDER[8:12]),
    "phase3": set(PRIORITY_ORDER[12:16]),
    "phase4": set(PRIORITY_ORDER[16:]),
}


def md_cell(value: object) -> str:
    return str(value or "").replace("\n", " ").replace("|", r"\|")


def load_priority_rows(path: Path) -> list[dict[str, object]]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError(f"priority json must be a list: {path}")
    return [row for row in rows if row.get("matched")]


def priority_key(row: dict[str, object]) -> tuple[int, int, str]:
    wanted = str(row.get("wanted_name") or row.get("name") or "")
    try:
        order = PRIORITY_ORDER.index(wanted)
    except ValueError:
        order = len(PRIORITY_ORDER)
    return order, int(row.get("message_count") or 0), wanted


def select_rows(
    rows: list[dict[str, object]],
    phase: str,
    limit: int | None,
    only: list[str] | None = None,
) -> list[dict[str, object]]:
    rows = sorted(rows, key=priority_key)
    if only:
        needles = [item.lower() for item in only]
        rows = [
            row
            for row in rows
            if any(
                needle in str(row.get("wanted_name") or row.get("name") or "").lower()
                or needle in str(row.get("name") or row.get("wanted_name") or "").lower()
                for needle in needles
            )
        ]
    if phase != "all":
        allowed = PHASES[phase]
        rows = [row for row in rows if str(row.get("wanted_name") or "") in allowed]
    if limit is not None:
        rows = rows[:limit]
    return rows


def find_export_summary(export_dir: Path, chat_id: str) -> dict[str, object] | None:
    for path in sorted(export_dir.glob("*_导出信息.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("chat") == chat_id:
            data["_summary_path"] = str(path)
            return data
    return None


def export_chat(chat_id: str, export_dir: Path, refresh: bool) -> Path:
    existing = find_export_summary(export_dir, chat_id)
    if existing and not refresh:
        files = existing.get("files") or {}
        jsonl = Path(str(files.get("jsonl") or ""))
        if jsonl.exists():
            return jsonl
    export_dir.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        "export_target_chat.py",
        "--chat",
        chat_id,
        "--out-dir",
        str(export_dir),
    ]
    completed = subprocess.run(command, text=True, capture_output=True, check=False)
    if completed.returncode != 0:
        raise RuntimeError(
            "export failed: "
            + (completed.stderr.strip() or completed.stdout.strip() or str(completed.returncode))
        )
    summary = find_export_summary(export_dir, chat_id)
    if not summary:
        raise RuntimeError(f"export summary not found for {chat_id}")
    files = summary.get("files") or {}
    jsonl = Path(str(files.get("jsonl") or ""))
    if not jsonl.exists():
        raise RuntimeError(f"jsonl export not found for {chat_id}: {jsonl}")
    return jsonl


def write_index_outputs(payload: dict[str, object], out_dir: Path, group_name: str) -> dict[str, Path]:
    stem = topic_builder.safe_filename(group_name)
    json_path = out_dir / f"{stem}_话题索引.json"
    md_path = out_dir / f"{stem}_话题索引.md"
    pdf_path = out_dir / f"{stem}_话题索引.pdf"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    topic_builder.write_markdown(payload, md_path)
    topic_builder.write_pdf(payload, pdf_path)
    return {"topic_json": json_path, "topic_md": md_path, "topic_pdf": pdf_path}


def output_exists(out_dir: Path, group_name: str) -> bool:
    stem = topic_builder.safe_filename(group_name)
    return (out_dir / f"{stem}_话题索引.pdf").exists() and (out_dir / f"{stem}_话题索引.json").exists()


def process_group(
    row: dict[str, object],
    export_dir: Path,
    out_dir: Path,
    refresh_export: bool,
    refresh_index: bool,
    use_ai: bool,
) -> dict[str, object]:
    wanted_name = str(row.get("wanted_name") or row.get("name") or "")
    chat_id = str(row.get("chat_id") or "")
    started = time.time()
    if output_exists(out_dir, wanted_name) and not refresh_index:
        return {
            "group": wanted_name,
            "chat_id": chat_id,
            "status": "skipped_existing",
            "message_count": row.get("message_count"),
            "elapsed_sec": 0,
        }
    jsonl = export_chat(chat_id, export_dir, refresh=refresh_export)
    corpus_paths = corpus_builder.build_corpus(jsonl, wanted_name, out_dir, suffix="知识库语料")
    corpus = json.loads(corpus_paths["json"].read_text(encoding="utf-8"))
    payload = topic_builder.build_topic_index(corpus, use_ai=use_ai)
    index_paths = write_index_outputs(payload, out_dir, wanted_name)
    return {
        "group": wanted_name,
        "chat_id": chat_id,
        "status": "ok",
        "message_count": row.get("message_count"),
        "effective_message_count": payload.get("effective_message_count"),
        "topic_count": payload.get("topic_count"),
        "member_viewpoint_count": payload.get("member_viewpoint_count"),
        "resource_count": payload.get("resource_count"),
        "errors": len(payload.get("errors") or []),
        "corpus_json": str(corpus_paths["json"].resolve()),
        "corpus_md": str(corpus_paths["markdown"].resolve()),
        "topic_json": str(index_paths["topic_json"].resolve()),
        "topic_md": str(index_paths["topic_md"].resolve()),
        "topic_pdf": str(index_paths["topic_pdf"].resolve()),
        "elapsed_sec": round(time.time() - started, 1),
    }


def write_run_report(records: list[dict[str, object]], run_dir: Path, label: str) -> dict[str, Path]:
    run_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = run_dir / f"{stamp}_{label}_结果.json"
    csv_path = run_dir / f"{stamp}_{label}_结果.csv"
    md_path = run_dir / f"{stamp}_{label}_结果.md"
    json_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    fields = [
        "group",
        "status",
        "message_count",
        "effective_message_count",
        "topic_count",
        "member_viewpoint_count",
        "resource_count",
        "errors",
        "elapsed_sec",
        "topic_pdf",
        "error",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)
    lines = [
        f"# 重点群聊批处理结果 - {label}",
        "",
        f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 群数：{len(records)}",
        f"- 成功：{sum(1 for record in records if record.get('status') == 'ok')}",
        f"- 跳过：{sum(1 for record in records if record.get('status') == 'skipped_existing')}",
        f"- 失败：{sum(1 for record in records if record.get('status') == 'failed')}",
        "",
        "| 群聊 | 状态 | 原始消息 | 有效消息 | 话题 | 成员观点 | 资源 | 错误分块 | 耗时秒 | PDF |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for record in records:
        pdf = record.get("topic_pdf") or ""
        pdf_link = f"[PDF]({pdf})" if pdf else ""
        lines.append(
            f"| {md_cell(record.get('group'))} | {md_cell(record.get('status'))} | "
            f"{record.get('message_count') or ''} | {record.get('effective_message_count') or ''} | "
            f"{record.get('topic_count') or ''} | {record.get('member_viewpoint_count') or ''} | "
            f"{record.get('resource_count') or ''} | {record.get('errors') or ''} | "
            f"{record.get('elapsed_sec') or ''} | {md_cell(pdf_link)} |"
        )
        if record.get("error"):
            lines.append(f"| {md_cell(record.get('group'))} 错误 | {md_cell(record.get('error'))} |  |  |  |  |  |  |  |  |")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"json": json_path, "csv": csv_path, "markdown": md_path}


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Batch export priority WeChat groups and build topic indexes.")
    parser.add_argument("--priority-json", type=Path, default=DEFAULT_PRIORITY_JSON)
    parser.add_argument("--export-dir", type=Path, default=DEFAULT_EXPORT_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--phase", choices=["phase1", "phase2", "phase3", "phase4", "all"], default="phase1")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--only", action="append", help="Process groups whose wanted or matched name contains this text.")
    parser.add_argument("--refresh-export", action="store_true")
    parser.add_argument("--refresh-index", action="store_true")
    parser.add_argument("--no-ai", action="store_true")
    args = parser.parse_args()

    rows = select_rows(load_priority_rows(args.priority_json), args.phase, args.limit, args.only)
    records = []
    print(f"[INFO] selected={len(rows)}, phase={args.phase}, use_ai={not args.no_ai}")
    for index, row in enumerate(rows, start=1):
        wanted_name = str(row.get("wanted_name") or row.get("name") or "")
        print(f"[GROUP {index}/{len(rows)}] {wanted_name} ({row.get('message_count')} messages)")
        try:
            record = process_group(
                row,
                args.export_dir,
                args.out_dir,
                refresh_export=args.refresh_export,
                refresh_index=args.refresh_index,
                use_ai=not args.no_ai,
            )
        except Exception as exc:
            record = {
                "group": wanted_name,
                "chat_id": row.get("chat_id"),
                "status": "failed",
                "message_count": row.get("message_count"),
                "error": repr(exc),
            }
            print(f"[ERROR] {wanted_name}: {exc!r}")
        records.append(record)
        print(f"[RESULT] {wanted_name}: {record.get('status')}")
    paths = write_run_report(records, args.run_dir, args.phase)
    print("[OK] run report:")
    for key, path in paths.items():
        print(f"  {key}: {path.resolve()}")


if __name__ == "__main__":
    main()
