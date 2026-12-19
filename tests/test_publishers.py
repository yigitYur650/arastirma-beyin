"""`src.publishers` Telegram gönderim katmanı için birim testleri.

Ağa istek atılmaz: `requests.post` ve kimlik bilgisi yükleyicisi mock'lanır.
pytest olsa da olmasa da çalışır; `python -m unittest tests.test_publishers -v` ile koşulur.
"""

from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.publishers import (
    send_telegram_alert,
    send_telegram_brief,
    split_for_telegram,
    sync_rclone,
)


class _FakeResp:
    def __init__(self, ok: bool = True, status_code: int = 200, text: str = ""):
        self.ok = ok
        self.status_code = status_code
        self.text = text


class SplitForTelegramTests(unittest.TestCase):
    def test_short_text_returns_single_part(self):
        self.assertEqual(split_for_telegram("kısa mesaj"), ["kısa mesaj"])

    def test_empty_text_returns_empty_list(self):
        self.assertEqual(split_for_telegram(""), [])

    def test_multiline_text_splits_at_line_boundaries(self):
        lines = ["x" * 20 for _ in range(10)]
        text = "\n".join(lines)
        parts = split_for_telegram(text, limit=50)
        self.assertTrue(all(0 < len(p) <= 50 for p in parts))
        self.assertEqual(len(parts), 5)
        self.assertEqual("\n".join(parts), text)

    def test_single_long_line_is_hard_split(self):
        text = "a" * 100
        parts = split_for_telegram(text, limit=30)
        self.assertEqual(parts, ["a" * 30, "a" * 30, "a" * 30, "a" * 10])
        self.assertEqual("".join(parts), text)

    def test_long_line_after_short_lines(self):
        text = "ccc\n" + "a" * 20 + "\nbbb"
        parts = split_for_telegram(text, limit=5)
        # 20 karakterlik satır sert bölünür; içerik satır satır korunur.
        self.assertEqual(parts, ["ccc", "aaaaa", "aaaaa", "aaaaa", "aaaaa", "bbb"])


class SendTelegramBriefTests(unittest.TestCase):
    def setUp(self):
        self.creds = patch("src.publishers._load_telegram_creds", return_value=("tok", "123"))
        self.creds.start()
        self.addCleanup(self.creds.stop)

    def _call(self, card_text: str, brief_path: str = "", week: str = "2026-50") -> bool:
        return send_telegram_brief(card_text, brief_path, week)

    def test_sends_with_html_parse_mode_and_does_not_escape(self):
        card = '<b>Kart</b>\n<a href="https://x">link</a>'
        with patch("src.publishers.requests.post") as post:
            post.return_value = _FakeResp(ok=True)
            self.assertTrue(self._call(card))
            payload = post.call_args_list[0].kwargs["json"]
            self.assertEqual(payload["parse_mode"], "HTML")
            self.assertEqual(payload["text"], card)

    def test_retries_without_parse_mode_on_parse_error(self):
        resp1 = _FakeResp(ok=False, status_code=400, text='{"description":"Bad Request: can\'t parse entities"}')
        resp2 = _FakeResp(ok=True)
        with patch("src.publishers.requests.post", side_effect=[resp1, resp2]) as post:
            self.assertTrue(self._call("<b>bozuk</b> etiket"))
            self.assertEqual(post.call_count, 2)
            first = post.call_args_list[0].kwargs["json"]
            self.assertEqual(first["parse_mode"], "HTML")
            self.assertEqual(first["text"], "<b>bozuk</b> etiket")
            second = post.call_args_list[1].kwargs["json"]
            self.assertNotIn("parse_mode", second)
            self.assertEqual(second["text"], "bozuk etiket")

    def test_long_card_is_split_into_multiple_messages(self):
        card = "a" * 4000 + "\n" + "b" * 100
        with patch("src.publishers.requests.post") as post:
            post.return_value = _FakeResp(ok=True)
            self.assertTrue(self._call(card))
            self.assertEqual(post.call_count, 3)
            texts = [c.kwargs["json"]["text"] for c in post.call_args_list]
            self.assertEqual(texts, ["a" * 3900, "a" * 100, "b" * 100])

    def test_failing_part_returns_false(self):
        with patch("src.publishers.requests.post", return_value=_FakeResp(ok=False, status_code=500, text="boom")) as post:
            self.assertFalse(self._call("<b>kart</b>"))
            self.assertEqual(post.call_count, 1)

    def test_empty_card_uses_fallback_message(self):
        with patch("src.publishers.requests.post") as post:
            post.return_value = _FakeResp(ok=True)
            self.assertTrue(self._call(""))
            payload = post.call_args_list[0].kwargs["json"]
            self.assertIn("2. Beyin Haftalık Raporu", payload["text"])

    def test_dry_run_writes_preview_and_skips_network(self):
        with tempfile.TemporaryDirectory() as tmp, patch("src.publishers.LOGS_DIR", Path(tmp)), patch(
            "src.publishers.requests.post"
        ) as post:
            self.assertFalse(send_telegram_brief("<b>kart</b>", "", "2026-50", dry_run=True))
            post.assert_not_called()
            preview = Path(tmp) / "dry_run_telegram_card_2026-50.txt"
            self.assertTrue(preview.exists())
            self.assertIn("<b>kart</b>", preview.read_text(encoding="utf-8"))


