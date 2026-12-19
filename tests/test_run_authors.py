"""`src.run_authors.main` --dry-run davranışı için birim testleri.

Gerçek `state/` ve `brain/` klasörlerine dokunulmaz; `src.utils` yolları, kuyruk yolu ve tüm
ağ/Telegram/rclone/agy sınırları mock'lanır. `process_request` mock'lanır.
`python -m unittest discover -s tests -v` ile koşulur.
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import src.run_authors as run_authors
import src.utils as utils
from src.telegram_inbox import load_queue, save_queue

_UTILS_DIR_ATTRS = (
    "MODULES_DIR",
    "COMMUNITY_MODULES_DIR",
    "ARCHIVED_MODULES_DIR",
    "CONFIG_DIR",
    "BRAIN_DIR",
    "INBOX_DIR",
    "INBOX_PROCESSED_DIR",
    "CROSS_SYNTHESIS_DIR",
    "CONCEPTS_DIR",
    "DATA_RAW_DIR",
    "STATE_DIR",
    "LOGS_DIR",
)


class RunAuthorsDryRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="run_authors_test_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state_dir = self.tmp / "state"
        self.logs_dir = self.tmp / "logs"
        self.queue_path = self.state_dir / "author_queue.json"
        self.offset_path = self.state_dir / "telegram_offset.txt"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    def test_dry_run_skips_telegram_sends_and_rclone_and_isolates_queue(self):
        queue = [
            {
                "id": "abc12345",
                "name": "Ayşe Demir",
                "author_id": "",
                "status": "pending",
                "requested_at": "2026-12-18T12:00:00+00:00",
                "attempts": 0,
                "last_error": "",
            }
        ]
        save_queue(self.queue_path, queue)
        real_queue_before = self.queue_path.read_text(encoding="utf-8")
        self.offset_path.write_text("555", encoding="utf-8")

        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)

        # utils yollarını geçici klasöre taşı: gerçek state/ ve brain/ oluşturulmaz/değişmez.
        stack.enter_context(
            mock.patch.dict(
                "os.environ",
                {"SECOND_BRAIN_DIR": str(self.logs_dir / "dryrun_brain")},
                clear=False,
            )
        )
        dir_map = {
            "MODULES_DIR": self.tmp / "modules",
            "COMMUNITY_MODULES_DIR": self.tmp / "modules" / "community",
            "ARCHIVED_MODULES_DIR": self.tmp / "modules" / "_archived",
            "CONFIG_DIR": self.tmp / "config",
            "BRAIN_DIR": self.logs_dir / "dryrun_brain",
            "INBOX_DIR": self.logs_dir / "dryrun_brain" / "inbox",
            "INBOX_PROCESSED_DIR": self.logs_dir / "dryrun_brain" / "inbox" / "_processed",
            "CROSS_SYNTHESIS_DIR": self.logs_dir / "dryrun_brain" / "_cross_synthesis",
            "CONCEPTS_DIR": self.logs_dir / "dryrun_brain" / "_kavramlar",
            "DATA_RAW_DIR": self.tmp / "data" / "raw",
            "STATE_DIR": self.state_dir,
            "LOGS_DIR": self.logs_dir,
        }
        for attr in _UTILS_DIR_ATTRS:
            stack.enter_context(mock.patch.object(utils, attr, dir_map[attr]))

        stack.enter_context(mock.patch.object(run_authors, "ROOT_DIR", self.tmp))
        stack.enter_context(mock.patch.object(sys, "argv", ["run_authors.py", "--dry-run"]))

        fetch_commands = mock.MagicMock(return_value=[])
        send_html = mock.MagicMock(return_value=True)
        send_alert = mock.MagicMock(return_value=True)
        sync_rclone = mock.MagicMock(return_value=True)
        load_creds = mock.MagicMock(return_value=("tok", "123"))
        process_request = mock.MagicMock(return_value=("done", "Özet üretildi"))

        stack.enter_context(mock.patch("src.telegram_inbox.QUEUE_PATH", self.queue_path))
        stack.enter_context(mock.patch("src.telegram_inbox.OFFSET_PATH", self.offset_path))
        stack.enter_context(mock.patch("src.telegram_inbox.fetch_commands", fetch_commands))
        stack.enter_context(mock.patch("src.publishers._send_message_with_html_fallback", send_html))
        stack.enter_context(mock.patch("src.publishers.send_telegram_alert", send_alert))
        stack.enter_context(mock.patch("src.publishers.sync_rclone", sync_rclone))
        stack.enter_context(mock.patch("src.publishers._load_telegram_creds", load_creds))
        stack.enter_context(mock.patch("src.author_digest.process_request", process_request))

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = run_authors.main()

        captured = out.getvalue()
        self.assertEqual(rc, 0, captured)
        self.assertIn("[DRY-RUN] Telegram okunmadı; yalnızca kuyrukta bekleyenler işlenir", captured)

        # Hiçbir Telegram okuma/gönderme yapılmadı, rclone çağrılmadı.
        fetch_commands.assert_not_called()
        send_html.assert_not_called()
        send_alert.assert_not_called()
        sync_rclone.assert_not_called()
        load_creds.assert_not_called()

        # Offset değişmedi, gerçek kuyruk dosyası bayt bayt aynı kaldı.
        self.assertEqual(self.offset_path.read_text(encoding="utf-8"), "555")
        self.assertEqual(self.queue_path.read_text(encoding="utf-8"), real_queue_before)

        # İşlem yapıldı ve sonuç dry-run kuyruk dosyasına yazıldı (SECOND_BRAIN_DIR'in yanına).
        process_request.assert_called_once()
        dryrun_queue_path = self.logs_dir / "dryrun_author_queue.json"
        self.assertTrue(dryrun_queue_path.is_file())
        dryrun_queue = load_queue(dryrun_queue_path)
        self.assertEqual(len(dryrun_queue), 1)
        self.assertEqual(dryrun_queue[0]["status"], "done")
        self.assertEqual(dryrun_queue[0]["attempts"], 1)

    def test_dry_run_with_name_writes_only_dryrun_queue(self):
        save_queue(self.queue_path, [])
        real_queue_before = self.queue_path.read_text(encoding="utf-8")

        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(
            mock.patch.dict(
                "os.environ",
                {"SECOND_BRAIN_DIR": str(self.logs_dir / "dryrun_brain")},
                clear=False,
            )
        )
        dir_map = {
            "MODULES_DIR": self.tmp / "modules",
            "COMMUNITY_MODULES_DIR": self.tmp / "modules" / "community",
            "ARCHIVED_MODULES_DIR": self.tmp / "modules" / "_archived",
            "CONFIG_DIR": self.tmp / "config",
            "BRAIN_DIR": self.logs_dir / "dryrun_brain",
            "INBOX_DIR": self.logs_dir / "dryrun_brain" / "inbox",
            "INBOX_PROCESSED_DIR": self.logs_dir / "dryrun_brain" / "inbox" / "_processed",
            "CROSS_SYNTHESIS_DIR": self.logs_dir / "dryrun_brain" / "_cross_synthesis",
            "CONCEPTS_DIR": self.logs_dir / "dryrun_brain" / "_kavramlar",
            "DATA_RAW_DIR": self.tmp / "data" / "raw",
            "STATE_DIR": self.state_dir,
            "LOGS_DIR": self.logs_dir,
        }
        for attr in _UTILS_DIR_ATTRS:
            stack.enter_context(mock.patch.object(utils, attr, dir_map[attr]))
        stack.enter_context(mock.patch.object(run_authors, "ROOT_DIR", self.tmp))
        stack.enter_context(
            mock.patch.object(sys, "argv", ["run_authors.py", "--dry-run", "--name", "Ali Veli"])
        )

        fetch_commands = mock.MagicMock(return_value=[])
        send_alert = mock.MagicMock(return_value=True)
        send_html = mock.MagicMock(return_value=True)
        sync_rclone = mock.MagicMock(return_value=True)
        process_request = mock.MagicMock(return_value=("done", "Özet"))

        stack.enter_context(mock.patch("src.telegram_inbox.QUEUE_PATH", self.queue_path))
        stack.enter_context(mock.patch("src.telegram_inbox.OFFSET_PATH", self.offset_path))
        stack.enter_context(mock.patch("src.telegram_inbox.fetch_commands", fetch_commands))
        stack.enter_context(mock.patch("src.publishers._send_message_with_html_fallback", send_html))
        stack.enter_context(mock.patch("src.publishers.send_telegram_alert", send_alert))
        stack.enter_context(mock.patch("src.publishers.sync_rclone", sync_rclone))
        stack.enter_context(mock.patch("src.author_digest.process_request", process_request))

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = run_authors.main()

        self.assertEqual(rc, 0, out.getvalue())
        fetch_commands.assert_not_called()
        send_html.assert_not_called()
        send_alert.assert_not_called()
        sync_rclone.assert_not_called()
        self.assertEqual(self.queue_path.read_text(encoding="utf-8"), real_queue_before)
        dryrun_queue = load_queue(self.logs_dir / "dryrun_author_queue.json")
        self.assertEqual(len(dryrun_queue), 1)
        self.assertEqual(dryrun_queue[0]["name"], "Ali Veli")
        self.assertEqual(dryrun_queue[0]["status"], "done")

    def _isolate(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(
            mock.patch.dict(
                "os.environ",
                {"SECOND_BRAIN_DIR": str(self.logs_dir / "dryrun_brain")},
                clear=False,
            )
        )
        dir_map = {
            "MODULES_DIR": self.tmp / "modules",
            "COMMUNITY_MODULES_DIR": self.tmp / "modules" / "community",
            "ARCHIVED_MODULES_DIR": self.tmp / "modules" / "_archived",
            "CONFIG_DIR": self.tmp / "config",
            "BRAIN_DIR": self.logs_dir / "dryrun_brain",
            "INBOX_DIR": self.logs_dir / "dryrun_brain" / "inbox",
            "INBOX_PROCESSED_DIR": self.logs_dir / "dryrun_brain" / "inbox" / "_processed",
            "CROSS_SYNTHESIS_DIR": self.logs_dir / "dryrun_brain" / "_cross_synthesis",
            "CONCEPTS_DIR": self.logs_dir / "dryrun_brain" / "_kavramlar",
            "DATA_RAW_DIR": self.tmp / "data" / "raw",
            "STATE_DIR": self.state_dir,
            "LOGS_DIR": self.logs_dir,
        }
        for attr in _UTILS_DIR_ATTRS:
            stack.enter_context(mock.patch.object(utils, attr, dir_map[attr]))
        stack.enter_context(mock.patch.object(run_authors, "ROOT_DIR", self.tmp))
        return stack

    def test_default_run_does_not_call_telegram_fetch_and_processes_pending(self):
        save_queue(
            self.queue_path,
            [
                {
                    "id": "p1",
                    "name": "Ali Veli",
                    "author_id": "",
                    "status": "pending",
                    "requested_at": "2026-12-19T09:00:00+00:00",
                    "attempts": 0,
                    "last_error": "",
                }
            ],
        )
        stack = self._isolate()
        stack.enter_context(mock.patch.object(sys, "argv", ["run_authors.py"]))
        fetch_commands = mock.MagicMock(return_value=[])
        send_html = mock.MagicMock(return_value=True)
        send_alert = mock.MagicMock(return_value=True)
        sync_rclone = mock.MagicMock(return_value=True)
        load_creds = mock.MagicMock(return_value=("tok", "123"))
        process_request = mock.MagicMock(return_value=("done", "Özet üretildi"))
        stack.enter_context(mock.patch("src.telegram_inbox.QUEUE_PATH", self.queue_path))
        stack.enter_context(mock.patch("src.telegram_inbox.OFFSET_PATH", self.offset_path))
        stack.enter_context(mock.patch("src.telegram_inbox.fetch_commands", fetch_commands))
        stack.enter_context(mock.patch("src.publishers._send_message_with_html_fallback", send_html))
        stack.enter_context(mock.patch("src.publishers.send_telegram_alert", send_alert))
        stack.enter_context(mock.patch("src.publishers.sync_rclone", sync_rclone))
        stack.enter_context(mock.patch("src.publishers._load_telegram_creds", load_creds))
        stack.enter_context(mock.patch("src.author_digest.process_request", process_request))

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = run_authors.main()

        captured = out.getvalue()
        self.assertEqual(rc, 0, captured)
        self.assertIn("[BİLGİ] Telegram'ı dinleyici (listen_authors.py) okur", captured)
        fetch_commands.assert_not_called()
        load_creds.assert_not_called()
        send_html.assert_not_called()
        process_request.assert_called_once()
        queue = load_queue(self.queue_path)
        self.assertEqual(queue[0]["status"], "done")
        self.assertEqual(queue[0]["attempts"], 1)
        sync_rclone.assert_called_once()

    def test_poll_once_reads_telegram_and_handles_commands(self):
        save_queue(self.queue_path, [])
        stack = self._isolate()
        stack.enter_context(mock.patch.object(sys, "argv", ["run_authors.py", "--poll-once"]))
        cmds = [{"cmd": "author", "name": "Ali Veli", "author_id": "", "update_id": 1, "message_id": 2, "date": ""}]
        fetch_commands = mock.MagicMock(return_value=cmds)
        send_html = mock.MagicMock(return_value=True)
        send_alert = mock.MagicMock(return_value=True)
        sync_rclone = mock.MagicMock(return_value=True)
        load_creds = mock.MagicMock(return_value=("tok", "123"))
        process_request = mock.MagicMock(return_value=("done", "Özet"))
        stack.enter_context(mock.patch("src.telegram_inbox.QUEUE_PATH", self.queue_path))
        stack.enter_context(mock.patch("src.telegram_inbox.OFFSET_PATH", self.offset_path))
        stack.enter_context(mock.patch("src.telegram_inbox.fetch_commands", fetch_commands))
        stack.enter_context(mock.patch("src.publishers._send_message_with_html_fallback", send_html))
        stack.enter_context(mock.patch("src.publishers.send_telegram_alert", send_alert))
        stack.enter_context(mock.patch("src.publishers.sync_rclone", sync_rclone))
        stack.enter_context(mock.patch("src.publishers._load_telegram_creds", load_creds))
        stack.enter_context(mock.patch("src.author_digest.process_request", process_request))

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = run_authors.main()

        self.assertEqual(rc, 0, out.getvalue())
        fetch_commands.assert_called_once()
        sent_texts = [call.args[2] for call in send_html.call_args_list]
        self.assertTrue(any("Sıraya alındı: Ali Veli" in t for t in sent_texts), sent_texts)
        process_request.assert_called_once()
        queue = load_queue(self.queue_path)
        self.assertEqual(queue[0]["status"], "done")


if __name__ == "__main__":
    unittest.main()
