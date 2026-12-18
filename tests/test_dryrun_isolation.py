"""`SECOND_BRAIN_DIR` kasa izolasyonu için birim testleri.

Gerçek `brain/` klasörüne yazılmaz, hiçbir ağ/`agy` çağrısı yapılmaz.
Her doğrulama taze bir Python alt sürecinde koşulur; böylece `src.utils`
import sırası — özellikle `BRAIN_DIR`'in import anında çözülmesi — testi etkilemez.
`python -m unittest discover -s tests -v` ile koşulur.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run(code: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """Kodu, `SECOND_BRAIN_DIR` temizlenmiş taze bir Python alt sürecinde çalıştırır."""
    env = os.environ.copy()
    env.pop("SECOND_BRAIN_DIR", None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(ROOT),
        env=env,
    )


def _assert_ok(proc: subprocess.CompletedProcess[str]) -> None:
    if proc.returncode != 0:
        raise AssertionError(
            f"Alt süreç başarısız (rc={proc.returncode}).\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )


class SecondBrainDirResolvedTests(unittest.TestCase):
    """`src.utils.BRAIN_DIR` ve ondan türeyen sabitlerin import anında doğru köke bağlandığını doğrular."""

    def test_env_var_redirects_all_modules(self):
        tmp = Path(tempfile.mkdtemp(prefix="dryrun_test_"))
        code = f"""
            import os
            import sys
            from pathlib import Path
            ROOT = Path({str(ROOT)!r})
            sys.path.insert(0, str(ROOT))

            import src.utils as utils
            import src.synthesize as synthesize
            import src.publishers as publishers

            expected = Path(os.environ["SECOND_BRAIN_DIR"])
            assert utils.BRAIN_DIR == expected, utils.BRAIN_DIR
            assert utils.INBOX_DIR == expected / "inbox"
            assert utils.INBOX_PROCESSED_DIR == expected / "inbox" / "_processed"
            assert utils.CROSS_SYNTHESIS_DIR == expected / "_cross_synthesis"
            assert utils.CONCEPTS_DIR == expected / "_kavramlar"

            assert synthesize.BRAIN_DIR == expected
            assert synthesize.CONCEPTS_DIR == expected / "_kavramlar"
            assert synthesize.CROSS_SYNTHESIS_DIR == expected / "_cross_synthesis"

            assert publishers.BRAIN_DIR == expected
            assert publishers.CONCEPTS_DIR == expected / "_kavramlar"
            print("OK")
        """
        _assert_ok(_run(code, {"SECOND_BRAIN_DIR": str(tmp)}))

    def test_no_env_falls_back_to_root_brain(self):
        code = f"""
            import sys
            from pathlib import Path
            ROOT = Path({str(ROOT)!r})
            sys.path.insert(0, str(ROOT))

            from src.utils import BRAIN_DIR, CONCEPTS_DIR, CROSS_SYNTHESIS_DIR

            assert BRAIN_DIR == ROOT / "brain", BRAIN_DIR
            assert CONCEPTS_DIR == ROOT / "brain" / "_kavramlar"
            assert CROSS_SYNTHESIS_DIR == ROOT / "brain" / "_cross_synthesis"
            print("OK")
        """
        _assert_ok(_run(code))


class PrepareEnvironmentTests(unittest.TestCase):
    """`src.run.prepare_environment`'ın dry-run ortam değişkenini import'tan önce kurduğunu doğrular."""

    def test_dry_run_sets_env_before_import(self):
        code = f"""
            import os
            import sys
            from pathlib import Path
            ROOT = Path({str(ROOT)!r})
            sys.path.insert(0, str(ROOT))

            from src.run import prepare_environment

            args = prepare_environment(["--dry-run"])
            assert args.dry_run is True
            assert os.environ["SECOND_BRAIN_DIR"] == str(ROOT / "logs" / "dryrun_brain"), os.environ.get("SECOND_BRAIN_DIR")

            # Bu noktadan sonra import edilen src.utils atanan env'i görmeli.
            from src.utils import BRAIN_DIR
            assert BRAIN_DIR == Path(os.environ["SECOND_BRAIN_DIR"]), BRAIN_DIR
            print("OK")
        """
        _assert_ok(_run(code))

    def test_no_dry_run_does_not_set_env(self):
        code = f"""
            import os
            import sys
            from pathlib import Path
            ROOT = Path({str(ROOT)!r})
            sys.path.insert(0, str(ROOT))

            from src.run import prepare_environment

            args = prepare_environment([])
            assert args.dry_run is False
            assert "SECOND_BRAIN_DIR" not in os.environ
            print("OK")
        """
        _assert_ok(_run(code))

    def test_existing_env_is_preserved(self):
        code = f"""
            import os
            import sys
            from pathlib import Path
            ROOT = Path({str(ROOT)!r})
            sys.path.insert(0, str(ROOT))

            os.environ["SECOND_BRAIN_DIR"] = "C:/custom/vault"
            from src.run import prepare_environment

            args = prepare_environment(["--dry-run"])
            assert args.dry_run is True
            assert os.environ["SECOND_BRAIN_DIR"] == "C:/custom/vault"
            print("OK")
        """
        _assert_ok(_run(code))


def _make_fake_root() -> Path:
    """Geçici bir proje kökü: `brain/` (gerçek kasa taklidi), `logs/`, `other/`."""
    root = Path(tempfile.mkdtemp(prefix="dryrun_root_"))
    brain = root / "brain"
    (brain / "inbox" / "_processed").mkdir(parents=True)
    (brain / ".obsidian").mkdir(parents=True)
    (brain / "inbox" / "not.md").write_text("not", encoding="utf-8")
    (brain / "inbox" / "_processed" / "old.md").write_text("eski", encoding="utf-8")
    (brain / "inbox" / "_processed_marker.txt").write_text("x", encoding="utf-8")
    (brain / "theses.json").write_text("{}", encoding="utf-8")
    (root / "logs").mkdir()
    (root / "other").mkdir()
    return root


def _patch_root_run(root: Path, env_dir: str, body: str) -> subprocess.CompletedProcess[str]:
    code = f"""
