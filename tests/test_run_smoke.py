"""`src/run.py` duman testi: `run_pipeline` uçtan uca mock'larla çalışır.

Gerçek `agy`/ağ çağrısı yapılmaz; `brain/`, `state/` ve `logs/` geçici klasöre
yönlendirilir. `python -m unittest discover -s tests -v` ile koşulur.
"""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import run


class RunPipelineDryRunSmokeTest(unittest.TestCase):
    def test_dry_run_force_returns_zero_without_name_error(self):
        tmp = Path(tempfile.mkdtemp(prefix="run_smoke_"))
        tmp_brain = tmp / "brain"
        tmp_state = tmp / "state"
        tmp_logs = tmp / "logs"
        tmp_raw = tmp / "raw"
        for folder in (tmp_brain, tmp_state, tmp_logs, tmp_raw):
            folder.mkdir(parents=True, exist_ok=True)

        with patch.dict(os.environ, {"SECOND_BRAIN_DIR": str(tmp_brain)}):
            args = run.prepare_environment(["--dry-run", "--force"])

        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch("src.utils.STATE_DIR", tmp_state))
            stack.enter_context(patch("src.utils.LOGS_DIR", tmp_logs))
            stack.enter_context(patch("src.utils.DATA_RAW_DIR", tmp_raw))
            stack.enter_context(patch("src.utils.ensure_dirs", lambda: None))
            stack.enter_context(patch("src.state_manager.STATE_DIR", tmp_state))
            stack.enter_context(patch("src.publishers.LOGS_DIR", tmp_logs))

            stack.enter_context(patch("src.agy_client.check_agy_session", return_value=(True, "ok")))
            stack.enter_context(patch("src.fetchers.fetch_module_sources", return_value={"items": [], "stats": {}}))
            stack.enter_context(patch("src.inbox_processor.process_inbox", return_value=None))
            stack.enter_context(patch("src.publishers.send_telegram_alert", return_value=None))
            stack.enter_context(patch("src.publishers.send_telegram_brief", return_value=None))
            stack.enter_context(patch("src.publishers.sync_rclone", return_value=None))
            stack.enter_context(patch("src.publishers.test_telegram", return_value=0))
            stack.enter_context(
                patch("src.publishers.update_dashboard", return_value=str(tmp / "DASHBOARD.md"))
            )
            stack.enter_context(patch("src.synthesize.map_module_signals", return_value={}))
            stack.enter_context(patch("src.synthesize.reduce_module", return_value={"ok": True}))
            stack.enter_context(
                patch(
                    "src.synthesize.run_module_web_search",
                    return_value={"queries": [], "results": []},
                )
            )
            stack.enter_context(
                patch(
                    "src.synthesize.run_cross_synthesis",
                    return_value={"telegram_card": "", "cross_brief_path": ""},
                )
            )

            with contextlib.redirect_stdout(out):
                code = run.run_pipeline(args)

        printed = out.getvalue()
        self.assertNotIn("NameError", printed)
        self.assertEqual(code, 0, f"run_pipeline rc={code}\n{printed}")
        self.assertTrue(any(tmp_state.glob("run_*.json")), "checkpoint geçici state/ altına yazılmalı")


if __name__ == "__main__":
    unittest.main()
