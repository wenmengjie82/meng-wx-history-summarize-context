from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import build_priority_chat_corpus as corpus_builder
import build_topic_viewpoint_index as topic_builder
import export_target_chat as exporter
from project_config import get_value, load_project_config, resolve_path


_CONFIG = load_project_config()
DEFAULT_PRIORITY_JSON = resolve_path(_CONFIG, "paths.priority_list_file")
DEFAULT_OUT_DIR = resolve_path(_CONFIG, "paths.priority_dir")
DEFAULT_DB_ROOT = resolve_path(_CONFIG, "paths.decrypted_dir")
DEFAULT_STATE = DEFAULT_OUT_DIR / "增量更新状态.json"
DEFAULT_RUN_LOG_MD = DEFAULT_OUT_DIR / "增量更新日志.md"
DEFAULT_RUN_LOG_JSONL = DEFAULT_OUT_DIR / "增量更新日志.jsonl"


def safe_group_name(value: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .") or "微信群聊"


def parse_time(value: object) -> int:
    if not value:
        return 0
    text = str(value)
    try:
        dt = datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=exporter.CHINA_TZ)
    except ValueError:
        return 0
    return int(dt.timestamp())


def load_json(path: Path, default: object) -> object:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def default_until_dt() -> datetime:
    today_start = datetime.now(exporter.CHINA_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    lag_days = max(1, int(get_value(_CONFIG, "weekly.data_lag_days", 1) or 1))
    return today_start - timedelta(days=lag_days - 1, seconds=1)


def parse_until(value: str | None) -> datetime:
    if not value:
        return default_until_dt()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(value, fmt)
            if fmt == "%Y-%m-%d":
                parsed = parsed.replace(hour=23, minute=59, second=59)
            return parsed.replace(tzinfo=exporter.CHINA_TZ)
        except ValueError:
            continue
    raise ValueError("--until must be YYYY-MM-DD or YYYY-MM-DD HH:MM:SS")


def md_cell(value: object) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ").strip()


def sanitize_log_text(value: object, limit: int = 300) -> str:
    text = str(value or "").replace("\r", " ").replace("\n", " ")
    text = re.sub(r"(?i)[a-z]:\\[^\s,;]+", "<本机路径>", text)
    text = re.sub(r"\b[0-9a-fA-F]{64}\b", "<密钥已隐藏>", text)
    return text[:limit]


def sanitized_error_record(record: dict[str, object]) -> dict[str, object]:
    return {
        "group": record.get("group"),
        "status": record.get("status"),
        "error": sanitize_log_text(record.get("error")),
        "decode_errors": int(record.get("decode_errors") or 0),
        "topic_errors": int(record.get("topic_errors") or 0),
        "db_errors": int(record.get("db_errors") or 0),
    }


def append_run_log(
    records: list[dict[str, object]],
    started_at: str,
    finished_at: str,
    until_at: str,
    md_path: Path,
    jsonl_path: Path,
) -> None:
    updated_records = [record for record in records if record.get("status") == "updated"]
    raw_error_records = [
        record
        for record in records
        if record.get("status") not in {"updated", "no_new_messages"}
        or int(record.get("decode_errors") or 0)
        or int(record.get("topic_errors") or 0)
        or int(record.get("db_errors") or 0)
    ]
    error_records = [sanitized_error_record(record) for record in raw_error_records]
    summary = {
        "started_at": started_at,
        "finished_at": finished_at,
        "data_until": until_at,
        "groups_checked": len(records),
        "groups_updated": len(updated_records),
        "new_messages": sum(int(record.get("new_messages") or 0) for record in records),
        "new_effective": sum(int(record.get("new_effective") or 0) for record in records),
        "new_idle": sum(int(record.get("new_idle") or 0) for record in records),
        "new_resources": sum(int(record.get("new_resources") or 0) for record in records),
        "decode_errors": sum(int(record.get("decode_errors") or 0) for record in records),
        "topic_errors": sum(int(record.get("topic_errors") or 0) for record in records),
        "db_errors": sum(int(record.get("db_errors") or 0) for record in records),
        "updated_groups": [
            {
                "group": record.get("group"),
                "new_messages": record.get("new_messages"),
                "new_effective": record.get("new_effective"),
                "new_resources": record.get("new_resources"),
                "first_new_time": record.get("first_new_time"),
                "last_new_time": record.get("last_new_time"),
            }
            for record in updated_records
        ],
        "errors": error_records,
    }

    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with jsonl_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(summary, ensure_ascii=False) + "\n")

    md_path.parent.mkdir(parents=True, exist_ok=True)
    if not md_path.exists():
        md_path.write_text(
            "# 重点群聊增量更新日志\n\n"
            "本日志只记录每次增量任务的统计信息，不包含聊天正文、密钥或个人敏感记录。\n\n",
            encoding="utf-8",
        )
    lines = [
        f"## {finished_at}",
        "",
        f"- 开始时间：{started_at}",
        f"- 数据截止：{until_at}",
        f"- 检查群聊：{summary['groups_checked']}",
        f"- 更新群聊：{summary['groups_updated']}",
        f"- 新增消息：{summary['new_messages']}",
        f"- 新增有效消息：{summary['new_effective']}",
        f"- 过滤闲聊/低信息：{summary['new_idle']}",
        f"- 新增资源：{summary['new_resources']}",
        f"- 解码错误：{summary['decode_errors']}",
        f"- 话题错误块：{summary['topic_errors']}",
        f"- 数据库跳过/读取错误：{summary['db_errors']}",
        "",
    ]
    if updated_records:
        lines.extend(["| 群聊 | 新增消息 | 有效消息 | 资源 | 时间范围 |", "|---|---:|---:|---:|---|"])
        for record in updated_records:
            time_range = " - ".join(
                value
                for value in [str(record.get("first_new_time") or ""), str(record.get("last_new_time") or "")]
                if value
            )
            lines.append(
                f"| {md_cell(record.get('group'))} | {record.get('new_messages') or 0} | "
                f"{record.get('new_effective') or 0} | {record.get('new_resources') or 0} | {time_range} |"
            )
        lines.append("")
    else:
        lines.extend(["- 本次没有新增消息。", ""])
    if error_records:
        lines.extend(["### 异常", ""])
        for record in error_records:
            lines.append(
                f"- {record.get('group')}：status={record.get('status')}, "
                f"decode_errors={record.get('decode_errors') or 0}, "
                f"topic_errors={record.get('topic_errors') or 0}, "
                f"db_errors={record.get('db_errors') or 0}"
            )
        lines.append("")
    with md_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def run_recover() -> None:
    command = [sys.executable, "auto_recover_wechat4.py"]
    subprocess.run(command, check=True)