import os
import sys
from pathlib import Path
ROOT = Path({str(ROOT)!r})
sys.path.insert(0, str(ROOT))

import src.run as run_mod
run_mod.ROOT_DIR = Path({str(root)!r})
prepare_dryrun_brain = run_mod.prepare_dryrun_brain
{textwrap.dedent(body).strip()}
print("OK")
"""
    return _run(code, {"SECOND_BRAIN_DIR": env_dir})


class PrepareDryrunBrainTests(unittest.TestCase):
    """`src.run.prepare_dryrun_brain`'ın gerçek kasayı değiştirmeden geçici kasaya kopyaladığını doğrular."""

    def test_copies_brain_excluding_obsidian_and_processed(self):
        root = _make_fake_root()
        dry = root / "logs" / "dryrun_brain"
        code = f"""
            import os
            import sys
            from pathlib import Path
            ROOT = Path({str(ROOT)!r})
            sys.path.insert(0, str(ROOT))

            import src.run as run_mod
            run_mod.ROOT_DIR = Path({str(root)!r})

            dry = run_mod.prepare_dryrun_brain()
            assert dry == Path(os.environ["SECOND_BRAIN_DIR"]).resolve(), dry
            assert (dry / "inbox").is_dir()
            assert (dry / "theses.json").is_file()
            assert not (dry / ".obsidian").exists()
            assert not (dry / "inbox" / "_processed").exists()
            assert (dry / "inbox" / "_processed_marker.txt").is_file()
            print("OK")
        """
        _assert_ok(_run(code, {"SECOND_BRAIN_DIR": str(dry)}))
        # Kopya ana kasaya değil logs altına yazıldı; gerçek kasa bozulmadı.
        self.assertTrue((dry / "inbox").is_dir())
        self.assertFalse((dry / ".obsidian").exists())
        self.assertFalse((dry / "inbox" / "_processed").exists())
        self.assertTrue((root / "brain" / "inbox" / "_processed" / "old.md").is_file())
        self.assertTrue((root / "brain" / ".obsidian").is_dir())

    def test_real_brain_path_raises_and_deletes_nothing(self):
        root = _make_fake_root()
        real = root / "brain"
        sentinel = real / "inbox" / "not.md"
        proc = _patch_root_run(
            root,
            str(real),
            """
            try:
                prepare_dryrun_brain()
                raise AssertionError("RuntimeError bekleniyordu")
            except RuntimeError as exc:
                assert "logs/ altında olmalı" in str(exc), str(exc)
            """,
        )
        _assert_ok(proc)
        self.assertTrue(sentinel.is_file())
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "not")
        self.assertTrue((real / "theses.json").is_file())
        self.assertTrue((real / "inbox" / "_processed" / "old.md").is_file())

    def test_outside_logs_temp_dir_raises_and_deletes_nothing(self):
        root = _make_fake_root()
        outside = root / "other"
        sentinel = outside / "onemli.txt"
        sentinel.write_text("silinmemeli", encoding="utf-8")
        proc = _patch_root_run(
            root,
            str(outside),
            """
            try:
                prepare_dryrun_brain()
                raise AssertionError("RuntimeError bekleniyordu")
            except RuntimeError as exc:
                assert "logs/ altında olmalı" in str(exc), str(exc)
            """,
        )
        _assert_ok(proc)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "silinmemeli")
        self.assertFalse((outside / "theses.json").exists())
        self.assertFalse((outside / "inbox").exists())

    def test_logs_dir_itself_raises_and_deletes_nothing(self):
        root = _make_fake_root()
        logs = root / "logs"
        sentinel = logs / "keep.log"
        sentinel.write_text("log", encoding="utf-8")
        proc = _patch_root_run(
            root,
            str(logs),
            """
            try:
                prepare_dryrun_brain()
                raise AssertionError("RuntimeError bekleniyordu")
            except RuntimeError as exc:
                assert "logs/ altında olmalı" in str(exc), str(exc)
            """,
        )
        _assert_ok(proc)
        self.assertTrue(logs.is_dir())
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "log")
        self.assertFalse((logs / "theses.json").exists())

    def test_main_returns_2_on_invalid_dry_brain_path(self):
        root = _make_fake_root()
        outside = root / "other"
        sentinel = outside / "onemli.txt"
        sentinel.write_text("silinmemeli", encoding="utf-8")
        code = f"""
            import sys
            from pathlib import Path
            ROOT = Path({str(ROOT)!r})
            sys.path.insert(0, str(ROOT))

            import src.run as run_mod
            run_mod.ROOT_DIR = Path({str(root)!r})
            sys.argv = ["run.py", "--dry-run"]
            rc = run_mod.main()
            assert rc == 2, rc
            print("OK")
        """
        _assert_ok(_run(code, {"SECOND_BRAIN_DIR": str(outside)}))
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "silinmemeli")
        self.assertTrue((root / "brain" / "inbox" / "not.md").is_file())


if __name__ == "__main__":
    unittest.main()
