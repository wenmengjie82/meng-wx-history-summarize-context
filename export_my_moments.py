"""导出当前账号自己的微信朋友圈。

默认读取:
  解密后的数据库/sns/sns.db

默认输出:
  导出的朋友圈/我的朋友圈/

正文和互动内容只写入本地导出目录，不在控制台打印。
"""

from __future__ import annotations

import argparse
import csv
import html
import io
import json
import os
import sqlite3
import sys
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path
from typing import Any

from project_config import get_value, load_project_config, resolve_path


PROJECT_ROOT = Path(__file__).resolve().parent
THIRD_PARTY_DIR = PROJECT_ROOT / "third_party" / "wechat-decrypt"
if str(THIRD_PARTY_DIR) not in sys.path:
    sys.path.insert(0, str(THIRD_PARTY_DIR))

try:
    import export_sns
except Exception as exc:  # pragma: no cover - import failure is a runtime setup issue
    raise SystemExit(f"无法加载 third_party/wechat-decrypt/export_sns.py: {exc}") from exc


_CONFIG = load_project_config()
DEFAULT_SNS_DB = resolve_path(_CONFIG, "paths.decrypted_dir") / "sns" / "sns.db"
DEFAULT_OUTPUT_DIR = resolve_path(_CONFIG, "paths.moments_output_dir")


def _guess_self_username() -> str:
    """从 xwechat 账号目录推断 wxid_khd...，失败时返回空字符串。"""
    configured = str(get_value(_CONFIG, "account.wxid", "") or "").strip()
    if configured:
        return configured
    cfg = getattr(export_sns, "_cfg", {}) or {}
    base_dir = str(cfg.get("wechat_base_dir") or cfg.get("db_dir") or "")
    name = Path(base_dir).name
    if name == "db_storage":
        name = Path(base_dir).parent.name
    if name.startswith("wxid_") and "_" in name[5:]:
        return name.rsplit("_", 1)[0]
    if name.startswith("wxid_"):
        return name
    return ""


def _timestamp_filename(unix_ts: int, used_names: set[str]) -> str:
    if unix_ts:
        base = datetime.fromtimestamp(unix_ts).strftime("%Y%m%d%H%M%S") + "000"
    else:
        base = "00000000000000000"
    final_name = base
    counter = 1
    while final_name in used_names:
        final_name = base[:-3] + f"{counter:03d}"
        counter += 1
    used_names.add(final_name)
    return final_name


def _public_post(post: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in post.items() if not k.startswith("_")}


def _comment_counts(comments: list[dict[str, Any]]) -> tuple[int, int]:
    like_count = sum(1 for item in comments if item.get("type") == 1)
    comment_count = sum(1 for item in comments if item.get("type") == 2)
    return like_count, comment_count


def _build_cache_index(include_media_cache: bool) -> tuple[list[tuple], list[float]]:
    if not include_media_cache:
        return [], []
    cache_index = export_sns._build_sns_cache_index()
    return cache_index, [entry[0] for entry in cache_index]


def _find_sns_v2_ciphertext() -> bytes | None:
    """取一个 SNS V2 缓存文件的首个 AES 密文块，用于验证进程内候选 key。"""
    cache_dir = Path(str(getattr(export_sns, "XWECHAT_CACHE_DIR", "") or ""))
    if not cache_dir.is_dir():
        return None
    for path in sorted(cache_dir.glob("*/Sns/Img/*/*")):
        try:
            data = path.read_bytes()[:31]
        except OSError:
            continue
        if data[:6] == b"\x07\x08V2\x08\x07" and len(data) >= 31:
            return data[15:31]
    return None


def _try_image_key_from_process() -> bool:
    """从在线微信进程中尝试提取图片 AES key，只在内存中使用，不打印不落盘。"""
    ciphertext = _find_sns_v2_ciphertext()
    if ciphertext is None:
        return False
    try:
        import find_image_key
    except Exception:
        return False

    # 原始工具会打印完整 key。这里屏蔽它的 print，并额外重定向 stdout/stderr。
    find_image_key.print = lambda *args, **kwargs: None
    aes_key = None
    try:
        pids = find_image_key.get_wechat_pids()
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            for pid in pids:
                aes_key = find_image_key.scan_memory_for_aes_key(pid, ciphertext)
                if aes_key:
                    break
    except Exception:
        return False
    if not aes_key:
        return False

    export_sns.IMAGE_AES_KEY = aes_key
    if not getattr(export_sns, "IMAGE_XOR_KEY", None):
        export_sns.IMAGE_XOR_KEY = 0x88
    return True


