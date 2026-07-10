from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import build_topic_viewpoint_index as topic_builder
from project_config import get_value, load_project_config, resolve_path


_CONFIG = load_project_config()
PRIORITY_JSON = resolve_path(_CONFIG, "paths.priority_list_file")
OUT_DIR = resolve_path(_CONFIG, "paths.priority_dir")
PROGRESS_MD = OUT_DIR / "重点群聊话题索引进度.md"
PROGRESS_JSON = OUT_DIR / "重点群聊话题索引进度.json"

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


def md_cell(value: object) -> str:
    return str(value or "").replace("\n", " ").replace("|", r"\|")


def priority_key(row: dict[str, object]) -> tuple[int, int, str]:
    wanted = str(row.get("wanted_name") or row.get("name") or "")
    try:
        order = PRIORITY_ORDER.index(wanted)
    except ValueError:
        order = len(PRIORITY_ORDER)
    return order, int(row.get("message_count") or 0), wanted


def phase_for(name: str) -> str:
    try:
        index = PRIORITY_ORDER.index(name)
    except ValueError:
        return "未排期"
    if index < 8:
        return "第一批"
    if index < 12:
        return "第二批"
    if index < 16:
        return "第三批"
    return "第四批"


def load_topic_stats(group_name: str) -> dict[str, object]:
    stem = topic_builder.safe_filename(group_name)
    json_path = OUT_DIR / f"{stem}_话题索引.json"
    md_path = OUT_DIR / f"{stem}_话题索引.md"
    pdf_path = OUT_DIR / f"{stem}_话题索引.pdf"
    if not json_path.exists():
        sample_json = OUT_DIR / f"{stem}_话题索引样例.json"
        sample_md = OUT_DIR / f"{stem}_话题索引样例.md"
        sample_pdf = OUT_DIR / f"{stem}_话题索引样例.pdf"
        if sample_json.exists():
            json_path, md_path, pdf_path = sample_json, sample_md, sample_pdf
    if not json_path.exists():
        return {"status": "pending"}
    data = json.loads(json_path.read_text(encoding="utf-8"))
    return {
        "status": "done",
        "topic_count": data.get("topic_count"),
        "member_viewpoint_count": data.get("member_viewpoint_count"),
        "resource_count": data.get("resource_count"),
        "errors": len(data.get("errors") or []),
        "json": str(json_path.resolve()),
        "markdown": str(md_path.resolve()) if md_path.exists() else "",
        "pdf": str(pdf_path.resolve()) if pdf_path.exists() else "",
        "pdf_size": pdf_path.stat().st_size if pdf_path.exists() else 0,
    }


def main() -> None:
    rows = json.loads(PRIORITY_JSON.read_text(encoding="utf-8"))
    records = []
    for row in sorted(rows, key=priority_key):
        name = str(row.get("wanted_name") or row.get("name") or "")
        stats = load_topic_stats(name)
        records.append(
            {
                "phase": phase_for(name),
                "group": name,
                "message_count": row.get("message_count"),
                "first_message_time": row.get("first_message_time"),
                "last_active_time": row.get("last_active_time"),
                **stats,
            }
        )
    PROGRESS_JSON.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    done = sum(1 for record in records if record["status"] == "done")
    pending = len(records) - done
    lines = [
        "# 重点群聊话题索引进度",
        "",
        f"- 更新时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 总群数：{len(records)}",
        f"- 已完成：{done}",
        f"- 待处理：{pending}",
        "",
        "| 批次 | 群聊 | 状态 | 原始消息 | 话题 | 成员观点 | 资源 | 错误分块 | PDF |",
        "|---|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for record in records:
        pdf = record.get("pdf") or ""
        pdf_link = f"[PDF]({pdf})" if pdf else ""
        lines.append(
            f"| {md_cell(record.get('phase'))} | {md_cell(record.get('group'))} | "
            f"{md_cell(record.get('status'))} | {record.get('message_count') or ''} | "
            f"{record.get('topic_count') or ''} | {record.get('member_viewpoint_count') or ''} | "
            f"{record.get('resource_count') or ''} | {record.get('errors') if record.get('errors') is not None else ''} | "
            f"{md_cell(pdf_link)} |"
        )
    PROGRESS_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(PROGRESS_MD.resolve())
    print(f"done={done}, pending={pending}")


if __name__ == "__main__":
    main()
