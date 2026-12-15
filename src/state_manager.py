"""Çalışma durumu, checkpoint (`state/run_YYYY-Www.json`) ve haftalık/biweekly kilit yönetimi."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from .utils import STATE_DIR, iso_week_diff, load_json, read_text, save_json, write_text

PIPELINE_STEPS = [
    "inbox",
    "fetch",
    "map",
    "web_search",
    "reduce",
    "cross_synthesis",
    "publish",
]


def is_week_locked(week: str) -> bool:
    """Bu hafta daha önce başarıyla tamamlandıysa True döndürür."""
    lock_file = STATE_DIR / "last_run_week.txt"
    if not lock_file.exists():
        return False
    return read_text(lock_file).strip() == week


def mark_week_completed(week: str) -> None:
    """Haftalık başarı kilidini yazar."""
    write_text(STATE_DIR / "last_run_week.txt", week + "\n")


def load_module_last_runs() -> dict[str, str]:
    """Modül bazlı son başarılı çalışma haftalarını döndürür."""
    data = load_json(STATE_DIR / "module_last_run.json", default={})
    return data if isinstance(data, dict) else {}


def save_module_last_run(module_id: str, week: str) -> None:
    data = load_module_last_runs()
    data[module_id] = week
    save_json(STATE_DIR / "module_last_run.json", data)


def should_run_module(module_cfg: dict[str, Any], week: str, last_runs: dict[str, str], force: bool = False) -> tuple[bool, str]:
    """Modülün `enabled` ve `cadence` (`weekly`/`biweekly`) kurallarına göre çalışıp çalışmayacağını belirler."""
    if not module_cfg.get("enabled", False):
        return False, "disabled"
    if force:
        return True, "forced"
    cadence = str(module_cfg.get("cadence") or "weekly").lower().strip()
    prev_week = last_runs.get(module_cfg["id"])
    if cadence == "biweekly" and prev_week:
        try:
            diff = iso_week_diff(week, prev_week)
            if diff < 2:
                return False, f"biweekly (son çalışma: {prev_week})"
        except ValueError:
            pass
    return True, "due"


class RunCheckpoint:
    """Kesinti veya kota hatasında kaldığı adımdan devam etmeyi sağlayan checkpoint yöneticisi."""

    def __init__(self, week: str, dry_run: bool = False, scope: str | None = None) -> None:
        self.week = week
        self.dry_run = dry_run
        parts: list[str] = []
        if scope:
            parts.append(scope)
        if dry_run:
            parts.append("dryrun")
        suffix = ("_" + "_".join(parts)) if parts else ""
        self.path: Path = STATE_DIR / f"run_{week}{suffix}.json"
        self.data: dict[str, Any] = self._load_or_init()

    def _load_or_init(self) -> dict[str, Any]:
        if self.path.exists():
            loaded = load_json(self.path)
            if isinstance(loaded, dict) and loaded.get("week") == self.week:
                return loaded
        return {
            "week": self.week,
            "dry_run": self.dry_run,
            "updated_at": dt.datetime.now().isoformat(timespec="seconds"),
            "steps_done": {step: False for step in PIPELINE_STEPS},
            "inbox_routed": {},
            "fetched_modules": {},
            "mapped_modules": {},
            "web_modules": {},
            "reduced_modules": {},
            "cross_synthesis": {},
            "last_error": "",
        }

    def save(self) -> None:
        self.data["updated_at"] = dt.datetime.now().isoformat(timespec="seconds")
        save_json(self.path, self.data)

    def reset(self) -> None:
        if self.path.exists():
            self.path.unlink()
        self.data = self._load_or_init()
        self.save()

    def is_step_done(self, step: str) -> bool:
        return bool(self.data.get("steps_done", {}).get(step, False))

    def mark_step_done(self, step: str, done: bool = True) -> None:
        self.data.setdefault("steps_done", {})[step] = done
        self.save()

    def record_error(self, msg: str) -> None:
        self.data["last_error"] = msg
        self.save()