def find_message_databases_safe(db_root: Path, table_name: str) -> tuple[list[Path], Counter[str]]:
    result = []
    stats: Counter[str] = Counter()
    for path in sorted((db_root / "message").glob("message_*.db")):
        try:
            with closing(sqlite3.connect(path)) as conn:
                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                    (table_name,),
                ).fetchone()
        except sqlite3.DatabaseError:
            stats["db_errors"] += 1
            stats[f"db_error:{path.name}"] += 1
            continue
        if exists:
            result.append(path)
    return result, stats


def collect_messages_since(
    db_root: Path,
    chat_id: str,
    since_create_time: int,
    until_create_time: int,
) -> tuple[list[dict[str, object]], Counter[str]]:
    table_name = "Msg_" + hashlib.md5(chat_id.encode("utf-8")).hexdigest()
    contact_names, _ = exporter.load_contacts(db_root / "contact/contact.db", chat_id)
    db_files, stats = find_message_databases_safe(db_root, table_name)
    if not db_files:
        raise RuntimeError(f"message table not found: {table_name}")

    messages: list[dict[str, object]] = []
    query = f"""
        SELECT local_id, server_id, local_type, sort_seq, real_sender_id,
               create_time, status, upload_status, download_status, server_seq,
               message_content, WCDB_CT_message_content
        FROM "{table_name}"
        WHERE create_time > ? AND create_time <= ?
    """
    for db_path in db_files:
        try:
            with closing(sqlite3.connect(db_path)) as conn:
                conn.row_factory = sqlite3.Row
                sender_ids = exporter.load_name2id(conn)
                rows = list(conn.execute(query, (since_create_time, until_create_time)))
        except sqlite3.DatabaseError:
            stats["db_errors"] += 1
            stats[f"db_error:{db_path.name}"] += 1
            continue
        for row in rows:
            raw, decode_error = exporter.decode_content(
                row["message_content"], int(row["WCDB_CT_message_content"] or 0)
            )
            prefix_sender, display_content = exporter.readable_content(
                raw, int(row["local_type"] or 0)
            )
            mapped_sender = sender_ids.get(int(row["real_sender_id"] or 0), "")
            sender_username = prefix_sender or mapped_sender
            if int(row["local_type"] or 0) == 10000 and not prefix_sender:
                sender_username = ""
            sender_name = contact_names.get(sender_username, sender_username or "系统")
            timestamp = int(row["create_time"] or 0)
            if decode_error:
                stats["decode_errors"] += 1
            stats[f"type:{int(row['local_type'] or 0)}"] += 1
            messages.append(
                {
                    "time": datetime.fromtimestamp(timestamp, exporter.CHINA_TZ).strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                    "create_time": timestamp,
                    "sender_username": sender_username,
                    "sender_name": sender_name,
                    "content": display_content,
                    "raw_content": raw,
                    "local_type": int(row["local_type"] or 0),
                    "message_kind": exporter.MESSAGE_KIND.get(
                        int(row["local_type"] or 0), "其他"
                    ),
                    "server_id": int(row["server_id"] or 0),
                    "server_seq": int(row["server_seq"] or 0),
                    "sort_seq": int(row["sort_seq"] or 0),
                    "local_id": int(row["local_id"] or 0),
                    "real_sender_id": int(row["real_sender_id"] or 0),
                    "status": int(row["status"] or 0),
                    "upload_status": int(row["upload_status"] or 0),
                    "download_status": int(row["download_status"] or 0),
                    "source_db": db_path.name,
                    "decode_error": decode_error,
                }
            )

    messages.sort(
        key=lambda item: (
            item["create_time"],
            item["sort_seq"],
            item["server_seq"],
            item["source_db"],
            item["local_id"],
        )
    )
    deduplicated = []
    seen: set[tuple[object, ...]] = set()
    for item in messages:
        server_id = int(item["server_id"])
        key = ("server", server_id) if server_id else (
            "local",
            item["source_db"],
            item["local_id"],
            item["create_time"],
        )
        if key in seen:
            stats["duplicates"] += 1
            continue
        seen.add(key)
        deduplicated.append(item)
    return deduplicated, stats


