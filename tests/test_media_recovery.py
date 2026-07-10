from __future__ import annotations

import tempfile
import unittest
import struct
from pathlib import Path

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

from recover_media import DECODE_IMAGE_PATH, recover_images, scan_image_candidates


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

    @unittest.skipUnless(DECODE_IMAGE_PATH.exists(), "先运行 setup_optional_tools.ps1 安装图片解码依赖")
    def test_batch_recovery_decodes_synthetic_v2_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            attach = root / "attach"
            output = root / "output"
            image_dir = attach / "chat_hash" / "2026-07" / "Img"
            image_dir.mkdir(parents=True)
            key = "0123456789abcdef"
            plaintext = b"\x89PNG\r\n\x1a\n" + b"synthetic-png-payload"
            encrypted = AES.new(key.encode("ascii"), AES.MODE_ECB).encrypt(pad(plaintext, 16))
            payload = (
                b"\x07\x08V2\x08\x07"
                + struct.pack("<LL", len(plaintext), 0)
                + b"\x00"
                + encrypted
            )
            (image_dir / "sample.dat").write_bytes(payload)

            result = recover_images(
                attach,
                output,
                aes_key=key,
                xor_key=0x88,
                force=False,
                dry_run=False,
            )
            restored = output / "chat_hash" / "2026-07" / "sample.png"

            self.assertEqual(1, result["decoded"])
            self.assertEqual(plaintext, restored.read_bytes())


if __name__ == "__main__":
    unittest.main()
