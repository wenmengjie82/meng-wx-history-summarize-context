from __future__ import annotations

import unittest

from capture_wx_key import redact_sensitive_text


class WxKeyCaptureTests(unittest.TestCase):
    def test_status_redaction_hides_keys_and_paths(self) -> None:
        secret = "a" * 64
        value = rf"captured {secret} from X:\synthetic\private\app.log"
        redacted = redact_sensitive_text(value)
        self.assertNotIn(secret, redacted)
        self.assertNotIn(r"X:\synthetic", redacted)
        self.assertIn("<密钥已隐藏>", redacted)
        self.assertIn("<本机路径>", redacted)


if __name__ == "__main__":
    unittest.main()
