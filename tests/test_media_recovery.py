from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from recover_media import scan_image_candidates


class MediaRecoveryTests(unittest.TestCase):
    def test_image_scan_classifies_cache_formats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            image_dir = Path(tmp) / "chat_hash" / "2026-07" / "Img"
            image_dir.mkdir(parents=True)
            (image_dir / "v2.dat").write_bytes(b"\x07\x08V2\x08\x07payload")
            (image_dir / "v1.dat").write_bytes(b"\x07\x08V1\x08\x07payload")
            (image_dir / "legacy.dat").write_bytes(b"legacy")

            result = scan_image_candidates(Path(tmp))

            self.assertEqual({"total": 3, "v2": 1, "v1": 1, "legacy": 1}, result)


if __name__ == "__main__":
    unittest.main()