def rows_to_corpus_items(rows: list[dict[str, object]]) -> tuple[list[dict[str, object]], list[dict[str, object]], int]:
    effective: list[dict[str, object]] = []
    resource_index: list[dict[str, object]] = []
    idle_count = 0
    for row in rows:
        resources = corpus_builder.extract_resources(row)
        if corpus_builder.is_idle_message(row, resources):
            idle_count += 1
            continue
        content = re.sub(r"\s+", " ", str(row.get("content") or "")).strip()
        topic_text = content + " " + " ".join(
            f"{item.get('title', '')} {item.get('description', '')} {item.get('url', '')}"
            for item in resources
        )
        topic = "资源分享 / 课程 / 活动" if resources else corpus_builder.classify_topic(topic_text)
        item = {
            "time": row.get("time"),
            "sender_name": row.get("sender_name") or "系统",
            "message_kind": row.get("message_kind") or "其他",
            "topic": topic,
            "content": content,
            "resources": resources,
            "source_db": row.get("source_db"),
            "local_id": row.get("local_id"),
        }
        effective.append(item)
        for resource in resources:
            resource_index.append(
                {
                    "time": item["time"],
                    "sender_name": item["sender_name"],
                    "topic": topic,
                    "content": content,
                    **resource,
                }
            )
    return effective, resource_index, idle_count