class SendTelegramAlertTests(unittest.TestCase):
    def setUp(self):
        self.creds = patch("src.publishers._load_telegram_creds", return_value=("tok", "123"))
        self.creds.start()
        self.addCleanup(self.creds.stop)

    def test_alert_escapes_plain_text_and_sends_html(self):
        with patch("src.publishers.requests.post") as post:
            post.return_value = _FakeResp(ok=True)
            self.assertTrue(send_telegram_alert("Uyarı: a < b & c"))
            payload = post.call_args_list[0].kwargs["json"]
            self.assertEqual(payload["parse_mode"], "HTML")
            self.assertEqual(payload["text"], "Uyarı: a &lt; b &amp; c")

    def test_alert_returns_false_without_credentials(self):
        with patch("src.publishers._load_telegram_creds", return_value=("", "")):
            self.assertFalse(send_telegram_alert("merhaba"))


class SyncRcloneTests(unittest.TestCase):
    def test_command_includes_flags_and_preserves_yazarlar_include(self):
        fake_proc = SimpleNamespace(returncode=0, stdout="", stderr="")
        with patch("src.publishers.shutil.which", return_value="rclone"), patch(
            "src.publishers.subprocess.run", return_value=fake_proc
        ) as run:
            ok = sync_rclone({"rclone_remote": "gdrive:NotebookLM"})
            self.assertTrue(ok)
            cmd = run.call_args.args[0]
            self.assertIn("--local-no-preallocate", cmd)
            self.assertIn("--local-no-sparse", cmd)
            includes = [cmd[i + 1] for i, arg in enumerate(cmd) if arg == "--include"]
            self.assertIn("yazarlar/**", includes)

    def test_failure_prints_only_last_15_lines(self):
        lines = [f"err-{i:02d}" for i in range(30)]
        fake_proc = SimpleNamespace(returncode=1, stdout="", stderr="\n".join(lines))
        buf = io.StringIO()
        with patch("src.publishers.shutil.which", return_value="rclone"), patch(
            "src.publishers.subprocess.run", return_value=fake_proc
        ), redirect_stdout(buf):
            self.assertFalse(sync_rclone({"rclone_remote": "gdrive:NotebookLM"}))
        out = buf.getvalue()
        self.assertIn("err-15", out)
        self.assertIn("err-29", out)
        self.assertNotIn("err-14", out)
        self.assertNotIn("err-00", out)


if __name__ == "__main__":
    unittest.main()
