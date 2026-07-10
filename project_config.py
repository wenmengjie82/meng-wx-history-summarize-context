from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "wechat_history.config.json"
CONFIG_ENV = "WECHAT_HISTORY_CONFIG"


DEFAULT_CONFIG: dict[str, Any] = {
    "version": 1,
    "account": {
        "wxid": "",
        "account_dir": "",
        "database_dir": "",
    },
    "chat": {
        "default_id": "",
        "default_name": "",
        "priority_names": [],
    },
    "paths": {
        "wx_key_log": "~/AppData/Roaming/wx_key/app.log",
        "keys_file": "all_keys.json",
        "decrypted_dir": "解密后的数据库",
        "chat_exports_dir": "导出的聊天记录",
        "daily_summary_dir": "导出的聊天记录/每日总结",
        "monthly_report_dir": "导出的聊天记录/月报",
        "group_scan_dir": "导出的聊天记录/群聊扫描",
        "priority_dir": "导出的聊天记录/重点群聊",
        "priority_list_file": "导出的聊天记录/重点群聊/重点群聊清单_2026-06-28.json",
        "moments_output_dir": "导出的朋友圈/我的朋友圈",
        "media_output_dir": "导出的媒体",
        "runtime_status_dir": "运行状态",
        "context_repo": "../meng-wx-history-summarize-context-publish",
        "wx_key_dll": "third_party/wx_key/assets/dll/wx_key.dll",
    },
    "model": {
        "provider": "deepseek",
        "api_key_env": "DEEPSEEK_API_KEY",
        "base_url": "https://api.deepseek.com",
        "name": "deepseek-chat",
        "topic_timeout_seconds": 120,
        "topic_network_retries": 2,
    },
    "media": {
        "attach_dir": "",
        "image_aes_key_env": "WECHAT_IMAGE_AES_KEY",
        "image_xor_key": 136,
    },
    "hook": {
        "process_names": ["Weixin.exe"],
        "capture_timeout_seconds": 120,
        "poll_interval_ms": 100,
    },
    "weekly": {
        "data_lag_days": 1,
        "max_staleness_days": 8,
        "expected_priority_groups": 20,
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def config_path(explicit: str | Path | None = None) -> Path:
    candidate = explicit or os.environ.get(CONFIG_ENV) or DEFAULT_CONFIG_PATH
    path = Path(os.path.expandvars(os.path.expanduser(str(candidate))))
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def load_project_config(
    explicit: str | Path | None = None,
    *,
    require: bool = False,
) -> dict[str, Any]:
    path = config_path(explicit)
    if not path.exists():
        if require:
            raise FileNotFoundError(
                f"配置文件不存在: {path}. 请复制 wechat_history.config.example.json 后填写本机值。"
            )
        payload: dict[str, Any] = {}
    else:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(payload, dict):
            raise ValueError(f"配置文件顶层必须是 JSON object: {path}")
    merged = _deep_merge(DEFAULT_CONFIG, payload)
    merged["_meta"] = {"path": str(path), "exists": path.exists()}
    return merged


def get_value(config: dict[str, Any], dotted_key: str, default: Any = None) -> Any:
    current: Any = config
    for part in dotted_key.split("."):
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current


def resolve_path(
    config: dict[str, Any],
    dotted_key: str,
    fallback: str | Path | None = None,
) -> Path:
    raw = get_value(config, dotted_key, fallback)
    if not raw:
        if dotted_key == "account.database_dir":
            account_dir = get_value(config, "account.account_dir", "")
            raw = Path(str(account_dir)) / "db_storage" if account_dir else ""
        elif dotted_key == "media.attach_dir":
            account_dir = get_value(config, "account.account_dir", "")
            raw = Path(str(account_dir)) / "msg" / "attach" if account_dir else ""
    if not raw:
        return Path()
    path = Path(os.path.expandvars(os.path.expanduser(str(raw))))
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def apply_model_environment(config: dict[str, Any]) -> None:
    model = config.get("model") or {}
    mappings = {
        "DEEPSEEK_BASE_URL": model.get("base_url"),
        "WECHAT_SUMMARY_MODEL": model.get("name"),
        "WECHAT_TOPIC_REQUEST_TIMEOUT": model.get("topic_timeout_seconds"),
        "WECHAT_TOPIC_NETWORK_RETRIES": model.get("topic_network_retries"),
    }
    for env_name, value in mappings.items():
        if value not in (None, ""):
            os.environ.setdefault(env_name, str(value))

    configured_key_env = str(model.get("api_key_env") or "").strip()
    if configured_key_env and configured_key_env not in {
        "DEEPSEEK_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
    }:
        secret = os.environ.get(configured_key_env)
        if secret:
            os.environ.setdefault("DEEPSEEK_API_KEY", secret)


def validate_config(config: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    version = config.get("version")
    if version != 1:
        errors.append(f"不支持的配置版本: {version!r}")
    for key in ("account.database_dir", "chat.default_id"):
        if not str(get_value(config, key, "") or "").strip():
            errors.append(f"缺少配置: {key}")
    default_chat = str(get_value(config, "chat.default_id", "") or "")
    if default_chat and not default_chat.endswith("@chatroom"):
        errors.append("chat.default_id 必须以 @chatroom 结尾")
    priority_names = get_value(config, "chat.priority_names", [])
    if not isinstance(priority_names, list):
        errors.append("chat.priority_names 必须是数组")
    timeout = get_value(config, "model.topic_timeout_seconds", 0)
    retries = get_value(config, "model.topic_network_retries", -1)
    if not isinstance(timeout, int) or timeout <= 0:
        errors.append("model.topic_timeout_seconds 必须是正整数")
    if not isinstance(retries, int) or retries < 0:
        errors.append("model.topic_network_retries 必须是非负整数")
    return errors