def _write_cached_media(
    post: dict[str, Any],
    cache_index: list[tuple],
    index_mtimes: list[float],
    media_dir: Path,
    final_name: str,
) -> list[dict[str, Any]]:
    media_list = post.get("media") or []
    if not media_list or not cache_index:
        return []

    media_dir.mkdir(parents=True, exist_ok=True)
    matches = export_sns._match_cache_images(
        int(post.get("create_time") or 0),
        media_list,
        cache_index,
        index_mtimes,
    )
    local_media: list[dict[str, Any]] = []

    for idx, (matched_path, _) in enumerate(matches):
        if not matched_path:
            continue
        data = export_sns._decrypt_sns_dat(matched_path)
        if not data:
            continue
        ext = export_sns._detect_format(data[:16])
        file_name = f"{final_name}_{idx}.{ext}"
        out_path = media_dir / file_name
        out_path.write_bytes(data)
        local_media.append(
            {
                "index": idx,
                "file": f"media/{file_name}",
                "format": ext,
                "bytes": len(data),
            }
        )

    return local_media


def _load_self_posts(sns_db: Path, user_name: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    conn = sqlite3.connect(sns_db)
    comments_map = export_sns._load_comments(conn)
    rows = conn.execute(
        "SELECT tid, user_name, content FROM SnsTimeLine "
        "WHERE user_name = ? AND content IS NOT NULL",
        (user_name,),
    ).fetchall()
    conn.close()

    posts: list[dict[str, Any]] = []
    failed = 0
    for tid, db_user_name, content_xml in rows:
        post = export_sns._parse_timeline_xml(content_xml)
        if not post:
            failed += 1
            continue
        post["tid"] = tid
        post["db_user_name"] = db_user_name or ""
        post["comments"] = comments_map.get(tid, [])
        posts.append(post)

    posts.sort(key=lambda p: int(p.get("create_time") or 0))
    summary = {
        "raw_rows": len(rows),
        "parsed_posts": len(posts),
        "parse_failed": failed,
        "interactions": sum(len(p.get("comments") or []) for p in posts),
    }
    return posts, summary


def _write_jsonl(path: Path, posts: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for post in posts:
            f.write(json.dumps(_public_post(post), ensure_ascii=False) + "\n")


def _write_csv(path: Path, posts: list[dict[str, Any]]) -> None:
    fields = [
        "create_time_str",
        "content_type_name",
        "is_private",
        "content_desc",
        "media_count",
        "local_media_count",
        "like_count",
        "comment_count",
        "tid",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for post in posts:
            comments = post.get("comments") or []
            like_count, comment_count = _comment_counts(comments)
            writer.writerow(
                {
                    "create_time_str": post.get("create_time_str", ""),
                    "content_type_name": post.get("content_type_name", ""),
                    "is_private": "是" if post.get("is_private") else "否",
                    "content_desc": post.get("content_desc", ""),
                    "media_count": len(post.get("media") or []),
                    "local_media_count": len(post.get("local_media") or []),
                    "like_count": like_count,
                    "comment_count": comment_count,
                    "tid": post.get("tid", ""),
                }
            )


def _e(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def _write_html(path: Path, posts: list[dict[str, Any]], user_name: str) -> None:
    total_media = sum(len(p.get("media") or []) for p in posts)
    total_local_media = sum(len(p.get("local_media") or []) for p in posts)
    total_likes = 0
    total_comments = 0
    for post in posts:
        likes, comments = _comment_counts(post.get("comments") or [])
        total_likes += likes
        total_comments += comments

    parts = [
        "<!doctype html>",
        '<html lang="zh-CN">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>我的朋友圈导出</title>",
        "<style>",
        """
:root {
  color-scheme: light;
  --bg: #f7f2ef;
  --paper: #fffdfa;
  --ink: #242220;
  --muted: #7d756e;
  --line: #e7ddd5;
  --accent: #9a4f5d;
  --accent-soft: #f5e7e9;
  --private: #8a6130;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: radial-gradient(circle at top left, #fff8f1 0, #f7f2ef 34%, #f2eeea 100%);
  color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
}
main {
  width: min(920px, calc(100vw - 32px));
  margin: 0 auto;
  padding: 36px 0 56px;
}
header {
  display: grid;
  gap: 14px;
  padding: 12px 0 28px;
  border-bottom: 1px solid var(--line);
}
h1 {
  margin: 0;
  font-size: 30px;
  line-height: 1.18;
  font-weight: 720;
  letter-spacing: 0;
}
.sub {
  color: var(--muted);
  font-size: 14px;
}
.stats {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
}
.stat {
  background: rgba(255, 253, 250, 0.72);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 12px;
}
.stat b {
  display: block;
  font-size: 20px;
  line-height: 1.1;
}
.stat span {
  display: block;
  margin-top: 5px;
  color: var(--muted);
  font-size: 12px;
}
.timeline {
  display: grid;
  gap: 14px;
  margin-top: 24px;
}
article {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 18px;
}
.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  color: var(--muted);
  font-size: 13px;
}
.tag {
  display: inline-flex;
  align-items: center;
  min-height: 22px;
  border-radius: 999px;
  padding: 2px 9px;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 12px;
}
.tag.private {
  background: #f4eadc;
  color: var(--private);
}
.body {
  margin-top: 12px;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.68;
  font-size: 15px;
}
.empty {
  color: var(--muted);
}
.media {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(146px, 1fr));
  gap: 8px;
  margin-top: 14px;
}
.media a {
  display: block;
  overflow: hidden;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: #eee7df;
  aspect-ratio: 1 / 1;
}
.media img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.media-missing {
  margin-top: 10px;
  color: var(--muted);
  font-size: 13px;
}
.location {
  margin-top: 10px;
  color: var(--private);
  font-size: 13px;
}
.comments {
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
  display: grid;
  gap: 6px;
}
.comment {
  color: #4a4540;
  font-size: 13px;
  line-height: 1.5;
}
.name {
  color: #6e4750;
  font-weight: 650;
}
@media (max-width: 720px) {
  main { width: min(100vw - 24px, 920px); padding-top: 24px; }
  .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  h1 { font-size: 25px; }
}
""",
        "</style>",
        "</head>",
        "<body>",
        "<main>",
        "<header>",
        "<h1>我的朋友圈导出</h1>",
        f'<div class="sub">账号：{_e(user_name)} · 生成时间：{_e(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))}</div>',
        '<div class="stats">',
        f'<div class="stat"><b>{len(posts)}</b><span>动态</span></div>',
        f'<div class="stat"><b>{total_media}</b><span>媒体项</span></div>',
        f'<div class="stat"><b>{total_local_media}</b><span>本地图片</span></div>',
        f'<div class="stat"><b>{total_likes}</b><span>点赞</span></div>',
        f'<div class="stat"><b>{total_comments}</b><span>评论</span></div>',
        "</div>",
        "</header>",
        '<section class="timeline">',
    ]

    for post in sorted(posts, key=lambda p: int(p.get("create_time") or 0), reverse=True):
        body = _e(post.get("content_desc", ""))
        local_media = post.get("local_media") or []
        media_total = len(post.get("media") or [])
        missing_media = max(0, media_total - len(local_media))
        comments = post.get("comments") or []
        likes, comment_count = _comment_counts(comments)

        parts.extend(
            [
                "<article>",
                '<div class="meta">',
                f'<span>{_e(post.get("create_time_str", ""))}</span>',
                f'<span class="tag">{_e(post.get("content_type_name", ""))}</span>',
            ]
        )
        if post.get("is_private"):
            parts.append('<span class="tag private">私密</span>')
        parts.extend(
            [
                f"<span>{likes} 个点赞</span>",
                f"<span>{comment_count} 条评论</span>",
                "</div>",
                f'<div class="body{" empty" if not body else ""}">{body or "无文字内容"}</div>',
            ]
        )

        location = post.get("location")
        if location:
            loc_text = location.get("poi_name") or f'{location.get("latitude", "")},{location.get("longitude", "")}'
            parts.append(f'<div class="location">{_e(loc_text)}</div>')

        if local_media:
            parts.append('<div class="media">')
            for item in local_media:
                rel = _e(item.get("file", ""))
                parts.append(f'<a href="{rel}" target="_blank"><img loading="lazy" src="{rel}" alt="朋友圈图片"></a>')
            parts.append("</div>")
        if missing_media:
            parts.append(f'<div class="media-missing">有 {missing_media} 个媒体项未在本地缓存中匹配到可解码文件。</div>')

        visible_comments = [item for item in comments if item.get("type") == 2 and item.get("content")]
        if visible_comments:
            parts.append('<div class="comments">')
            for item in visible_comments:
                from_name = item.get("from_nickname") or item.get("from_username") or "好友"
                to_name = item.get("to_nickname") or item.get("to_username")
                prefix = f'{from_name} 回复 {to_name}' if to_name else from_name
                parts.append(
                    f'<div class="comment"><span class="name">{_e(prefix)}</span>：{_e(item.get("content", ""))}</div>'
                )
            parts.append("</div>")
        parts.append("</article>")

    parts.extend(["</section>", "</main>", "</body>", "</html>"])
    path.write_text("\n".join(parts), encoding="utf-8")


def export_my_moments(
    sns_db: Path,
    output_dir: Path,
    user_name: str,
    include_media_cache: bool = True,
    try_image_key: bool = False,
) -> dict[str, Any]:
    if not sns_db.exists():
        raise FileNotFoundError(f"朋友圈数据库不存在: {sns_db}")
    if not user_name:
        raise ValueError("无法推断当前账号 wxid，请使用 --user-name 指定。")

    process_image_key_used = False
    env_image_key = os.environ.get("WECHAT_IMAGE_AES_KEY", "").strip()
    if env_image_key:
        export_sns.IMAGE_AES_KEY = env_image_key
    elif try_image_key:
        process_image_key_used = _try_image_key_from_process()

    output_dir.mkdir(parents=True, exist_ok=True)
    media_dir = output_dir / "media"

    posts, summary = _load_self_posts(sns_db, user_name)
    cache_index, index_mtimes = _build_cache_index(include_media_cache)

    used_names: set[str] = set()
    for post in posts:
        final_name = _timestamp_filename(int(post.get("create_time") or 0), used_names)
        post["export_file_stem"] = final_name
        post["local_media"] = _write_cached_media(
            post,
            cache_index,
            index_mtimes,
            media_dir,
            final_name,
        )

    by_type = Counter(post.get("content_type_name") or "未知" for post in posts)
    private_posts = sum(1 for post in posts if post.get("is_private"))
    media_items = sum(len(post.get("media") or []) for post in posts)
    local_media_items = sum(len(post.get("local_media") or []) for post in posts)

    _write_jsonl(output_dir / "moments.jsonl", posts)
    _write_csv(output_dir / "moments.csv", posts)
    _write_html(output_dir / "timeline.html", posts, user_name)

    summary.update(
        {
            "user_name": user_name,
            "export_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "sns_db": str(sns_db),
            "output_dir": str(output_dir),
            "type_counts": dict(by_type),
            "private_posts": private_posts,
            "media_items": media_items,
            "local_media_items": local_media_items,
            "cache_index_items": len(cache_index),
            "process_image_key_used": process_image_key_used,
            "env_image_key_used": bool(env_image_key),
            "files": {
                "jsonl": "moments.jsonl",
                "csv": "moments.csv",
                "html": "timeline.html",
            },
        }
    )
    (output_dir / "export_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="导出当前账号自己的微信朋友圈")
    parser.add_argument("--sns-db", type=Path, default=DEFAULT_SNS_DB)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--user-name", default=_guess_self_username())
    parser.add_argument(
        "--no-media-cache",
        action="store_true",
        help="只导出文字/互动/媒体元数据，不扫描本地朋友圈图片缓存。",
    )
    parser.add_argument(
        "--try-image-key",
        action="store_true",
        help="尝试从在线微信进程提取图片 AES key，仅内存使用，不打印不落盘。",
    )
    args = parser.parse_args()

    summary = export_my_moments(
        sns_db=args.sns_db,
        output_dir=args.output_dir,
        user_name=args.user_name,
        include_media_cache=not args.no_media_cache,
        try_image_key=args.try_image_key,
    )

    printable = {
        "user_name": summary["user_name"],
        "parsed_posts": summary["parsed_posts"],
        "parse_failed": summary["parse_failed"],
        "interactions": summary["interactions"],
        "type_counts": summary["type_counts"],
        "private_posts": summary["private_posts"],
        "media_items": summary["media_items"],
        "local_media_items": summary["local_media_items"],
        "process_image_key_used": summary["process_image_key_used"],
        "output_dir": summary["output_dir"],
    }
    print(json.dumps(printable, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
