from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import weekly_incremental_update as weekly
from tests.synthetic_wechat_db import create_corrupt_message_shard, create_message_shard


CHAT_ID = "synthetic-room@chatroom"


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class IncrementalDatabaseTests(unittest.TestCase):
    def test_incremental_boundaries_are_open_then_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            create_message_shard(
                root,
                CHAT_ID,
                [
                    {"create_time": 100, "content": "at-since"},
                    {"create_time": 101, "content": "after-since"},
                    {"create_time": 200, "content": "at-until"},
                    {"create_time": 201, "content": "after-until"},
                ],
            )

            messages, stats = weekly.collect_messages_since(root, CHAT_ID, 100, 200)

            self.assertEqual([101, 200], [item["create_time"] for item in messages])
            self.assertEqual(0, stats["db_errors"])

    def test_corrupt_shard_is_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            create_corrupt_message_shard(root, shard_index=0)
            create_message_shard(
                root,
                CHAT_ID,
                [{"create_time": 150, "content": "valid-shard-message"}],
                shard_index=1,
            )

            messages, stats = weekly.collect_messages_since(root, CHAT_ID, 100, 200)

            self.assertEqual(1, len(messages))
            self.assertEqual(1, stats["db_errors"])

    def test_no_new_messages_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_root = root / "db"
            out_dir = root / "priority"
            out_dir.mkdir()
            create_message_shard(
                db_root,
                CHAT_ID,
                [{"create_time": 100, "content": "already-processed"}],
            )
            stem = "合成测试群"
            artifacts = [
                out_dir / f"{stem}_知识库语料.json",
                out_dir / f"{stem}_知识库语料.md",
                out_dir / f"{stem}_话题索引.json",
                out_dir / f"{stem}_话题索引.md",
                out_dir / f"{stem}_话题索引.pdf",
            ]
            artifacts[0].write_text(
                json.dumps({"group_name": stem, "items": []}, ensure_ascii=False),
                encoding="utf-8",
            )
            artifacts[1].write_text("# 合成语料\n", encoding="utf-8")
            artifacts[2].write_text(
                json.dumps({"group_name": stem, "topics": [], "errors": []}, ensure_ascii=False),
                encoding="utf-8",
            )
            artifacts[3].write_text("# 合成索引\n", encoding="utf-8")
            artifacts[4].write_bytes(b"%PDF-1.4\n%%EOF\n")
            before = {path.name: file_hash(path) for path in artifacts}
            state: dict[str, object] = {
                "groups": {CHAT_ID: {"last_create_time": 100}}
            }
            row = {"wanted_name": stem, "chat_id": CHAT_ID}

            first = weekly.process_group(
                row, db_root, out_dir, state, False, False, 200, "1970-01-01 00:03:20"
            )
            second = weekly.process_group(
                row, db_root, out_dir, state, False, False, 300, "1970-01-01 00:05:00"
            )
            after = {path.name: file_hash(path) for path in artifacts}

            self.assertEqual("no_new_messages", first["status"])
            self.assertEqual("no_new_messages", second["status"])
            self.assertEqual(before, after)
            self.assertEqual(100, state["groups"][CHAT_ID]["last_create_time"])


class IncrementalLogTests(unittest.TestCase):
    def test_jsonl_and_markdown_logs_are_stable_and_sanitized(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jsonl_path = root / "increment.jsonl"
            md_path = root / "increment.md"
            records = [
                {
                    "group": "合成测试群",
                    "status": "updated",
                    "new_messages": 2,
                    "new_effective": 1,
                    "new_idle": 1,
                    "new_resources": 0,
                    "decode_errors": 0,
                    "topic_errors": 0,
                    "db_errors": 0,
                    "raw_content": "SECRET_SENTINEL",
                },
                {
                    "group": "损坏分片群",
                    "status": "skipped_message_table_missing",
                    "error": r"X:\synthetic\private\message_0.db malformed",
                    "raw_content": "SECRET_SENTINEL",
                    "db_errors": 1,
                },
            ]

            for index in range(2):
                weekly.append_run_log(
                    records,
                    f"2026-07-0{index + 1} 09:00:00",
                    f"2026-07-0{index + 1} 09:01:00",
                    f"2026-06-3{index} 23:59:59",
                    md_path,
                    jsonl_path,
                )

            raw_jsonl = jsonl_path.read_text(encoding="utf-8")
            payloads = [json.loads(line) for line in raw_jsonl.splitlines()]
            raw_md = md_path.read_text(encoding="utf-8")

            self.assertEqual(2, len(payloads))
            self.assertTrue(all(payload["groups_checked"] == 2 for payload in payloads))
            self.assertTrue(raw_jsonl.endswith("\n"))
            self.assertNotIn("SECRET_SENTINEL", raw_jsonl + raw_md)
            self.assertNotIn(r"X:\synthetic", raw_jsonl + raw_md)
            self.assertIn("<本机路径>", raw_jsonl + raw_md)


if __name__ == "__main__":
    unittest.main()
