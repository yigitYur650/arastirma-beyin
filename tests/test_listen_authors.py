"""`src.listen_authors` için birim testleri: backoff, tek örnek PID kontrolü ve `--once` turu.

Gerçek `state/`, `logs/`, `brain/` klasörlerine dokunulmaz; tüm ağ/Telegram/agy/rclone
sınırları mock'lanır ve geçici klasörler kullanılır.
`python -m unittest discover -s tests -v` ile koşulur.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import src.listen_authors as listen_authors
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


class BackoffTests(unittest.TestCase):
    def test_next_backoff_doubles_up_to_cap(self):
        self.assertEqual(listen_authors.next_backoff(0), 2)
        self.assertEqual(listen_authors.next_backoff(1), 2)
        self.assertEqual(listen_authors.next_backoff(2), 4)
        self.assertEqual(listen_authors.next_backoff(4), 8)
        self.assertEqual(listen_authors.next_backoff(8), 16)
        self.assertEqual(listen_authors.next_backoff(16), 32)
        self.assertEqual(listen_authors.next_backoff(32), 60)
        self.assertEqual(listen_authors.next_backoff(60), 60)
        self.assertEqual(listen_authors.next_backoff(500), 60)


class _TempStateMixin:
    def _make_tmp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="listen_authors_test_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state_dir = self.tmp / "state"
        self.logs_dir = self.tmp / "logs"
        self.config_dir = self.tmp / "config"
        for d in (self.state_dir, self.logs_dir, self.config_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.queue_path = self.state_dir / "author_queue.json"
        self.offset_path = self.state_dir / "telegram_offset.txt"
        self.pid_path = self.state_dir / "listener.pid"

    def _isolated_stack(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        dir_map = {
            "MODULES_DIR": self.tmp / "modules",
            "COMMUNITY_MODULES_DIR": self.tmp / "modules" / "community",
            "ARCHIVED_MODULES_DIR": self.tmp / "modules" / "_archived",
            "CONFIG_DIR": self.config_dir,
            "BRAIN_DIR": self.tmp / "brain",
            "INBOX_DIR": self.tmp / "brain" / "inbox",
            "INBOX_PROCESSED_DIR": self.tmp / "brain" / "inbox" / "_processed",
            "CROSS_SYNTHESIS_DIR": self.tmp / "brain" / "_cross_synthesis",
            "CONCEPTS_DIR": self.tmp / "brain" / "_kavramlar",
            "DATA_RAW_DIR": self.tmp / "data" / "raw",
            "STATE_DIR": self.state_dir,
            "LOGS_DIR": self.logs_dir,
        }
        for attr in _UTILS_DIR_ATTRS:
            stack.enter_context(mock.patch.object(utils, attr, dir_map[attr]))
        stack.enter_context(mock.patch("src.telegram_inbox.QUEUE_PATH", self.queue_path))
        stack.enter_context(mock.patch("src.telegram_inbox.OFFSET_PATH", self.offset_path))
        return stack


class PidSingleInstanceTests(_TempStateMixin, unittest.TestCase):
    def setUp(self):
        self._make_tmp()

    def _dead_pid(self) -> int:
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()
        return proc.pid

    def test_living_pid_blocks_claim(self):
        self._isolated_stack()
        self.pid_path.write_text(str(os.getpid()), encoding="utf-8")

        self.assertTrue(listen_authors._pid_alive(os.getpid()))
        self.assertFalse(listen_authors.claim_pid_file())
        self.assertEqual(self.pid_path.read_text(encoding="utf-8").strip(), str(os.getpid()))

    def test_own_living_pid_exits_zero_from_main(self):
        stack = self._isolated_stack()
        self.pid_path.write_text(str(os.getpid()), encoding="utf-8")
        load_creds = mock.MagicMock(return_value=("tok", "123"))
        fetch_commands = mock.MagicMock(return_value=[])
        stack.enter_context(mock.patch("src.publishers._load_telegram_creds", load_creds))
        stack.enter_context(mock.patch("src.telegram_inbox.fetch_commands", fetch_commands))

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = listen_authors.main(["--once"])

        self.assertEqual(rc, 0, out.getvalue())
        self.assertIn("zaten çalışıyor", out.getvalue())
        fetch_commands.assert_not_called()
        load_creds.assert_not_called()
        # Canlı örneğin PID dosyası silinmemeli.
        self.assertEqual(self.pid_path.read_text(encoding="utf-8").strip(), str(os.getpid()))

    def test_dead_pid_allows_claim_and_release_deletes_file(self):
        self._isolated_stack()
        dead_pid = self._dead_pid()
        self.assertFalse(listen_authors._pid_alive(dead_pid))
        self.pid_path.write_text(str(dead_pid), encoding="utf-8")

        self.assertTrue(listen_authors.claim_pid_file())
        self.assertEqual(self.pid_path.read_text(encoding="utf-8").strip(), str(os.getpid()))

        listen_authors.release_pid_file()
        self.assertFalse(self.pid_path.exists())


class ListenerOnceTests(_TempStateMixin, unittest.TestCase):
    def setUp(self):
        self._make_tmp()

    def test_once_cycle_handles_commands_processes_queue_syncs_and_returns_zero(self):
        stack = self._isolated_stack()
        cmds = [{"cmd": "author", "name": "Ali Veli", "author_id": "", "update_id": 1, "message_id": 2, "date": ""}]
        fetch_commands = mock.MagicMock(return_value=cmds)
        send_html = mock.MagicMock(return_value=True)
        send_alert = mock.MagicMock(return_value=True)
        sync_rclone = mock.MagicMock(return_value=True)
        load_creds = mock.MagicMock(return_value=("tok-secret-123", "123"))
        process_request = mock.MagicMock(return_value=("done", "Özet üretildi"))
        stack.enter_context(mock.patch("src.telegram_inbox.fetch_commands", fetch_commands))
        stack.enter_context(mock.patch("src.publishers._send_message_with_html_fallback", send_html))
        stack.enter_context(mock.patch("src.publishers.send_telegram_alert", send_alert))
        stack.enter_context(mock.patch("src.publishers.sync_rclone", sync_rclone))
        stack.enter_context(mock.patch("src.publishers._load_telegram_creds", load_creds))
        stack.enter_context(mock.patch("src.author_digest.process_request", process_request))

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = listen_authors.main(["--once"])

        captured = out.getvalue()
        self.assertEqual(rc, 0, captured)

        # fetch_commands timeout=0 ile bir kez çağrıldı.
        fetch_commands.assert_called_once()
        _, kwargs = fetch_commands.call_args
        self.assertEqual(kwargs.get("timeout"), 0)

        # "✅ Sıraya alındı" onayı Telegram'a gitti.
        sent_texts = [call.args[2] for call in send_html.call_args_list]
        self.assertTrue(any("Sıraya alındı: Ali Veli" in t for t in sent_texts), sent_texts)

        # Kuyruk işlendi, rclone bir kez senkronize edildi.
        process_request.assert_called_once()
        sync_rclone.assert_called_once()
        send_alert.assert_not_called()
        queue = load_queue(self.queue_path)
        self.assertEqual(len(queue), 1)
        self.assertEqual(queue[0]["status"], "done")
        self.assertEqual(queue[0]["attempts"], 1)

        # PID dosyası çıkışta silindi.
        self.assertFalse(self.pid_path.exists())

        # Log dosyası bugünün tarihiyle yazıldı ve token içermiyor.
        log_file = self.logs_dir / f"listener_{dt.date.today().isoformat()}.log"
        self.assertTrue(log_file.is_file(), list(self.logs_dir.iterdir()))
        log_text = log_file.read_text(encoding="utf-8")
        self.assertIn("Tek tur bitti", log_text)
        self.assertNotIn("tok-secret-123", log_text)
        self.assertNotIn("tok-secret-123", captured)

    def test_once_with_empty_queue_and_no_commands_still_returns_zero(self):
        stack = self._isolated_stack()
        save_queue(self.queue_path, [])
        fetch_commands = mock.MagicMock(return_value=[])
        sync_rclone = mock.MagicMock(return_value=True)
        stack.enter_context(mock.patch("src.telegram_inbox.fetch_commands", fetch_commands))
        stack.enter_context(mock.patch("src.publishers._send_message_with_html_fallback", mock.MagicMock(return_value=True)))
        stack.enter_context(mock.patch("src.publishers.send_telegram_alert", mock.MagicMock(return_value=True)))
        stack.enter_context(mock.patch("src.publishers.sync_rclone", sync_rclone))
        stack.enter_context(mock.patch("src.publishers._load_telegram_creds", mock.MagicMock(return_value=("tok", "123"))))
        stack.enter_context(mock.patch("src.author_digest.process_request", mock.MagicMock()))

        with contextlib.redirect_stdout(io.StringIO()):
            rc = listen_authors.main(["--once"])

        self.assertEqual(rc, 0)
        fetch_commands.assert_called_once()
        sync_rclone.assert_not_called()
        self.assertFalse(self.pid_path.exists())


if __name__ == "__main__":
    unittest.main()
