from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from health_check import pdf_has_eof


class HealthCheckTests(unittest.TestCase):
    def test_pdf_eof_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good = root / "good.pdf"
            bad = root / "bad.pdf"
            good.write_bytes(b"%PDF-1.4\ncontent\n%%EOF\n")
            bad.write_bytes(b"%PDF-1.4\ntruncated")
            self.assertTrue(pdf_has_eof(good))
            self.assertFalse(pdf_has_eof(bad))


if __name__ == "__main__":
    unittest.main()
