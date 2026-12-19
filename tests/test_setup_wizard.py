"""`src.setup_wizard` birim testleri.

Telegram/HTTP, alt süreç ve girdi/çıktı katmanları enjekte edilerek mock'lanır;
gerçek ağ, `agy`, Task Scheduler veya Telegram isteği YAPILMAZ.
`python -m unittest discover -s tests` ile koşulur.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import yaml

from src import setup_wizard as sw
from src.doctor import CheckResult

ROOT = Path(__file__).resolve().parent.parent
REAL_CONFIG = ROOT / "config" / "global.yaml"


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self.ok = 200 <= status_code < 400
        self._payload = payload if payload is not None else {}

    def json(self):
        return self._payload


class ScriptedAsk:
    """Sırayla önceden verilen cevapları döndürür ve çağrılan prompt'ları kaydeder."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        if not self.answers:
            return ""
        return self.answers.pop(0)


class SetupWizardHelperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wizard_test_"))

    def test_find_chat_in_updates_picks_latest_message(self):
        data = {
            "ok": True,
            "result": [
                {"message": {"chat": {"id": 111, "first_name": "Eski"}}},
                {
                    "message": {
                        "chat": {
                            "id": 222,
                            "first_name": "Ayşe",
                            "last_name": "Demir",
                            "username": "aysedemir",
                        }
                    }
                },
            ],
        }
        chat = sw.find_chat_in_updates(data)
        self.assertEqual(chat["id"], 222)
        self.assertIn("Ayşe Demir", chat["label"])
        self.assertIn("@aysedemir", chat["label"])
        self.assertIsNone(sw.find_chat_in_updates({"ok": True, "result": []}))
        self.assertIsNone(sw.find_chat_in_updates({}))

    def test_update_env_file_preserves_other_lines_and_creates(self):
        env_path = self.tmp / ".env"
        env_path.write_text(
            "# Başlık yorumu\nTELEGRAM_BOT_TOKEN=eski\nTELEGRAM_CHAT_ID=eski_chat\nDIGER=korunacak\n",
            encoding="utf-8",
        )
        sw.update_env_file(env_path, {"TELEGRAM_BOT_TOKEN": "yeni_token", "TELEGRAM_CHAT_ID": "999"})
        content = env_path.read_text(encoding="utf-8")
        self.assertIn("# Başlık yorumu", content)
        self.assertIn("DIGER=korunacak", content)
        self.assertIn("TELEGRAM_BOT_TOKEN=yeni_token", content)
        self.assertIn("TELEGRAM_CHAT_ID=999", content)
        self.assertNotIn("eski_chat", content)
        self.assertIn("\n", content)
        self.assertNotIn("\r\n", content)

        fresh = self.tmp / "yeni" / ".env"
        sw.update_env_file(fresh, {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "1"})
        self.assertEqual(fresh.read_text(encoding="utf-8").splitlines(), ["TELEGRAM_BOT_TOKEN=t", "TELEGRAM_CHAT_ID=1"])

    def test_reader_profile_update_preserves_yaml_comments_and_values(self):
        cfg = self.tmp / "global.yaml"
        shutil.copyfile(REAL_CONFIG, cfg)
        profile = "Ayşe Demir; sistem analisti adayı, haftalık AI araştırmalarını takip ediyor."
        ok = sw.update_reader_profile_file(cfg, profile)
        self.assertTrue(ok)
        text = cfg.read_text(encoding="utf-8")
        self.assertIn("# Modüler 2. Beyin — Küresel Sistem Ayarları", text)
        self.assertIn("# Yerel Antigravity CLI", text)
        self.assertIn("# Sentez raporlarının dili", text)
        data = yaml.safe_load(text)
        self.assertEqual(data["language"], "tr")
        self.assertEqual(data["agy_timeout_seconds"], 180)
        self.assertIn(profile, data["reader_profile"])
        self.assertNotIn("<kendini", data["reader_profile"])
        # Tekrar çalıştırmak idempotent olmalı
        self.assertTrue(sw.update_reader_profile_file(cfg, profile))
        data2 = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        self.assertEqual(data2["reader_profile"], data["reader_profile"])
        self.assertEqual(text.count("reader_profile:"), cfg.read_text(encoding="utf-8").count("reader_profile:"))

    def test_update_yaml_scalar_preserves_other_content(self):
        cfg = self.tmp / "global.yaml"
        shutil.copyfile(REAL_CONFIG, cfg)
        path = "G:/Drive'ım/NotebookLM/SecondBrain"
        self.assertTrue(sw.update_yaml_scalar_file(cfg, "rclone_remote", path))
        text = cfg.read_text(encoding="utf-8")
        self.assertIn("# Opsiyonel Google Drive / NotebookLM rclone hedefi", text)
        self.assertIn("reader_profile: |", text)
        data = yaml.safe_load(text)
        self.assertEqual(data["rclone_remote"], path)
        self.assertEqual(data["language"], "tr")

    def test_detect_google_drive_from_fake_drive_list(self):
        drives = [
            {"Name": "C", "Root": "C:\\", "Description": "Windows"},
            {"Name": "G", "Root": "G:\\", "Description": "Google Drive"},
        ]
        candidates = sw.detect_google_drive(drives, isdir=lambda p: p == "G:/Drive'ım")
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["path"], "G:/Drive'ım/NotebookLM/SecondBrain")

        # Açıklama boş olsa bile kök dizindeki "My Drive" klasörü algılanır
        drives2 = [{"Name": "H", "Root": "H:\\", "Description": ""}]
        candidates2 = sw.detect_google_drive(drives2, isdir=lambda p: p == "H:/My Drive")
        self.assertEqual(candidates2[0]["path"], "H:/My Drive/NotebookLM/SecondBrain")

        none = sw.detect_google_drive(
            [{"Name": "C", "Root": "C:\\", "Description": "Windows"}], isdir=lambda p: False
        )
        self.assertEqual(none, [])


class SetupWizardFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wizard_flow_"))
        self.cfg = self.tmp / "global.yaml"
        shutil.copyfile(REAL_CONFIG, self.cfg)
        self.env = self.tmp / ".env"
        self.secret = "987654:SUPER_SECRET_TOKEN_XYZ"

    def _telegram_wizard(self, answers, get_me_payload=None, updates_payload=None, get_me_error=None):
        said = []
        asked = ScriptedAsk(answers)
        calls = {"get": [], "post": []}

        def http_get(url, **kwargs):
            calls["get"].append(url)
            if url.endswith("/getMe"):
                if get_me_error is not None:
                    raise get_me_error
                return FakeResponse(200, get_me_payload or {"ok": True, "result": {"username": "ayse_bot"}})
            if url.endswith("/getUpdates"):
                return FakeResponse(
                    200,
                    updates_payload
                    or {
                        "ok": True,
                        "result": [
                            {
                                "message": {
                                    "chat": {
                                        "id": 555,
                                        "first_name": "Ayşe",
                                        "last_name": "Demir",
                                        "username": "aysedemir",
                                    }
                                }
                            }
                        ],
                    },
                )
            raise AssertionError(f"beklenmeyen GET: {url}")

        def http_post(url, **kwargs):
            calls["post"].append((url, kwargs))
            return FakeResponse(200, {"ok": True, "result": {}})

        wizard = sw.SetupWizard(
            ask=asked,
            say=said.append,
            ask_secret=lambda prompt: self.secret,
            http_get=http_get,
            http_post=http_post,
            env_path=self.env,
            config_path=self.cfg,
            run=lambda *a, **k: self.fail("run çağrılmamalı"),
            find_agy=lambda: "C:/agy.exe",
            check_session=lambda: (True, ""),
            run_doctor=lambda offline=False: [CheckResult("A", "ok", "iyi")],
        )
        return wizard, asked, said, calls

    def test_telegram_chat_discovery_confirmation_and_send(self):
        wizard, asked, said, calls = self._telegram_wizard(["", "e"])
        ok = wizard.step_telegram()
        self.assertTrue(ok)
        env_text = self.env.read_text(encoding="utf-8")
        self.assertIn(f"TELEGRAM_BOT_TOKEN={self.secret}", env_text)
        self.assertIn("TELEGRAM_CHAT_ID=555", env_text)
        self.assertEqual(len(calls["post"]), 1)
        post_url, post_kwargs = calls["post"][0]
        self.assertTrue(post_url.endswith("/sendMessage"))
        self.assertEqual(str(post_kwargs["json"]["chat_id"]), "555")
        self.assertEqual(post_kwargs["json"]["text"], sw.WIZARD_CONNECT_MESSAGE)
        output = "\n".join(said) + "\n".join(asked.prompts)
        self.assertNotIn(self.secret, output)
        self.assertTrue(any("Bu sohbet sen misin" in p for p in asked.prompts))
        self.assertTrue(any("Ayşe Demir" in p for p in asked.prompts))
        self.assertTrue(any("@ayse_bot" in line for line in said))

    def test_telegram_token_never_appears_in_error_output(self):
        wizard, asked, said, _calls = self._telegram_wizard(
            [],
            get_me_error=RuntimeError(f"https://api.telegram.org/bot{self.secret}/getMe patladı"),
        )
        self.assertFalse(wizard.step_telegram())
        output = "\n".join(said) + "\n".join(asked.prompts)
        self.assertNotIn(self.secret, output)
        self.assertNotIn("api.telegram.org", output)

    def test_telegram_retries_three_times_then_manual_entry(self):
        # 3 kez boş getUpdates, ardından elle giriş onayı ve chat ID
        answers = ["", "", "", "e", "777"]
        wizard, asked, said, calls = self._telegram_wizard(
            answers,
            updates_payload={"ok": True, "result": []},
        )
        ok = wizard.step_telegram()
        self.assertTrue(ok)
        env_text = self.env.read_text(encoding="utf-8")
        self.assertIn("TELEGRAM_CHAT_ID=777", env_text)
        updates_calls = [u for u in calls["get"] if u.endswith("/getUpdates")]
        self.assertEqual(len(updates_calls), 3)
        self.assertTrue(any("elle" in p.lower() for p in asked.prompts))

    def test_telegram_idempotent_when_already_configured(self):
        self.env.write_text(
            f"TELEGRAM_BOT_TOKEN={self.secret}\nTELEGRAM_CHAT_ID=555\nDIGER=1\n",
            encoding="utf-8",
        )
        wizard, asked, said, calls = self._telegram_wizard(["h"])
        ok = wizard.step_telegram()
        self.assertTrue(ok)
        self.assertTrue(any("zaten ayarlı" in line for line in said))
        self.assertTrue(any("değiştirmek ister misin" in p for p in asked.prompts))
        self.assertEqual(calls["get"], [])
        self.assertEqual(self.env.read_text(encoding="utf-8").count("DIGER=1"), 1)

    def test_drive_step_writes_yaml_and_creates_folder(self):
        said = []
        asked = ScriptedAsk(["e"])
        created = []

        def fake_mkdir(path, parents=False, exist_ok=False):
            created.append(str(path))

        wizard = sw.SetupWizard(
            ask=asked,
            say=said.append,
            env_path=self.env,
            config_path=self.cfg,
            drives=[
                {"Name": "C", "Root": "C:\\", "Description": "Windows"},
                {"Name": "G", "Root": "G:\\", "Description": "Google Drive"},
            ],
            isdir=lambda p: p == "G:/Drive'ım",
            mkdir=fake_mkdir,
            run=lambda *a, **k: self.fail("run çağrılmamalı"),
            find_agy=lambda: "C:/agy.exe",
            check_session=lambda: (True, ""),
            run_doctor=lambda offline=False: [CheckResult("A", "ok", "iyi")],
        )
        ok = wizard.step_drive()
        self.assertTrue(ok)
        self.assertEqual([Path(c) for c in created], [Path("G:/Drive'ım/NotebookLM/SecondBrain")])
        data = yaml.safe_load(self.cfg.read_text(encoding="utf-8"))
        self.assertEqual(data["rclone_remote"], "G:/Drive'ım/NotebookLM/SecondBrain")
        self.assertIn("# Yerel Antigravity CLI", self.cfg.read_text(encoding="utf-8"))
        self.assertTrue(any("Google Drive bulundu" in p for p in asked.prompts))

    def test_reader_profile_step_writes_and_preserves_comments(self):
        said = []
        asked = ScriptedAsk(["Ayşe Demir, Örnek Üniversitesi öğrencisi ve sistem analisti adayı."])
        wizard = sw.SetupWizard(
            ask=asked,
            say=said.append,
            env_path=self.env,
            config_path=self.cfg,
            run_doctor=lambda offline=False: [CheckResult("A", "ok", "iyi")],
        )
        ok = wizard.step_reader_profile()
        self.assertTrue(ok)
        text = self.cfg.read_text(encoding="utf-8")
        self.assertIn("# Sentez raporlarının dili", text)
        data = yaml.safe_load(text)
        self.assertIn("Ayşe Demir", data["reader_profile"])
        self.assertNotIn("<kendini", data["reader_profile"])

    def test_non_interactive_never_asks(self):
        said = []
        calls = {"ask": 0, "secret": 0, "run": 0}

        def fail_ask(prompt):
            calls["ask"] += 1
            raise AssertionError("non-interactive ask çağırmamalı")

        def fail_secret(prompt):
            calls["secret"] += 1
            raise AssertionError("non-interactive ask_secret çağırmamalı")

        def fail_run(*args, **kwargs):
            calls["run"] += 1
            raise AssertionError("non-interactive run çağırmamalı")

        doctor_calls = []

        def fake_doctor(offline=False):
            doctor_calls.append(offline)
            return [
                CheckResult("Python sürümü", "ok", "Python 3.12"),
                CheckResult("rclone / NotebookLM", "warn", "rclone_remote boş"),
            ]

        wizard = sw.SetupWizard(
            ask=fail_ask,
            say=said.append,
            ask_secret=fail_secret,
            env_path=self.env,
            config_path=self.cfg,
            run=fail_run,
            find_agy=lambda: "C:/agy.exe",
            check_session=fail_run,
            run_doctor=fake_doctor,
            non_interactive=True,
        )
        code = wizard.run()
        self.assertEqual(code, 0)
        self.assertEqual(calls, {"ask": 0, "secret": 0, "run": 0})
        self.assertEqual(doctor_calls, [True])
        output = "\n".join(said)
        self.assertIn("durum raporu", output.lower())
        self.assertIn("✅ Python sürümü", output)
        self.assertIn("Özet:", output)

    def test_final_step_offers_dry_run_only_when_no_fail(self):
        said = []
        asked = ScriptedAsk(["e"])
        run_cmds = []

        def fake_run(cmd, **kwargs):
            class Proc:
                returncode = 0
                stdout = "dry-run tamam"
                stderr = ""

            run_cmds.append(cmd)
            return Proc()

        wizard = sw.SetupWizard(
            ask=asked,
            say=said.append,
            env_path=self.env,
            config_path=self.cfg,
            run=fake_run,
            run_doctor=lambda offline=False: [CheckResult("A", "ok", "iyi")],
        )
        wizard.step_final()
        self.assertEqual(len(run_cmds), 1)
        self.assertIn("--dry-run", run_cmds[0])
        self.assertTrue(any("Deneme çalıştırması" in p for p in asked.prompts))

        # fail varsa deneme çalıştırması sorulmamalı
        said2 = []
        asked2 = ScriptedAsk(["e"])
        run_cmds2 = []
        wizard2 = sw.SetupWizard(
            ask=asked2,
            say=said2.append,
            run=fake_run,
            run_doctor=lambda offline=False: [CheckResult("B", "fail", "bozuk", "düzelt")],
        )
        wizard2.step_final()
        self.assertEqual(run_cmds2, [])
        self.assertFalse(any("Deneme çalıştırması yapılsın" in p for p in asked2.prompts))

    def test_modules_step_enables_disables_and_uses_catalog(self):
        said = []
        asked = ScriptedAsk(["1, 3"])
        enabled_calls = []
        use_calls = []

        installed = [
            {"id": "m1", "name": "Modül Bir", "enabled": True, "synthesis_lens": "açıklama bir"},
            {"id": "m2", "name": "Modül İki", "enabled": True, "synthesis_lens": "açıklama iki"},
        ]
        catalog = [
            {"id": "m1", "name": "Modül Bir", "synthesis_lens": "x"},
            {"id": "m3", "name": "Katalog Üç", "description": "katalog açıklaması"},
        ]
        wizard = sw.SetupWizard(
            ask=asked,
            say=said.append,
            use_module=lambda mid: use_calls.append(mid) or 0,
            set_enabled=lambda mid, en: enabled_calls.append((mid, en)) or 0,
        )
        with unittest.mock.patch.object(sw, "load_all_modules", return_value=installed), unittest.mock.patch.object(
            sw, "load_community_modules", return_value=catalog
        ):
            wizard.step_modules()
        self.assertEqual(use_calls, ["m3"])
        self.assertEqual(enabled_calls, [("m2", False)])
        self.assertTrue(any("Katalog Üç" in line for line in said))
        self.assertTrue(any("katalog" in line for line in said))


if __name__ == "__main__":
    unittest.main()
