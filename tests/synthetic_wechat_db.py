from __future__ import annotations

import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Iterable


def message_table(chat_id: str) -> str:
    return "Msg_" + hashlib.md5(chat_id.encode("utf-8")).hexdigest()


def create_message_shard(
    db_root: Path,
    chat_id: str,
    rows: Iterable[dict[str, object]],
    *,
    shard_index: int = 0,
) -> Path:
    message_dir = db_root / "message"
    message_dir.mkdir(parents=True, exist_ok=True)
    path = message_dir / f"message_{shard_index}.db"
    table = message_table(chat_id)
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE Name2Id (user_name TEXT)")
        conn.execute("INSERT INTO Name2Id(rowid, user_name) VALUES (1, 'wxid_synthetic_sender')")
        conn.execute(
            f'''CREATE TABLE "{table}" (
                local_id INTEGER,
                server_id INTEGER,
                local_type INTEGER,
                sort_seq INTEGER,
                real_sender_id INTEGER,
                create_time INTEGER,
                status INTEGER,
                upload_status INTEGER,
                download_status INTEGER,
                server_seq INTEGER,
                message_content BLOB,
                WCDB_CT_message_content INTEGER
            )'''
        )
        for index, row in enumerate(rows, start=1):
            content = str(row.get("content") or f"synthetic-{index}")
            conn.execute(
                f'''INSERT INTO "{table}" (
                    local_id, server_id, local_type, sort_seq, real_sender_id,
                    create_time, status, upload_status, download_status,
                    server_seq, message_content, WCDB_CT_message_content
                ) VALUES (?, ?, ?, ?, ?, ?, 0, 0, 0, ?, ?, 0)''',
                (
                    int(row.get("local_id") or index),
                    int(row.get("server_id") or (10_000 + index)),
                    int(row.get("local_type") or 1),
                    int(row.get("sort_seq") or index),
                    1,
                    int(row["create_time"]),
                    int(row.get("server_seq") or index),
                    f"wxid_synthetic_sender:\n{content}",
                ),
            )
        conn.commit()
    return path


def create_corrupt_message_shard(db_root: Path, *, shard_index: int = 0) -> Path:
    message_dir = db_root / "message"
    message_dir.mkdir(parents=True, exist_ok=True)
    path = message_dir / f"message_{shard_index}.db"
    path.write_bytes(b"not-a-sqlite-database")
    return path
