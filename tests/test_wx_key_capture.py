from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from capture_wx_key import capture_verified_passphrase, redact_sensitive_text


class WxKeyCaptureTests(unittest.TestCase):
    def test_status_redaction_hides_keys_and_paths(self) -> None:
        secret = "a" * 64
        value = rf"captured {secret} from X:\synthetic\private\app.log"
        redacted = redact_sensitive_text(value)
        self.assertNotIn(secret, redacted)
        self.assertNotIn(r"X:\synthetic", redacted)
        self.assertIn("<密钥已隐藏>", redacted)
        self.assertIn("<本机路径>", redacted)

    def test_capture_orchestration_verifies_and_always_cleans_hook(self) -> None:
        candidate = bytes.fromhex("ab" * 32)

        class FakeHook:
            instances = []

            def __init__(self, _dll_path: Path) -> None:
                self.closed = False
                self.returned = False
                self.__class__.instances.append(self)

            def initialize(self, _pid: int) -> None:
                return None

            def poll_status(self):
                return []

            def poll_key(self):
                if self.returned:
                    return None
                self.returned = True
                return candidate

            def close(self) -> None:
                self.closed = True

        with patch("capture_wx_key.WxKeyHook", FakeHook), patch(
            "capture_wx_key.recovery.find_verifying_database",
            return_value=Path("synthetic.db"),
        ):
            result = capture_verified_passphrase(
                Path("synthetic.dll"),
                [1234],
                [Path("synthetic.db")],
                timeout_seconds=1,
                poll_interval_ms=20,
            )

        self.assertEqual(candidate, result)
        self.assertTrue(FakeHook.instances[0].closed)


if __name__ == "__main__":
    unittest.main()
