from __future__ import annotations

import argparse
import ctypes
import hashlib
import re
import sys
import time
from ctypes import wintypes
from pathlib import Path
from typing import Iterable

import auto_recover_wechat4 as recovery
from project_config import get_value, load_project_config, resolve_path


TH32CS_SNAPPROCESS = 0x00000002
MAX_PATH = 260


def redact_sensitive_text(value: object) -> str:
    text = str(value or "").replace("\r", " ").replace("\n", " ")
    text = re.sub(r"\b[0-9a-fA-F]{64}\b", "<密钥已隐藏>", text)
    text = re.sub(r"(?i)[a-z]:\\[^\s,;]+", "<本机路径>", text)
    return text[:500]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * MAX_PATH),
    ]


def find_process_ids(process_names: Iterable[str]) -> list[int]:
    if sys.platform != "win32":
        return []
    wanted = {name.lower() for name in process_names}
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        raise OSError(ctypes.get_last_error(), "CreateToolhelp32Snapshot failed")
    result: list[int] = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.lower() in wanted:
                result.append(int(entry.th32ProcessID))
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return sorted(set(result))


class WxKeyHook:
    def __init__(self, dll_path: Path) -> None:
        self.dll = ctypes.CDLL(str(dll_path))
        self.dll.InitializeHook.argtypes = [wintypes.DWORD]
        self.dll.InitializeHook.restype = ctypes.c_bool
        self.dll.PollKeyData.argtypes = [ctypes.c_char_p, ctypes.c_int]
        self.dll.PollKeyData.restype = ctypes.c_bool
        self.dll.GetStatusMessage.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
        self.dll.GetStatusMessage.restype = ctypes.c_bool
        self.dll.CleanupHook.argtypes = []
        self.dll.CleanupHook.restype = ctypes.c_bool
        self.dll.GetLastErrorMsg.argtypes = []
        self.dll.GetLastErrorMsg.restype = ctypes.c_char_p
        self.initialized = False

    def initialize(self, pid: int) -> None:
        if not self.dll.InitializeHook(pid):
            raw = self.dll.GetLastErrorMsg() or b"hook initialization failed"
            message = raw.decode("utf-8", errors="replace")
            raise RuntimeError(redact_sensitive_text(message))
        self.initialized = True

    def poll_key(self) -> bytes | None:
        buffer = ctypes.create_string_buffer(128)
        if not self.dll.PollKeyData(buffer, len(buffer)):
            return None
        raw = buffer.value.decode("ascii", errors="ignore").strip()
        ctypes.memset(buffer, 0, len(buffer))
        if not re.fullmatch(r"[0-9a-fA-F]{64}", raw):
            return None
        return bytes.fromhex(raw)

    def poll_status(self) -> list[tuple[int, str]]:
        result: list[tuple[int, str]] = []
        while True:
            buffer = ctypes.create_string_buffer(1024)
            level = ctypes.c_int(0)
            if not self.dll.GetStatusMessage(buffer, len(buffer), ctypes.byref(level)):
                break
            message = buffer.value.decode("utf-8", errors="replace")
            result.append((int(level.value), redact_sensitive_text(message)))
        return result

    def close(self) -> None:
        if self.initialized:
            self.dll.CleanupHook()
            self.initialized = False


def capture_verified_passphrase(
    dll_path: Path,
    pids: Iterable[int],
    db_files: list[Path],
    *,
    timeout_seconds: int,
    poll_interval_ms: int,
) -> bytes:
    errors: list[str] = []
    for pid in pids:
        hook = WxKeyHook(dll_path)
        try:
            hook.initialize(pid)
            print(f"[INFO] hook 已连接微信进程 pid={pid}，等待数据库读取事件。")
            deadline = time.monotonic() + timeout_seconds
            while time.monotonic() < deadline:
                for level, message in hook.poll_status():
                    if message:
                        print(f"[HOOK-L{level}] {message}")
                candidate = hook.poll_key()
                if candidate is not None:
                    fingerprint = hashlib.sha256(candidate).hexdigest()[:12]
                    if recovery.find_verifying_database(candidate, db_files):
                        print(f"[OK] 捕获候选已通过数据库 HMAC 验证 fingerprint={fingerprint}")
                        return candidate
                    print(f"[WARN] 捕获候选未通过当前数据库验证 fingerprint={fingerprint}")
                time.sleep(max(0.02, poll_interval_ms / 1000))
            errors.append(f"pid={pid}: timeout")
        except (OSError, RuntimeError) as exc:
            errors.append(f"pid={pid}: {redact_sensitive_text(exc)}")
        finally:
            hook.close()
    raise RuntimeError("未捕获到可验证 passphrase；" + " | ".join(errors))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="微信 4.x wx_key hook 捕获入口；密钥只在内存中验证，不打印、不写普通日志。"
    )
    parser.add_argument("--pid", type=int, action="append", help="指定微信 PID；可重复传入。")
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--db-dir", type=Path)
    parser.add_argument("--keys-file", type=Path)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--timeout", type=int)
    parser.add_argument("--poll-ms", type=int)
    parser.add_argument("--capture-only", action="store_true", help="只验证捕获成功，不派生和解密。")
    parser.add_argument("--derive-only", action="store_true", help="只生成每库密钥映射，不解密数据库。")
    args = parser.parse_args()

    if sys.platform != "win32":
        raise SystemExit("wx_key hook 入口仅支持 Windows x64。")
    config = load_project_config(require=True)
    dll_path = args.dll or resolve_path(config, "paths.wx_key_dll")
    db_dir = args.db_dir or resolve_path(config, "account.database_dir")
    keys_file = args.keys_file or resolve_path(config, "paths.keys_file")
    out_dir = args.out_dir or resolve_path(config, "paths.decrypted_dir")
    if not dll_path.exists():
        raise FileNotFoundError(f"wx_key.dll 不存在: {dll_path}")
    db_files = recovery.collect_databases(db_dir)
    if not db_files:
        raise RuntimeError("当前配置的数据目录中没有可验证的加密数据库。")
    process_names = [str(item) for item in get_value(config, "hook.process_names", ["Weixin.exe"])]
    pids = args.pid or find_process_ids(process_names)
    if not pids:
        raise RuntimeError("未发现微信进程，请先启动并登录标准微信 PC 版。")
    timeout = args.timeout or int(get_value(config, "hook.capture_timeout_seconds", 120))
    poll_ms = args.poll_ms or int(get_value(config, "hook.poll_interval_ms", 100))

    passphrase = capture_verified_passphrase(
        dll_path,
        pids,
        db_files,
        timeout_seconds=timeout,
        poll_interval_ms=poll_ms,
    )
    if args.capture_only:
        print("[DONE] 已捕获并验证；未持久化 passphrase。")
        return 0
    total, success, failed = recovery.recover_with_passphrase(
        passphrase,
        db_dir,
        keys_file,
        out_dir,
        derive_only=args.derive_only,
    )
    if args.derive_only:
        print(f"[DONE] 已派生并验证 {total}/{total} 个数据库密钥。")
    else:
        print(f"[DONE] captured_and_recovered={success}/{total}, failed={failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
