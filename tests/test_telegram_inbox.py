"""`src.telegram_inbox` komut ayrıştırma, getUpdates ve kuyruk katmanı için birim testleri.

Ağa istek atılmaz: `fetch_commands` çağrılarına sahte bir session verilir ve geçici
klasörler kullanılır. Gerçek `.env` okunmaz (token/chat_id argüman olarak geçilir).
`python -m unittest tests.test_telegram_inbox -v` ile koşulur.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import tempfile
import unittest
from pathlib import Path

from src.telegram_inbox import (
    QUEUE_PATH,
    TelegramConflictError,
    enqueue,
    fetch_commands,
    help_text,
    load_queue,
    parse_command,
    pending_items,
    save_queue,
    update_item,
)


# --------------------------------------------------------------------------- sahte nesneler


class _FakeResp:
    def __init__(self, ok: bool = True, status_code: int = 200, payload: dict | None = None):
        self.ok = ok
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class _FakeSession:
    """Ağ yerine geçer; sırayla adım (istisna ya da yanıt) tüketir ve çağrıları kaydeder."""

    def __init__(self, steps):
        self._steps = list(steps)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append({"url": url, "params": params, "timeout": timeout})
        step = self._steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def _update(update_id: int, chat_id, message_id: int, date: int, text: str) -> dict:
    return {
        "update_id": update_id,
        "message": {
            "message_id": message_id,
            "date": date,
            "chat": {"id": chat_id},
            "text": text,
        },
    }


def _iso(unix_seconds: int) -> str:
    return dt.datetime.fromtimestamp(unix_seconds, tz=dt.timezone.utc).isoformat()


# --------------------------------------------------------------------------- parse_command


class ParseCommandTests(unittest.TestCase):
    def test_author_by_name(self):
        self.assertEqual(
            parse_command("/yazar Ayşe Demir"),
            {"cmd": "author", "name": "Ayşe Demir", "author_id": ""},
        )

    def test_author_by_openalex_id(self):
        self.assertEqual(
            parse_command("/yazar A1234567890"),
            {"cmd": "author", "name": "", "author_id": "A1234567890"},
        )

    def test_author_by_openalex_url(self):
        self.assertEqual(
            parse_command("/yazar https://openalex.org/A1234567890"),
            {"cmd": "author", "name": "", "author_id": "A1234567890"},
        )

    def test_author_by_openalex_url_with_authors_path(self):
        self.assertEqual(
            parse_command("/yazar https://openalex.org/authors/A1234567890"),
            {"cmd": "author", "name": "", "author_id": "A1234567890"},
        )

    def test_author_with_bot_mention(self):
        self.assertEqual(
            parse_command("/yazar@MyBot Ayşe Demir"),
            {"cmd": "author", "name": "Ayşe Demir", "author_id": ""},
        )

    def test_author_label_case_insensitive(self):
        self.assertEqual(
            parse_command("YAZAR: ayse demir"),
            {"cmd": "author", "name": "ayse demir", "author_id": ""},
        )

    def test_help_commands(self):
        self.assertEqual(parse_command("/yardim"), {"cmd": "help"})
        self.assertEqual(parse_command("/help"), {"cmd": "help"})

    def test_queue_command(self):
        self.assertEqual(parse_command("/kuyruk"), {"cmd": "queue"})

    def test_status_command(self):
        self.assertEqual(parse_command("/durum"), {"cmd": "status"})
        self.assertEqual(parse_command("/durum@MyBot"), {"cmd": "status"})
        self.assertEqual(parse_command("  /DURUM  "), {"cmd": "status"})

    def test_collapses_multiple_spaces(self):
        self.assertEqual(
            parse_command("/yazar   Ayşe Demir"),
            {"cmd": "author", "name": "Ayşe Demir", "author_id": ""},
        )

    def test_name_min_length_boundary(self):
        self.assertEqual(
            parse_command("/yazar Ali"),
            {"cmd": "author", "name": "Ali", "author_id": ""},
        )
        self.assertIsNone(parse_command("/yazar Al"))

    def test_name_max_length_boundary(self):
        self.assertIsNotNone(parse_command("/yazar " + "a" * 120))
        self.assertIsNone(parse_command("/yazar " + "a" * 121))

    def test_invalid_inputs_return_none(self):
        for bad in [
            "",
            "   ",
            "/yazar",
            "/yazar   ",
            "merhaba dünya",
            "bilinmeyen komut",
            "/bilinmeyen Mehmet",
            "/yazar@MyBot",
        ]:
            self.assertIsNone(parse_command(bad), f"beklenmeyen ayrıştırma: {bad!r}")

    def test_non_string_returns_none(self):
        self.assertIsNone(parse_command(None))
        self.assertIsNone(parse_command(123))


# --------------------------------------------------------------------------- fetch_commands


class FetchCommandsTests(unittest.TestCase):
    def test_fetches_own_chat_ignores_foreign_and_writes_highest_offset(self):
        with tempfile.TemporaryDirectory() as tmp:
            offset_path = Path(tmp) / "offset.txt"
            updates = [
                _update(101, 123, 7, 1700000000, "/yazar Ayşe Demir"),
                _update(105, 999, 8, 1700000001, "/yazar Yabancı Kişi"),
                _update(107, 123, 9, 1700000002, "/kuyruk"),
            ]
            session = _FakeSession([_FakeResp(payload={"ok": True, "result": updates})])

            result = fetch_commands("tok", "123", offset_path, session=session)

            self.assertEqual(len(result), 2)
            self.assertEqual(result[0]["name"], "Ayşe Demir")
            self.assertEqual(result[0]["update_id"], 101)
            self.assertEqual(result[0]["message_id"], 7)
            self.assertEqual(result[0]["date"], _iso(1700000000))
            self.assertEqual(result[1], {"cmd": "queue", "update_id": 107, "message_id": 9, "date": _iso(1700000002)})

            # Yabancı chat yok sayıldı (sonuçta yok) ama offset yine en yükseğe ilerledi.
            self.assertNotIn("Yabancı", str(result))
            self.assertEqual(offset_path.read_text(encoding="utf-8"), "107")

            # İlk çağrıda offset, kayıtlı (0) + 1 olarak gönderildi.
            sent = session.calls[0]
            self.assertEqual(sent["params"]["offset"], 1)
            self.assertEqual(sent["params"]["timeout"], 0)
            self.assertEqual(json.loads(sent["params"]["allowed_updates"]), ["message"])

    def test_advances_offset_on_next_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            offset_path = Path(tmp) / "offset.txt"
            offset_path.write_text("107", encoding="utf-8")
            updates = [_update(200, 123, 1, 1700000000, "/yazar Ali Veli")]
            session = _FakeSession([_FakeResp(payload={"ok": True, "result": updates})])

            result = fetch_commands("tok", "123", offset_path, session=session)

            self.assertEqual(len(result), 1)
            self.assertEqual(session.calls[0]["params"]["offset"], 108)
            self.assertEqual(offset_path.read_text(encoding="utf-8"), "200")

    def test_empty_result_leaves_offset_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            offset_path = Path(tmp) / "offset.txt"
            offset_path.write_text("107", encoding="utf-8")
            session = _FakeSession([_FakeResp(payload={"ok": True, "result": []})])

            result = fetch_commands("tok", "123", offset_path, session=session)

            self.assertEqual(result, [])
            self.assertEqual(offset_path.read_text(encoding="utf-8"), "107")

    def test_chat_id_compared_as_string(self):
        with tempfile.TemporaryDirectory() as tmp:
            offset_path = Path(tmp) / "offset.txt"
            updates = [_update(1, "123", 1, 1700000000, "/yazar Ali Veli")]
            session = _FakeSession([_FakeResp(payload={"ok": True, "result": updates})])

            result = fetch_commands("tok", "123", offset_path, session=session)

            self.assertEqual(len(result), 1)

    def test_network_error_returns_empty_keeps_offset_and_hides_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            offset_path = Path(tmp) / "offset.txt"
            offset_path.write_text("100", encoding="utf-8")
            session = _FakeSession([RuntimeError("boom https://api.telegram.org/bot/SECRETTOKEN")])

            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                result = fetch_commands("SECRETTOKEN", "123", offset_path, session=session)

            self.assertEqual(result, [])
            self.assertEqual(offset_path.read_text(encoding="utf-8"), "100")
            captured = out.getvalue()
            self.assertNotIn("SECRETTOKEN", captured)
            self.assertNotIn("api.telegram.org", captured)
            self.assertNotIn("boom", captured)  # istisna metni (URL içerebilir) basılmamalı

    def test_http_error_returns_empty_and_keeps_offset(self):
        with tempfile.TemporaryDirectory() as tmp:
            offset_path = Path(tmp) / "offset.txt"
            offset_path.write_text("100", encoding="utf-8")
            session = _FakeSession([_FakeResp(ok=False, status_code=500)])

            result = fetch_commands("tok", "123", offset_path, session=session)

            self.assertEqual(result, [])
            self.assertEqual(offset_path.read_text(encoding="utf-8"), "100")

    def test_json_error_returns_empty_and_keeps_offset(self):
        with tempfile.TemporaryDirectory() as tmp:
            offset_path = Path(tmp) / "offset.txt"
            offset_path.write_text("100", encoding="utf-8")
            session = _FakeSession([_FakeResp(ok=True, payload=None)])  # json() ValueError

            result = fetch_commands("tok", "123", offset_path, session=session)

            self.assertEqual(result, [])
            self.assertEqual(offset_path.read_text(encoding="utf-8"), "100")

    def test_timeout_parameter_passed_and_http_timeout_extended(self):
        with tempfile.TemporaryDirectory() as tmp:
            offset_path = Path(tmp) / "offset.txt"
            session = _FakeSession([_FakeResp(payload={"ok": True, "result": []})])

            fetch_commands("tok", "123", offset_path, session=session, timeout=50)

            sent = session.calls[0]
            self.assertEqual(sent["params"]["timeout"], 50)
            self.assertEqual(sent["timeout"], 65)

    def test_default_timeout_zero_keeps_previous_http_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            offset_path = Path(tmp) / "offset.txt"
            session = _FakeSession([_FakeResp(payload={"ok": True, "result": []})])

            fetch_commands("tok", "123", offset_path, session=session)

            sent = session.calls[0]
            self.assertEqual(sent["params"]["timeout"], 0)
            self.assertEqual(sent["timeout"], 30)

    def test_http_409_raises_conflict_error_without_token_or_offset_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            offset_path = Path(tmp) / "offset.txt"
            offset_path.write_text("100", encoding="utf-8")
            session = _FakeSession([_FakeResp(ok=False, status_code=409)])

            with self.assertRaises(TelegramConflictError) as ctx:
                fetch_commands("SECRETTOKEN", "123", offset_path, session=session, timeout=10)

            self.assertNotIn("SECRETTOKEN", str(ctx.exception))
            self.assertEqual(offset_path.read_text(encoding="utf-8"), "100")


# --------------------------------------------------------------------------- enqueue


class EnqueueTests(unittest.TestCase):
    def test_adds_author_command_with_defaults(self):
        queue = []
        returned, added = enqueue(queue, {"cmd": "author", "name": "Ayşe Demir", "author_id": ""})

        self.assertTrue(added)
        self.assertIs(returned, queue)
        self.assertEqual(len(queue), 1)
        item = queue[0]
        self.assertTrue(item["id"])
        self.assertEqual(item["name"], "Ayşe Demir")
        self.assertEqual(item["author_id"], "")
        self.assertEqual(item["status"], "pending")
        self.assertEqual(item["attempts"], 0)
        self.assertEqual(item["last_error"], "")
        self.assertTrue(item["requested_at"])

    def test_dedupes_turkish_ascii_same_name(self):
        queue = []
        enqueue(queue, {"cmd": "author", "name": "Ayşe Demir", "author_id": ""})
        _, added = enqueue(queue, {"cmd": "author", "name": "ayse demir", "author_id": ""})
        self.assertFalse(added)
        self.assertEqual(len(queue), 1)

    def test_dedupes_dotted_i_name(self):
        queue = []
        enqueue(queue, {"cmd": "author", "name": "İbrahim ŞAHİN", "author_id": ""})
        _, added = enqueue(queue, {"cmd": "author", "name": "ibrahim sahin", "author_id": ""})
        self.assertFalse(added)
        self.assertEqual(len(queue), 1)

    def test_dedupes_same_author_id_case_insensitive(self):
        queue = []
        enqueue(queue, {"cmd": "author", "name": "", "author_id": "A1234567890"})
        _, added = enqueue(queue, {"cmd": "author", "name": "", "author_id": "a1234567890"})
        self.assertFalse(added)
        self.assertEqual(len(queue), 1)

    def test_allows_different_authors(self):
        queue = []
        enqueue(queue, {"cmd": "author", "name": "Ayşe Demir", "author_id": ""})
        _, added = enqueue(queue, {"cmd": "author", "name": "Ali Veli", "author_id": ""})
        self.assertTrue(added)
        self.assertEqual(len(queue), 2)

    def test_does_not_block_when_existing_is_done(self):
        queue = []
        enqueue(queue, {"cmd": "author", "name": "Ayşe Demir", "author_id": ""})
        update_item(queue, queue[0]["id"], status="done")
        _, added = enqueue(queue, {"cmd": "author", "name": "Ayşe Demir", "author_id": ""})
        self.assertTrue(added)
        self.assertEqual(len(queue), 2)

    def test_blocks_on_waiting_choice_status(self):
        queue = []
        enqueue(queue, {"cmd": "author", "name": "Ayşe Demir", "author_id": ""})
        update_item(queue, queue[0]["id"], status="waiting_choice")
        _, added = enqueue(queue, {"cmd": "author", "name": "Ayşe Demir", "author_id": ""})
        self.assertFalse(added)
        self.assertEqual(len(queue), 1)

    def test_stale_waiting_choice_expires_and_does_not_block(self):
        base = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.timezone.utc)
        queue = []
        enqueue(queue, {"cmd": "author", "name": "Ayşe Demir", "author_id": ""}, now=base)
        update_item(queue, queue[0]["id"], status="waiting_choice")

        later = base + dt.timedelta(days=7, seconds=1)
        _, added = enqueue(
            queue,
            {"cmd": "author", "name": "Ayşe Demir", "author_id": ""},
            now=later,
        )

        self.assertTrue(added)
        self.assertEqual(len(queue), 2)
        self.assertEqual(queue[0]["status"], "expired")
        self.assertEqual(queue[1]["status"], "pending")

    def test_fresh_waiting_choice_within_7_days_still_blocks(self):
        base = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.timezone.utc)
        queue = []
        enqueue(queue, {"cmd": "author", "name": "Ayşe Demir", "author_id": ""}, now=base)
        update_item(queue, queue[0]["id"], status="waiting_choice")

        within = base + dt.timedelta(days=6, hours=23)
        _, added = enqueue(
            queue,
            {"cmd": "author", "name": "Ayşe Demir", "author_id": ""},
            now=within,
        )

        self.assertFalse(added)
        self.assertEqual(len(queue), 1)
        self.assertEqual(queue[0]["status"], "waiting_choice")

    def test_exactly_7_days_old_is_not_expired(self):
        base = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.timezone.utc)
        queue = []
        enqueue(queue, {"cmd": "author", "name": "Ali Veli", "author_id": ""}, now=base)
        update_item(queue, queue[0]["id"], status="waiting_choice")

        at_boundary = base + dt.timedelta(days=7)
        _, added = enqueue(
            queue,
            {"cmd": "author", "name": "Ali Veli", "author_id": ""},
            now=at_boundary,
        )

        self.assertFalse(added)
        self.assertEqual(queue[0]["status"], "waiting_choice")

    def test_author_id_request_resolves_latest_waiting_choice(self):
        base = dt.datetime(2026, 12, 10, 9, 0, tzinfo=dt.timezone.utc)
        queue = []
        enqueue(queue, {"cmd": "author", "name": "Birinci Kişi", "author_id": ""}, now=base)
        update_item(queue, queue[0]["id"], status="waiting_choice")
        enqueue(
            queue,
            {"cmd": "author", "name": "İkinci Kişi", "author_id": ""},
            now=base + dt.timedelta(hours=1),
        )
        update_item(queue, queue[1]["id"], status="waiting_choice")

        later = base + dt.timedelta(days=1)
        _, added = enqueue(
            queue,
            {"cmd": "author", "name": "", "author_id": "A1234567890"},
            now=later,
        )

        self.assertTrue(added)
        self.assertEqual(len(queue), 3)
        self.assertEqual(queue[0]["status"], "waiting_choice")
        self.assertEqual(queue[1]["status"], "resolved")
        self.assertEqual(queue[2]["status"], "pending")
        self.assertEqual(queue[2]["author_id"], "A1234567890")

    def test_name_request_does_not_resolve_waiting_choice(self):
        base = dt.datetime(2026, 12, 10, 9, 0, tzinfo=dt.timezone.utc)
        queue = []
        enqueue(queue, {"cmd": "author", "name": "Birinci Kişi", "author_id": ""}, now=base)
        update_item(queue, queue[0]["id"], status="waiting_choice")

        _, added = enqueue(
            queue,
            {"cmd": "author", "name": "Başka Kişi", "author_id": ""},
            now=base + dt.timedelta(hours=2),
        )

        self.assertTrue(added)
        self.assertEqual(queue[0]["status"], "waiting_choice")
        self.assertEqual(queue[1]["status"], "pending")

    def test_author_id_request_does_not_resolve_expired_waiting_choice(self):
        base = dt.datetime(2026, 12, 1, 9, 0, tzinfo=dt.timezone.utc)
        queue = []
        enqueue(queue, {"cmd": "author", "name": "Eski Kişi", "author_id": ""}, now=base)
        update_item(queue, queue[0]["id"], status="waiting_choice")

        later = base + dt.timedelta(days=8)
        _, added = enqueue(
            queue,
            {"cmd": "author", "name": "", "author_id": "A1234567890"},
            now=later,
        )

        self.assertTrue(added)
        self.assertEqual(queue[0]["status"], "expired")
        self.assertEqual(queue[1]["author_id"], "A1234567890")


# --------------------------------------------------------------------------- kuyruk G/Ç ve yardımcılar


class QueueIoTests(unittest.TestCase):
    def test_save_load_round_trip_preserves_turkish(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "q.json"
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
            save_queue(path, queue)
            self.assertEqual(load_queue(path), queue)
            self.assertFalse(list(Path(tmp).glob("*.tmp")))  # atomik yazım kalıntısı olmamalı

    def test_load_missing_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_queue(Path(tmp) / "yok.json"), [])

    def test_load_corrupt_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "q.json"
            path.write_text("{bozuk json", encoding="utf-8")
            self.assertEqual(load_queue(path), [])

    def test_save_creates_parent_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a" / "b" / "q.json"
            save_queue(path, [])
            self.assertTrue(path.exists())
            self.assertEqual(load_queue(path), [])


class QueueHelperTests(unittest.TestCase):
    def test_pending_items_filters_by_status(self):
        queue = [
            {"id": "1", "status": "pending"},
            {"id": "2", "status": "waiting_choice"},
            {"id": "3", "status": "done"},
            {"id": "4", "status": "pending"},
        ]
        self.assertEqual([i["id"] for i in pending_items(queue)], ["1", "4"])

    def test_update_item_modifies_matching_id(self):
        queue = [
            {"id": "1", "status": "pending", "attempts": 0},
            {"id": "2", "status": "pending", "attempts": 0},
        ]
        update_item(queue, "1", status="done", attempts=3, last_error="err")
        self.assertEqual(queue[0]["status"], "done")
        self.assertEqual(queue[0]["attempts"], 3)
        self.assertEqual(queue[0]["last_error"], "err")
        self.assertEqual(queue[1]["status"], "pending")

    def test_update_item_missing_id_is_noop(self):
        queue = [{"id": "1", "status": "pending"}]
        update_item(queue, "yok", status="done")
        self.assertEqual(queue, [{"id": "1", "status": "pending"}])

    def test_help_text_mentions_commands_and_retention_note(self):
        text = help_text()
        self.assertIn("/yazar", text)
        self.assertIn("/kuyruk", text)
        self.assertIn("/durum", text)
        self.assertIn("birkaç saniye içinde", text)
        self.assertNotIn("30 dakikada bir", text)
        self.assertIn("24 saat", text)

    def test_queue_path_constants_live_under_state_dir(self):
        self.assertIn("state", QUEUE_PATH.parts)


if __name__ == "__main__":
    unittest.main()
