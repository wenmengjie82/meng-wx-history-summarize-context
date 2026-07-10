from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from project_config import (
    config_path,
    get_value,
    load_project_config,
    resolve_path,
    validate_config,
)


CHINA_TZ = timezone(timedelta(hours=8))


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return default


def pdf_has_eof(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            size = handle.seek(0, 2)
            handle.seek(max(0, size - 32))
            return b"%%EOF" in handle.read()
    except OSError:
        return False


def count_databases(root: Path) -> int:
    if not root.exists():
        return 0
    return sum(1 for _ in root.rglob("*.db"))


def parse_run_log(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    last: dict[str, Any] = {}
    try:
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(payload, dict):
                    last = payload
    except OSError:
        return {}
    return last


def git_command(repo: Path, *args: str, timeout: int = 15) -> tuple[int, str]:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return result.returncode, result.stdout.strip()


def backup_status(repo: Path, *, check_remote: bool = False) -> dict[str, Any]:
    if not (repo / ".git").exists():
        return {"status": "error", "reason": "backup_repo_missing"}
    rc, branch = git_command(repo, "branch", "--show-current")
    if rc or not branch:
        return {"status": "error", "reason": "git_branch_unavailable"}
    rc, head = git_command(repo, "rev-parse", "HEAD")
    if rc:
        return {"status": "error", "reason": "git_head_unavailable"}
    _, dirty = git_command(repo, "status", "--porcelain")
    dirty_count = len([line for line in dirty.splitlines() if line.strip()])
    payload: dict[str, Any] = {
        "status": "ok" if dirty_count == 0 else "warning",
        "branch": branch,
        "head": head[:12],
        "dirty_files": dirty_count,
        "remote_checked": False,
        "remote_in_sync": None,
    }
    cached_rc, cached_remote_head = git_command(repo, "rev-parse", f"refs/remotes/origin/{branch}")
    if cached_rc == 0 and cached_remote_head:
        payload["remote_in_sync"] = cached_remote_head == head
        if not payload["remote_in_sync"]:
            payload["status"] = "warning"
            payload["reason"] = "cached_remote_not_in_sync"
    if check_remote:
        rc, remote = git_command(repo, "ls-remote", "origin", f"refs/heads/{branch}")
        payload["remote_checked"] = True
        if rc or not remote:
            payload["status"] = "warning"
            payload["reason"] = "remote_unavailable"
        else:
            remote_head = remote.split()[0]
            payload["remote_in_sync"] = remote_head == head
            if not payload["remote_in_sync"]:
                payload["status"] = "warning"
                payload["reason"] = "remote_not_in_sync"
    return payload


def build_health(config: dict[str, Any], *, check_remote: bool = False) -> dict[str, Any]:
    now = datetime.now(CHINA_TZ)
    priority_dir = resolve_path(config, "paths.priority_dir")
    priority_list = resolve_path(config, "paths.priority_list_file")
    decrypted_dir = resolve_path(config, "paths.decrypted_dir")
    encrypted_dir = resolve_path(config, "account.database_dir")
    context_repo = resolve_path(config, "paths.context_repo")
    state_path = priority_dir / "增量更新状态.json"
    run_log_path = priority_dir / "增量更新日志.jsonl"

    config_errors = validate_config(config)
    priority_rows = read_json(priority_list, [])
    matched_rows = [
        row
        for row in priority_rows
        if isinstance(row, dict) and row.get("matched") and row.get("chat_id")
    ] if isinstance(priority_rows, list) else []
    state = read_json(state_path, {})
    state_groups = state.get("groups") if isinstance(state, dict) else {}
    if not isinstance(state_groups, dict):
        state_groups = {}

    index_files = [
        path for path in priority_dir.glob("*_话题索引.json") if "样例" not in path.name
    ] if priority_dir.exists() else []
    index_parse_errors = 0
    index_error_blocks = 0
    for path in index_files:
        payload = read_json(path, None)
        if not isinstance(payload, dict):
            index_parse_errors += 1
            continue
        errors = payload.get("errors") or []
        index_error_blocks += len(errors) if isinstance(errors, list) else 1

    pdf_files = [
        path for path in priority_dir.glob("*_话题索引.pdf") if "样例" not in path.name
    ] if priority_dir.exists() else []
    valid_pdfs = sum(1 for path in pdf_files if pdf_has_eof(path))
    run_log = parse_run_log(run_log_path)
    expected_groups = int(get_value(config, "weekly.expected_priority_groups", 20) or 20)

    last_data_until = str(state.get("last_data_until") or "") if isinstance(state, dict) else ""
    staleness_days: int | None = None
    if last_data_until:
        try:
            last_dt = datetime.strptime(last_data_until, "%Y-%m-%d %H:%M:%S").replace(tzinfo=CHINA_TZ)
            staleness_days = max(0, (now.date() - last_dt.date()).days)
        except ValueError:
            pass
    max_staleness = int(get_value(config, "weekly.max_staleness_days", 8) or 8)

    priority_ok = (
        len(matched_rows) == expected_groups
        and len(state_groups) == expected_groups
        and len(index_files) == expected_groups
        and index_parse_errors == 0
        and index_error_blocks == 0
        and len(pdf_files) == expected_groups
        and valid_pdfs == expected_groups
    )
    incremental_errors = sum(
        int(run_log.get(key) or 0)
        for key in ("decode_errors", "topic_errors", "db_errors")
    )
    incremental_ok = (
        bool(last_data_until)
        and staleness_days is not None
        and staleness_days <= max_staleness
        and incremental_errors == 0
    )
    backup = backup_status(context_repo, check_remote=check_remote)

    checks = {
        "config": {
            "status": "ok" if config.get("_meta", {}).get("exists") and not config_errors else "error",
            "errors": config_errors,
        },
        "databases": {
            "status": "ok" if count_databases(encrypted_dir) and count_databases(decrypted_dir) else "error",
            "encrypted": count_databases(encrypted_dir),
            "decrypted": count_databases(decrypted_dir),
        },
        "priority_indexes": {
            "status": "ok" if priority_ok else "error",
            "expected": expected_groups,
            "priority_rows": len(matched_rows),
            "state_groups": len(state_groups),
            "index_files": len(index_files),
            "index_parse_errors": index_parse_errors,
            "index_error_blocks": index_error_blocks,
            "pdf_files": len(pdf_files),
            "valid_pdfs": valid_pdfs,
        },
        "incremental_update": {
            "status": "ok" if incremental_ok else "warning",
            "last_run_at": state.get("last_run_at") if isinstance(state, dict) else None,
            "last_data_until": last_data_until or None,
            "staleness_days": staleness_days,
            "max_staleness_days": max_staleness,
            "groups_updated": run_log.get("groups_updated"),
            "new_messages": run_log.get("new_messages"),
            "errors": incremental_errors,
        },
        "backup": backup,
    }
    statuses = [item["status"] for item in checks.values()]
    overall = "error" if "error" in statuses else "warning" if "warning" in statuses else "ok"
    return {
        "schema_version": 1,
        "checked_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "overall": overall,
        "checks": checks,
    }


def print_human(payload: dict[str, Any]) -> None:
    labels = {
        "config": "统一配置",
        "databases": "数据库",
        "priority_indexes": "重点群索引",
        "incremental_update": "每周增量",
        "backup": "GitHub 备份",
    }
    icons = {"ok": "OK", "warning": "WARN", "error": "ERROR"}
    for key, label in labels.items():
        check = payload["checks"][key]
        details = ""
        if key == "databases":
            details = f" encrypted={check['encrypted']} decrypted={check['decrypted']}"
        elif key == "priority_indexes":
            details = (
                f" groups={check['state_groups']}/{check['expected']}"
                f" indexes={check['index_files']} errors={check['index_error_blocks']}"
                f" pdf={check['valid_pdfs']}/{check['pdf_files']}"
            )
        elif key == "incremental_update":
            details = (
                f" data_until={check['last_data_until']}"
                f" staleness_days={check['staleness_days']} errors={check['errors']}"
            )
        elif key == "backup":
            details = (
                f" branch={check.get('branch')} dirty={check.get('dirty_files')}"
                f" remote_in_sync={check.get('remote_in_sync')}"
            )
        print(f"[{icons[check['status']]}] {label}:{details}")
    print(f"[HEALTH] overall={payload['overall']} checked_at={payload['checked_at']}")


def main() -> int:
    parser = argparse.ArgumentParser(description="检查微信聊天知识库项目健康状态。")
    parser.add_argument("--config", type=Path, default=config_path())
    parser.add_argument("--json", action="store_true", help="只输出 JSON。")
    parser.add_argument("--check-remote", action="store_true", help="额外访问 GitHub 核对远端 HEAD；默认只看本地 origin/main 缓存。")
    parser.add_argument("--no-write", action="store_true", help="不写入运行状态/健康检查_latest.json。")
    args = parser.parse_args()

    config = load_project_config(args.config, require=True)
    payload = build_health(config, check_remote=args.check_remote)
    if not args.no_write:
        out_dir = resolve_path(config, "paths.runtime_status_dir")
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "健康检查_latest.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print_human(payload)
    return 0 if payload["overall"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
