from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from project_config import apply_model_environment, load_project_config, validate_config


class ProjectConfigTests(unittest.TestCase):
    def test_deep_merge_preserves_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "account": {"database_dir": "C:/synthetic/db"},
                        "chat": {"default_id": "synthetic-room@chatroom"},
                        "model": {"name": "synthetic-model"},
                    }
                ),
                encoding="utf-8",
            )
            config = load_project_config(path)

            self.assertEqual("synthetic-model", config["model"]["name"])
            self.assertEqual(120, config["model"]["topic_timeout_seconds"])
            self.assertEqual([], validate_config(config))

    def test_model_config_sets_only_missing_environment_defaults(self) -> None:
        config = load_project_config()
        config["model"]["name"] = "configured-model"
        with patch.dict(os.environ, {"WECHAT_SUMMARY_MODEL": "explicit-model"}, clear=False):
            apply_model_environment(config)
            self.assertEqual("explicit-model", os.environ["WECHAT_SUMMARY_MODEL"])
            self.assertIn("WECHAT_TOPIC_REQUEST_TIMEOUT", os.environ)


if __name__ == "__main__":
    unittest.main()
