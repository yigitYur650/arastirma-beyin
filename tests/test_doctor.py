"""`src.doctor` birim testleri.

Gerçek ağ, `agy`, PowerShell görev kaydı veya süreç çağrısı YAPILMAZ; tüm
girdi/çıktılar mock'lanır. `python -m unittest discover -s tests` ile koşulur.
"""

from __future__ import annotations

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import doctor


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self.ok = 200 <= status_code < 400
        self._payload = payload if payload is not None else {}

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


class DoctorCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="doctor_test_"))

    def test_python_version_ok_and_fail(self):
        ok = doctor.check_python_version((3, 12, 0))
        self.assertEqual(ok.status, "ok")
        self.assertIn("3.12", ok.message)
        bad = doctor.check_python_version((3, 10, 9))
        self.assertEqual(bad.status, "fail")
        self.assertTrue(bad.hint)

    def test_venv_exists_and_missing(self):
        exe = _write(self.tmp / "venv" / "python.exe", "")
        self.assertEqual(doctor.check_venv(exe).status, "ok")
        missing = doctor.check_venv(self.tmp / "yok" / "python.exe")
        self.assertEqual(missing.status, "warn")
        self.assertIn("setup.ps1", missing.hint)

    def test_requirements_ok_missing_import_and_missing_file(self):
        req = _write(self.tmp / "requirements.txt", "requests>=2.31.0\npyyaml>=6.0\n# yorum\n")
        ok = doctor.check_requirements(req, import_module=lambda name: None)
        self.assertEqual(ok.status, "ok")
        self.assertIn("2 paket", ok.message)

        def fake_import(name):
            if name == "yaml":
                raise ImportError("yok")

        bad = doctor.check_requirements(req, import_module=fake_import)
        self.assertEqual(bad.status, "fail")
        self.assertIn("pyyaml", bad.message)
        self.assertIn("pip install", bad.hint)

        missing = doctor.check_requirements(self.tmp / "yok.txt", import_module=lambda n: None)
        self.assertEqual(missing.status, "warn")

    def test_agy_not_found_offline_no_session_and_ok(self):
        def no_agy():
            raise RuntimeError("yok")

        not_found = doctor.check_agy(find_agy=no_agy)
        self.assertEqual(not_found.status, "fail")
        self.assertIn("agy login", not_found.hint)

        found = doctor.check_agy(find_agy=lambda: "C:/agy.exe", check_session=lambda: (False, "login required"))
        self.assertEqual(found.status, "fail")
        self.assertEqual(found.hint, "agy login")

        ok = doctor.check_agy(find_agy=lambda: "C:/agy.exe", check_session=lambda: (True, ""))
        self.assertEqual(ok.status, "ok")

        session_called = []
        offline = doctor.check_agy(
            offline=True,
            find_agy=lambda: "C:/agy.exe",
            check_session=lambda: session_called.append(1) or (True, ""),
        )
        self.assertEqual(offline.status, "warn")
        self.assertIn("atlandı", offline.message.lower())
        self.assertEqual(session_called, [])

    def test_env_telegram_missing_partial_full(self):
        missing_file = doctor.check_env_telegram(self.tmp / "yok.env")
        self.assertEqual(missing_file.status, "warn")

        partial = _write(self.tmp / "partial.env", "# yorum\nTELEGRAM_BOT_TOKEN=abc\n")
        res = doctor.check_env_telegram(partial)
        self.assertEqual(res.status, "warn")
        self.assertIn("TELEGRAM_CHAT_ID", res.message)

        full = _write(self.tmp / "full.env", "TELEGRAM_BOT_TOKEN=abc\nTELEGRAM_CHAT_ID=123\n")
        res = doctor.check_env_telegram(full)
        self.assertEqual(res.status, "ok")

    def test_telegram_token_never_leaks_and_paths(self):
        secret = "123456:SECRET_TOKEN_VALUE"
        self.assertEqual(doctor.check_telegram_token(token="", http_get=lambda *a, **k: None).status, "warn")

        offline = doctor.check_telegram_token(token=secret, offline=True)
        self.assertEqual(offline.status, "warn")
        self.assertIn("atlandı", offline.message.lower())

        ok = doctor.check_telegram_token(
            token=secret,
            http_get=lambda url, timeout=10: FakeResponse(200, {"ok": True, "result": {"username": "ornek_bot"}}),
        )
        self.assertEqual(ok.status, "ok")
        self.assertIn("@ornek_bot", ok.message)
        self.assertNotIn(secret, ok.message)

        bad = doctor.check_telegram_token(
            token=secret,
            http_get=lambda url, timeout=10: FakeResponse(401, {"ok": False, "description": "Unauthorized"}),
        )
        self.assertEqual(bad.status, "fail")
        self.assertNotIn(secret, bad.message)
        self.assertNotIn("api.telegram.org", bad.message)

        def boom(url, timeout=10):
            raise RuntimeError(f"bağlantı hatası {url}")

        warn = doctor.check_telegram_token(token=secret, http_get=boom)
        self.assertEqual(warn.status, "warn")
        self.assertNotIn(secret, warn.message)
        self.assertNotIn("api.telegram.org", warn.message)

    def test_global_config_placeholder_filled_and_broken(self):
        placeholder = _write(
            self.tmp / "global.yaml",
            "# yorum\nlanguage: \"tr\"\nreader_profile: |\n  Okuyucu: <kendini 1-2 cümleyle tanıt>.\n",
        )
        res = doctor.check_global_config(placeholder)
        self.assertEqual(res.status, "warn")
        self.assertIn("yer tutucu", res.message)

        filled = _write(self.tmp / "filled.yaml", 'language: "tr"\nreader_profile: "Ayşe Demir, sistem analisti."\n')
        self.assertEqual(doctor.check_global_config(filled).status, "ok")

        broken = _write(self.tmp / "broken.yaml", "a: [1, 2\n")
        self.assertEqual(doctor.check_global_config(broken).status, "fail")
        self.assertEqual(doctor.check_global_config(self.tmp / "yok.yaml").status, "fail")

    def test_active_modules_and_sources(self):
        none = doctor.check_active_modules([])
        self.assertEqual(none.status, "fail")

        disabled = [{"id": "a", "enabled": False, "sources": {"x": {"enabled": True}}}]
        self.assertEqual(doctor.check_active_modules(disabled).status, "fail")
        self.assertEqual(doctor.check_module_sources(disabled).status, "warn")

        good = [{"id": "a", "enabled": True, "sources": {"x": {"enabled": True}}}]
        self.assertEqual(doctor.check_active_modules(good).status, "ok")
        self.assertEqual(doctor.check_module_sources(good).status, "ok")

        bad = [{"id": "b", "enabled": True, "sources": {"x": {"enabled": False}}}]
        res = doctor.check_module_sources(bad)
        self.assertEqual(res.status, "fail")
        self.assertIn("b", res.message)

    def test_source_reachability_offline_ok_and_warn(self):
        offline = doctor.check_source_reachability(http_get=lambda *a, **k: FakeResponse(200), offline=True)
        self.assertEqual(offline.status, "warn")
        self.assertIn("atlandı", offline.message.lower())

        calls = []

        def ok_get(url, timeout=10):
            calls.append(timeout)
            return FakeResponse(200)

        ok = doctor.check_source_reachability(http_get=ok_get, urls=["https://a.test", "https://b.test"])
        self.assertEqual(ok.status, "ok")
        self.assertEqual(calls, [10, 10])

        def bad_get(url, timeout=10):
            if "b.test" in url:
                raise OSError("ağ yok")
            return FakeResponse(503)

        warn = doctor.check_source_reachability(http_get=bad_get, urls=["https://a.test", "https://b.test"])
        self.assertEqual(warn.status, "warn")
        self.assertIn("a.test", warn.message)
        self.assertIn("b.test", warn.message)

    def test_brain_writable(self):
        ok = doctor.check_brain_writable(self.tmp, access=lambda p, m: True)
        self.assertEqual(ok.status, "ok")
        fail = doctor.check_brain_writable(self.tmp, access=lambda p, m: False)
        self.assertEqual(fail.status, "fail")
        missing = doctor.check_brain_writable(self.tmp / "yok", access=lambda p, m: True)
        self.assertEqual(missing.status, "warn")

    def test_scheduled_tasks_states(self):
        def all_ready(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 0, stdout="Ready\n", stderr="")

        ok = doctor.check_scheduled_tasks(run=all_ready)
        self.assertEqual(ok.status, "ok")
        self.assertIn("3 görev", ok.message)

        def one_missing(cmd, **kwargs):
            if "SecondBrainAuthorListener" in cmd[-1]:
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="bulunamadı")
            return subprocess.CompletedProcess(cmd, 0, stdout="Ready\n", stderr="")

        warn = doctor.check_scheduled_tasks(run=one_missing)
        self.assertEqual(warn.status, "warn")
        self.assertIn("SecondBrainAuthorListener", warn.message)
        self.assertIn("install_task_scheduler.ps1", warn.hint)

        def one_disabled(cmd, **kwargs):
            state = "Disabled\n" if "SecondBrainWeeklyMotor" in cmd[-1] else "Ready\n"
            return subprocess.CompletedProcess(cmd, 0, stdout=state, stderr="")

        disabled = doctor.check_scheduled_tasks(run=one_disabled)
        self.assertEqual(disabled.status, "warn")
        self.assertIn("Devre dışı", disabled.message)

    def test_listener_process(self):
        def task_ready(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 0, stdout="Ready\n", stderr="")

        def task_running(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 0, stdout="Running\n", stderr="")

        missing = doctor.check_listener_process(
            self.tmp / "listener.pid", is_alive=lambda pid: True, run=task_ready
        )
        self.assertEqual(missing.status, "warn")

        running = doctor.check_listener_process(
            self.tmp / "listener.pid", is_alive=lambda pid: True, run=task_running
        )
        self.assertEqual(running.status, "ok")
        self.assertIn("pid dosyası henüz yok", running.message)
        self.assertIn("çalışıyor", running.message)

        task_missing = doctor.check_listener_process(
            self.tmp / "listener.pid",
            is_alive=lambda pid: True,
            run=lambda cmd, **kwargs: subprocess.CompletedProcess(cmd, 1, stdout="", stderr="yok"),
        )
        self.assertEqual(task_missing.status, "warn")

        pid_file = _write(self.tmp / "listener.pid", "4321\n")
        alive = doctor.check_listener_process(pid_file, is_alive=lambda pid: pid == 4321)
        self.assertEqual(alive.status, "ok")
        self.assertIn("4321", alive.message)
        dead = doctor.check_listener_process(pid_file, is_alive=lambda pid: False)
        self.assertEqual(dead.status, "warn")

        bad = _write(self.tmp / "bad.pid", "abc\n")
        self.assertEqual(doctor.check_listener_process(bad, is_alive=lambda pid: True).status, "warn")

    def test_rclone_configurations(self):
        empty = doctor.check_rclone({"rclone_remote": ""}, which=lambda n: None)
        self.assertEqual(empty.status, "warn")
        self.assertIn("NotebookLM", empty.message)

        local_dir = self.tmp / "drive"
        local_dir.mkdir()
        ok = doctor.check_rclone({"rclone_remote": str(local_dir)}, access=lambda p, m: True)
        self.assertEqual(ok.status, "ok")
        missing = doctor.check_rclone({"rclone_remote": str(self.tmp / "yok_drive")})
        self.assertEqual(missing.status, "warn")
        no_write = doctor.check_rclone({"rclone_remote": str(local_dir)}, access=lambda p, m: False)
        self.assertEqual(no_write.status, "fail")

        remote_ok = doctor.check_rclone({"rclone_remote": "gdrive:NotebookLM/SecondBrain"}, which=lambda n: "C:/rclone.exe")
        self.assertEqual(remote_ok.status, "ok")
        remote_missing = doctor.check_rclone(
            {"rclone_remote": "gdrive:NotebookLM/SecondBrain"},
            which=lambda n: None,
            local_appdata=self.tmp,
        )
        self.assertEqual(remote_missing.status, "warn")
        self.assertIn("rclone.exe", remote_missing.message)