def write_corpus_markdown(payload: dict[str, object], path: Path) -> None:
    items = list(payload.get("items") or [])
    resources = list(payload.get("resource_index") or [])
    by_topic: dict[str, list[dict[str, object]]] = defaultdict(list)
    for item in items:
        by_topic[str(item.get("topic") or "未分类")].append(item)
    lines = [
        f"# {payload.get('group_name')} - 知识库语料",
        "",
        "## 整理说明",
        "",
        "- 本文件由全量初始处理和每周增量更新共同维护。",
        "- 增量更新只读取上次处理时间之后的新消息，并覆盖写回同名文件。",
        "- 保留职场、AI、营销、产品、工具、跨境、SEO/GEO、问答求助、资源分享等信息。",
        "",
        "## 统计",
        "",
        f"- 原始消息数：{payload.get('message_count')}",
        f"- 保留有效消息数：{payload.get('effective_message_count')}",
        f"- 过滤闲聊/低信息消息数：{payload.get('filtered_idle_count')}",
        f"- 保留比例估算：{float(payload.get('retention_rate_estimate') or 0):.2%}",
        f"- 资源/链接条目数：{payload.get('resource_count')}",
        f"- 最近增量更新时间：{payload.get('last_incremental_update') or ''}",
        "",
        "## 话题索引",
        "",
        "| 话题 | 有效消息数 | 主要发言人 |",
        "|---|---:|---|",
    ]
    topic_order = sorted(by_topic, key=lambda topic: (-len(by_topic[topic]), topic))
    for topic in topic_order:
        speakers = Counter(str(item.get("sender_name")) for item in by_topic[topic]).most_common(6)
        lines.append(
            f"| {corpus_builder.md_cell(topic)} | {len(by_topic[topic])} | "
            f"{corpus_builder.md_cell('、'.join(f'{name}({count})' for name, count in speakers))} |"
        )
    lines.extend(["", "## 资源/链接索引", "", "| 时间 | 发言人 | 类型 | 标题/说明 | 链接 | 关联话题 |", "|---|---|---|---|---|---|"])
    for resource in resources:
        title = " / ".join(
            part
            for part in [
                str(resource.get("title") or ""),
                str(resource.get("description") or ""),
                str(resource.get("app_name") or ""),
            ]
            if part
        ) or str(resource.get("content") or "")[:120]
        lines.append(
            f"| {corpus_builder.md_cell(resource.get('time'))} | {corpus_builder.md_cell(resource.get('sender_name'))} | "
            f"{corpus_builder.md_cell(resource.get('resource_type'))} | {corpus_builder.md_cell(title)} | "
            f"{corpus_builder.md_cell(resource.get('url'))} | {corpus_builder.md_cell(resource.get('topic'))} |"
        )
    lines.extend(["", "## 按话题整理"])
    for topic in topic_order:
        topic_items = by_topic[topic]
        speakers = Counter(str(item.get("sender_name")) for item in topic_items)
        lines.extend(["", f"### {topic}", "", f"- 有效消息数：{len(topic_items)}", f"- 参与者：{', '.join(name for name, _ in speakers.most_common(12))}", ""])
        for item in topic_items:
            content = corpus_builder.md_cell(item.get("content"))
            lines.append(f"- [{item.get('time')}] {corpus_builder.md_cell(item.get('sender_name'))}：{content}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def merge_corpus(
    corpus: dict[str, object],
    new_messages: list[dict[str, object]],
) -> tuple[dict[str, object], dict[str, object]]:
    new_items, new_resources, new_idle = rows_to_corpus_items(new_messages)
    existing_items = list(corpus.get("items") or [])
    existing_resources = list(corpus.get("resource_index") or [])
    merged_items = existing_items + new_items
    merged_resources = existing_resources + new_resources
    message_count = int(corpus.get("message_count") or 0) + len(new_messages)
    idle_count = int(corpus.get("filtered_idle_count") or 0) + new_idle
    corpus.update(
        {
            "message_count": message_count,
            "effective_message_count": len(merged_items),
            "filtered_idle_count": idle_count,
            "retention_rate_estimate": round(len(merged_items) / max(1, message_count), 4),
            "topic_counts": dict(Counter(item.get("topic") for item in merged_items)),
            "resource_count": len(merged_resources),
            "resource_index": merged_resources,
            "items": merged_items,
            "last_incremental_update": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
    )
    delta_corpus = {
        "group_name": corpus.get("group_name"),
        "input": "weekly_incremental_update",
        "message_count": len(new_messages),
        "effective_message_count": len(new_items),
        "filtered_idle_count": new_idle,
        "retention_rate_estimate": round(len(new_items) / max(1, len(new_messages)), 4),
        "topic_counts": dict(Counter(item.get("topic") for item in new_items)),
        "resource_count": len(new_resources),
        "resource_index": new_resources,
        "items": new_items,
    }
    return corpus, delta_corpus


def merge_topic_index(
    existing: dict[str, object],
    delta_payload: dict[str, object] | None,
    new_message_count: int,
    new_idle_count: int,
) -> dict[str, object]:
    existing["source_message_count"] = int(existing.get("source_message_count") or 0) + new_message_count
    existing["filtered_idle_count"] = int(existing.get("filtered_idle_count") or 0) + new_idle_count
    existing["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    existing["last_incremental_update"] = existing["generated_at"]
    if delta_payload:
        existing["effective_message_count"] = int(existing.get("effective_message_count") or 0) + int(
            delta_payload.get("effective_message_count") or 0
        )
        existing["source_resource_count"] = int(existing.get("source_resource_count") or 0) + int(
            delta_payload.get("source_resource_count") or 0
        )
        existing["chunk_count"] = int(existing.get("chunk_count") or 0) + int(delta_payload.get("chunk_count") or 0)
        existing["topics"] = list(existing.get("topics") or []) + list(delta_payload.get("topics") or [])
        existing["model_usage"] = list(existing.get("model_usage") or []) + list(delta_payload.get("model_usage") or [])
        existing["errors"] = list(existing.get("errors") or []) + list(delta_payload.get("errors") or [])
    topics = list(existing.get("topics") or [])
    existing["topic_count"] = len(topics)
    existing["member_viewpoint_count"] = sum(len(topic.get("member_viewpoints") or []) for topic in topics)
    existing["resource_count"] = sum(len(topic.get("resources") or []) for topic in topics)
    return existing


def infer_last_create_time(corpus: dict[str, object], topic_index: dict[str, object]) -> int:
    state_candidates = []
    for item in reversed(list(corpus.get("items") or [])):
        state_candidates.append(parse_time(item.get("time")))
        if state_candidates[-1]:
            break
    for topic in reversed(list(topic_index.get("topics") or [])):
        time_range = str(topic.get("time_range") or topic.get("source_chunk_time_range") or "")
        matches = re.findall(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", time_range)
        if matches:
            state_candidates.append(parse_time(matches[-1]))
            break
    return max(state_candidates or [0])


def process_group(
    row: dict[str, object],
    db_root: Path,
    out_dir: Path,
    state: dict[str, object],
    dry_run: bool,
    use_ai: bool,
    until_create_time: int,
    until_at: str,
) -> dict[str, object]:
    group_name = str(row.get("wanted_name") or row.get("name") or "")
    chat_id = str(row.get("chat_id") or "")
    stem = safe_group_name(group_name)
    corpus_json = out_dir / f"{stem}_知识库语料.json"
    corpus_md = out_dir / f"{stem}_知识库语料.md"
    topic_json = out_dir / f"{stem}_话题索引.json"
    topic_md = out_dir / f"{stem}_话题索引.md"
    topic_pdf = out_dir / f"{stem}_话题索引.pdf"
    required = [corpus_json, corpus_md, topic_json, topic_md, topic_pdf]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        return {"group": group_name, "chat_id": chat_id, "status": "skipped_missing_existing_files", "missing": missing}

    corpus = json.loads(corpus_json.read_text(encoding="utf-8"))
    topic_index = json.loads(topic_json.read_text(encoding="utf-8"))
    groups_state = state.setdefault("groups", {})
    group_state = groups_state.get(chat_id) or {}
    since = int(group_state.get("last_create_time") or infer_last_create_time(corpus, topic_index))
    try:
        new_messages, stats = collect_messages_since(db_root, chat_id, since, until_create_time)
    except RuntimeError as exc:
        return {
            "group": group_name,
            "chat_id": chat_id,
            "status": "skipped_message_table_missing",
            "error": str(exc),
            "since_create_time": since,
            "until_create_time": until_create_time,
            "data_until": until_at,
        }
    if not new_messages:
        groups_state[chat_id] = {
            "group_name": group_name,
            "last_create_time": since,
            "checked_until_create_time": until_create_time,
            "checked_until_time": until_at,
            "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        return {
            "group": group_name,
            "chat_id": chat_id,
            "status": "no_new_messages",
            "since_create_time": since,
            "until_create_time": until_create_time,
            "data_until": until_at,
            "db_errors": int(stats.get("db_errors") or 0),
        }
    if dry_run:
        effective, resources, idle = rows_to_corpus_items(new_messages)
        return {
            "group": group_name,
            "chat_id": chat_id,
            "status": "dry_run_new_messages",
            "new_messages": len(new_messages),
            "new_effective": len(effective),
            "new_idle": idle,
            "new_resources": len(resources),
            "first_new_time": new_messages[0].get("time"),
            "last_new_time": new_messages[-1].get("time"),
            "data_until": until_at,
            "db_errors": int(stats.get("db_errors") or 0),
        }

    merged_corpus, delta_corpus = merge_corpus(corpus, new_messages)
    delta_payload = topic_builder.build_topic_index(delta_corpus, use_ai=use_ai) if delta_corpus.get("items") else None
    merged_topic = merge_topic_index(
        topic_index,
        delta_payload,
        new_message_count=len(new_messages),
        new_idle_count=int(delta_corpus.get("filtered_idle_count") or 0),
    )
    write_json(corpus_json, merged_corpus)
    write_corpus_markdown(merged_corpus, corpus_md)
    write_json(topic_json, merged_topic)
    topic_builder.write_markdown(merged_topic, topic_md)
    topic_builder.write_pdf(merged_topic, topic_pdf)
    groups_state[chat_id] = {
        "group_name": group_name,
        "last_create_time": max(int(item.get("create_time") or 0) for item in new_messages),
        "last_message_time": new_messages[-1].get("time"),
        "checked_until_create_time": until_create_time,
        "checked_until_time": until_at,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    return {
        "group": group_name,
        "chat_id": chat_id,
        "status": "updated",
        "new_messages": len(new_messages),
        "new_effective": int(delta_corpus.get("effective_message_count") or 0),
        "new_idle": int(delta_corpus.get("filtered_idle_count") or 0),
        "new_resources": int(delta_corpus.get("resource_count") or 0),
        "decode_errors": int(stats.get("decode_errors") or 0),
        "topic_errors": len(merged_topic.get("errors") or []),
        "db_errors": int(stats.get("db_errors") or 0),
        "first_new_time": new_messages[0].get("time"),
        "last_new_time": new_messages[-1].get("time"),
        "data_until": until_at,
    }


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Weekly incremental update for priority WeChat topic indexes.")
    parser.add_argument("--priority-json", type=Path, default=DEFAULT_PRIORITY_JSON)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--db-root", type=Path, default=DEFAULT_DB_ROOT)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--run-log-md", type=Path, default=DEFAULT_RUN_LOG_MD)
    parser.add_argument("--run-log-jsonl", type=Path, default=DEFAULT_RUN_LOG_JSONL)
    parser.add_argument("--until", help="Only process messages up to this China-time date/datetime. Default: yesterday 23:59:59.")
    parser.add_argument("--skip-recover", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-ai", action="store_true")
    args = parser.parse_args()

    started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    until_dt = parse_until(args.until)
    until_create_time = int(until_dt.timestamp())
    until_at = until_dt.strftime("%Y-%m-%d %H:%M:%S")
    if not args.skip_recover and not args.dry_run:
        run_recover()
    rows = [row for row in json.loads(args.priority_json.read_text(encoding="utf-8")) if row.get("matched") and row.get("chat_id")]
    state = load_json(args.state, {"created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "groups": {}})
    records = []
    for row in rows:
        record = process_group(
            row,
            args.db_root,
            args.out_dir,
            state,
            args.dry_run,
            use_ai=not args.no_ai,
            until_create_time=until_create_time,
            until_at=until_at,
        )
        records.append(record)
        print(json.dumps(record, ensure_ascii=False))
    if not args.dry_run:
        finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        state["last_run_at"] = finished_at
        state["last_data_until"] = until_at
        write_json(args.state, state)
        append_run_log(records, started_at, finished_at, until_at, args.run_log_md, args.run_log_jsonl)
        subprocess.run([sys.executable, "summarize_priority_progress.py"], check=False)
    updated = sum(1 for record in records if record.get("status") == "updated")
    new_messages = sum(int(record.get("new_messages") or 0) for record in records)
    print(
        f"[DONE] groups={len(records)}, updated={updated}, new_messages={new_messages}, "
        f"data_until={until_at}, dry_run={args.dry_run}"
    )


if __name__ == "__main__":
    main()