class DoctorRunAllTests(unittest.TestCase):
    def test_offline_skips_network_and_agy_session(self):
        tmp = Path(tempfile.mkdtemp(prefix="doctor_all_"))
        env_file = _write(tmp / ".env", "TELEGRAM_BOT_TOKEN=123:SECRET\nTELEGRAM_CHAT_ID=42\n")
        cfg = _write(tmp / "global.yaml", 'language: "tr"\nreader_profile: "Ayşe Demir, analist."\nrclone_remote: ""\n')
        req = _write(tmp / "requirements.txt", "requests>=2.31.0\n")
        venv_py = _write(tmp / "venv_python.exe", "")
        brain = tmp / "brain"
        brain.mkdir()
        pid = _write(tmp / "listener.pid", "999\n")

        def no_network(*args, **kwargs):
            raise AssertionError("offline modda ağ çağrısı yapılmamalı")

        def no_session():
            raise AssertionError("offline modda agy oturum kontrolü yapılmamalı")

        def fake_run(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 0, stdout="Ready\n", stderr="")

        modules = [{"id": "example", "enabled": True, "sources": {"arxiv": {"enabled": True}}}]
        results = doctor.run_all(
            offline=True,
            http_get=no_network,
            run=fake_run,
            find_agy=lambda: "C:/agy.exe",
            check_session=no_session,
            which=lambda name: None,
            modules=modules,
            env_path=env_file,
            config_path=cfg,
            brain_dir=brain,
            pid_path=pid,
            requirements_path=req,
            venv_python=venv_py,
            is_alive=lambda pid: True,
        )
        statuses = {r.name: r.status for r in results}
        self.assertEqual(statuses["Antigravity CLI"], "warn")
        self.assertEqual(statuses["Telegram token"], "warn")
        self.assertEqual(statuses["Veri kaynakları"], "warn")
        self.assertEqual(statuses["Aktif modüller"], "ok")
        self.assertEqual(statuses["Zamanlanmış görevler"], "ok")
        self.assertEqual(statuses["Telegram dinleyicisi"], "ok")
        self.assertTrue(all(r.status in ("ok", "warn", "fail") for r in results))

    def test_format_results_and_exit_codes(self):
        results = [
            doctor.CheckResult("A", "ok", "iyi"),
            doctor.CheckResult("B", "warn", "dikkat", "ipucu"),
            doctor.CheckResult("C", "fail", "bozuk", "düzelt"),
        ]
        text = doctor.format_results(results)
        self.assertIn("✅ A — iyi", text)
        self.assertIn("⚠️ B — dikkat\n   → ipucu", text)
        self.assertIn("❌ C — bozuk", text)
        self.assertIn("1 tamam, 1 uyarı, 1 hata", text)

        out = io.StringIO()
        with patch.object(doctor, "run_all", return_value=results), contextlib.redirect_stdout(out):
            code = doctor.main(["--offline"])
        self.assertEqual(code, 1)
        self.assertIn("❌ C — bozuk", out.getvalue())

        out2 = io.StringIO()
        only_ok = [doctor.CheckResult("A", "ok", "iyi")]
        with patch.object(doctor, "run_all", return_value=only_ok), contextlib.redirect_stdout(out2):
            code2 = doctor.main([])
        self.assertEqual(code2, 0)

    def test_manage_doctor_subcommand_dispatch(self):
        from src import manage

        captured = {}
        def fake_doctor_main(argv=None):
            captured["argv"] = argv
            return 0

        with patch("src.doctor.main", side_effect=fake_doctor_main):
            with patch.object(manage, "ensure_dirs", side_effect=AssertionError("doctor ensure_dirs çağırmamalı")):
                import sys

                old_argv = sys.argv
                sys.argv = ["manage.py", "doctor", "--offline"]
                try:
                    code = manage.main()
                finally:
                    sys.argv = old_argv
        self.assertEqual(code, 0)
        self.assertEqual(captured["argv"], ["--offline"])


if __name__ == "__main__":
    unittest.main()
