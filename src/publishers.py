"""Yayıncılar: `brain/DASHBOARD.md`, `rclone` Google Drive eşitleme ve Tek Yönlü Telegram Botu."""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

from .utils import (
    BRAIN_DIR,
    CONCEPTS_DIR,
    LOGS_DIR,
    ROOT_DIR,
    changelog_filename,
    cross_brief_filename,
    format_week_tr,
    living_knowledge_filename,
    weekly_report_filename,
    wikilink_stem,
    write_text,
)


def _esc_table_link(wikilink: str) -> str:
    """Markdown tablo hücrelerinde `|` ayracı satırı bölmesin diye wikilink içini kaçırır."""
    return wikilink.replace("|", "\\|")


def _resolve_module_weekly_link(mod: dict[str, Any], week: str, last_run: str) -> str:
    mod_id = mod["id"]
    for candidate_week in (week, last_run):
        if not candidate_week or candidate_week == "—":
            continue
        new_name = weekly_report_filename(mod, candidate_week)
        if (BRAIN_DIR / mod_id / "weekly" / new_name).exists():
            return _esc_table_link(
                f"[[{wikilink_stem(f'{mod_id}/weekly/{new_name}')}|{format_week_tr(candidate_week)} Raporu]]"
            )
        legacy_name = f"{candidate_week}.md"
        if (BRAIN_DIR / mod_id / "weekly" / legacy_name).exists():
            return _esc_table_link(f"[[{mod_id}/weekly/{candidate_week}|{format_week_tr(candidate_week)} Raporu]]")
    return "—"


def update_dashboard(
    all_modules: list[dict[str, Any]],
    module_last_run: dict[str, str],
    cross_result: dict[str, Any],
    week: str,
) -> Path:
    """Obsidian 2. Beyin ana kokpiti olan `brain/DASHBOARD.md` dosyasını günceller."""
    dashboard_path = BRAIN_DIR / "DASHBOARD.md"
    date_label = format_week_tr(week)
    cross_name = cross_brief_filename(week)
    if (BRAIN_DIR / "_cross_synthesis" / cross_name).exists():
        cross_stem = wikilink_stem(f"_cross_synthesis/{cross_name}")
    else:
        cross_stem = f"_cross_synthesis/{week}-cross-brief"

    lines: list[str] = [
        "---",
        f"updated_week: {week}",
        "type: dashboard",
        "tags: [second-brain, cockpit]",
        "---",
        "",
        "# 2. Beyin ve Sektör Kırılma Kokpiti",
        "",
        f"> **Son Güncelleme:** `{date_label}` (`{week}`) | **Haftalık Çapraz Sentez:** [[{cross_stem}|{date_label} - Haftalık Çapraz Fırsatlar]]",
        "",
        "## Modül Durum Tablosu",
        "",
        "| Modül | Durum | Sıklık | Son Çalışma | Ana Bilgi | Haftalık Rapor |",
        "| :--- | :---: | :---: | :---: | :--- | :--- |",
    ]

    for mod in all_modules:
        mod_id = mod["id"]
        mod_name = str(mod.get("name") or mod_id)
        status = "Aktif" if mod.get("enabled") else "Pasif"
        cadence = mod.get("cadence", "weekly")
        last_run = module_last_run.get(mod_id, "—")
        last_run_label = format_week_tr(last_run) if last_run != "—" else "—"

        new_living = living_knowledge_filename(mod)
        if (BRAIN_DIR / mod_id / new_living).exists() or not (BRAIN_DIR / mod_id / "living-knowledge.md").exists():
            living_link = _esc_table_link(f"[[{wikilink_stem(f'{mod_id}/{new_living}')}|{mod_name} - Ana Bilgi]]")
        else:
            living_link = _esc_table_link(f"[[{mod_id}/living-knowledge|{mod_name} - Ana Bilgi]]")

        weekly_link = _resolve_module_weekly_link(mod, week, last_run)
        lines.append(
            f"| {mod_name} (`{mod_id}`) | {status} | {cadence} | {last_run_label} | {living_link} | {weekly_link} |"
        )

    lines.extend(["", "## Haftanın En Güçlü 3 Çapraz Fırsatı", ""])
    top3 = cross_result.get("top_3_opportunities") or []
    if top3:
        for idx, opp in enumerate(top3[:3], start=1):
            title = opp.get("title", "Fırsat")
            bridges = ", ".join(f"`{b}`" for b in (opp.get("bridges") or []))
            summary = opp.get("summary", "")
            ev_url = opp.get("evidence_url", "")
            lines.append(f"### {idx}. {title}")
            if bridges:
                lines.append(f"- **Köprü Modüller:** {bridges}")
            if summary:
                lines.append(f"- **Analiz:** {summary}")
            if ev_url:
                lines.append(f"- **Kanıt:** {ev_url}")
            lines.append("")
    else:
        lines.append("- Bu çalıştırmada henüz çapraz fırsat üretilmedi.\n")

    lines.extend(
        [
            "## `.edu.tr` Kurumsal Erişim Okuma Listesi (İndirip `brain/inbox/` İçine At)",
            "",
        ]
    )
    reading_list = cross_result.get("institutional_reading_list") or []
    if reading_list:
        for item in reading_list:
            title = item.get("title", "Makale")
            doi_url = item.get("doi_url", "")
            mod_id = item.get("module_id", "")
            reason = item.get("reason", "")
            badge = "[Kurumsal Erişim / .edu.tr DOI]"
            lines.append(f"- [ ] {badge} **{title}** — {doi_url} (`{mod_id}`) — {reason}")
    else:
        lines.append("- [ ] Bu hafta kapalı erişimli `.edu.tr` DOI makalesi işaretlenmedi.")

    if CONCEPTS_DIR.exists():
        concept_files = sorted(CONCEPTS_DIR.glob("*.md"))
        if concept_files:
            lines.extend(["", "## Ortak Stratejik Kavramlar (Grafik Köprüleri)", ""])
            lines.append(" · ".join(f"[[_kavramlar/{p.stem}|{p.stem}]]" for p in concept_files))

    lines.extend(["", "## Hızlı Kasa Bağlantıları", ""])
    lines.append("- Gelen Kutusu (Not/PDF bırak): `brain/inbox/`")
    for mod in all_modules:
        mod_id = mod["id"]
        mod_name = str(mod.get("name") or mod_id)
        new_living = living_knowledge_filename(mod)
        new_log = changelog_filename(mod)
        living_stem = wikilink_stem(f"{mod_id}/{new_living}") if (BRAIN_DIR / mod_id / new_living).exists() else f"{mod_id}/living-knowledge"
        log_stem = wikilink_stem(f"{mod_id}/{new_log}") if (BRAIN_DIR / mod_id / new_log).exists() else f"{mod_id}/changelog"
        lines.append(f"- [[{living_stem}|{mod_name} — Ana Bilgi]] ([[{log_stem}|Arşiv Günlüğü]])")

    write_text(dashboard_path, "\n".join(lines).rstrip() + "\n")
    return dashboard_path


def sync_rclone(global_cfg: dict[str, Any], dry_run: bool = False) -> bool:
    """`rclone_remote` tanımlıysa yalnızca NotebookLM için seçili özet dosyalarını Google Drive'a eşitler."""
    remote = str(global_cfg.get("rclone_remote") or "").strip()
    if not remote:
        return False
    if dry_run:
        print(f"  [DRY-RUN] rclone senkronizasyonu atlandı (hedef: {remote}).")
        return False

    rclone_exe = shutil.which("rclone")
    if not rclone_exe:
        winget_rclone = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Links" / "rclone.exe"
        if winget_rclone.exists():
            rclone_exe = str(winget_rclone)
    if not rclone_exe:
        print("  [WARN] `rclone` sistem PATH'inde bulunamadı; Google Drive senkronizasyonu atlandı.")
        return False

    cmd = [
        rclone_exe,
        "copy",
        str(BRAIN_DIR),
        remote,
        "--include",
        "DASHBOARD.md",
        "--include",
        "*/*- Ana Bilgi.md",
        "--include",
        "*/living-knowledge.md",
        "--include",
        "_cross_synthesis/**",
        "--include",
        "_kavramlar/**",
        "--include",
        "yazarlar/**",
        # Google Drive masaüstü uygulamasının sanal diskine (ör. G:/) kopyalarken rclone'un
        # Windows'ta dosya için önceden yer ayırması, dosyaların sonuna sıfır bayt eklenmesine
        # ve "corrupted on transfer: sizes differ" hatasına yol açıyor; bu iki bayrak bunu önler.
        "--local-no-preallocate",
        "--local-no-sparse",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    except Exception as exc:
        print(f"  [WARN] rclone çalıştırılamadı veya zaman aşımına uğradı: {exc}")
        return False
    if proc.returncode != 0:
        err_text = (proc.stderr or proc.stdout or "").strip()
        tail = "\n".join(err_text.splitlines()[-15:])
        print(f"  [WARN] rclone hatası (son 15 satır):\n{tail}")
        return False
    print(f"  [RCLONE] Google Drive NotebookLM klasörüne eşitlendi: {remote}")
    return True


def _load_telegram_creds() -> tuple[str, str]:
    load_dotenv(ROOT_DIR / ".env", encoding="utf-8")
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    return token, chat_id


def split_for_telegram(text: str, limit: int = 3900) -> list[str]:
    """Bir metni Telegram'ın gönderebileceği parçalara böler.

    Önce satır sınırlarından bölmeyi dener; tek bir satır `limit`'ten uzunsa o
    satırı `limit` boyutunda sert parçalara ayırır. Boş metin için boş liste döner.
    """
    text = text or ""
    if not text:
        return []
    if len(text) <= limit:
        return [text]

    parts: list[str] = []
    current: list[str] = []
    current_len = 0
    for line in text.split("\n"):
        if len(line) > limit:
            if current:
                parts.append("\n".join(current))
                current = []
                current_len = 0
            parts.extend(line[i : i + limit] for i in range(0, len(line), limit))
            continue
        add = len(line) + (1 if current else 0)
        if current and current_len + add > limit:
            parts.append("\n".join(current))
            current = []
            current_len = 0
            add = len(line)
        current.append(line)
        current_len += add
    if current:
        parts.append("\n".join(current))
    return parts


def _send_message_with_html_fallback(
    token: str, chat_id: str, text: str, timeout: int = 25
) -> bool:
    """`parse_mode="HTML"` ile sendMessage gönderir; HTML çözümlenemezse etiketsiz tekrar dener."""
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        resp = requests.post(
            url,
            json={"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=timeout,
        )
    except Exception as exc:
        print(f"  [WARN] Telegram sendMessage hatası: {exc}")
        return False

    if resp.ok:
        return True

    if resp.status_code == 400 and "can't parse entities" in resp.text:
        plain = re.sub(r"<[^>]+>", "", text)
        try:
            resp = requests.post(
                url,
                json={"chat_id": chat_id, "text": plain, "disable_web_page_preview": True},
                timeout=timeout,
            )
        except Exception as exc:
            print(f"  [WARN] Telegram sendMessage (etiketsiz) hatası: {exc}")
            return False
        if not resp.ok:
            print(f"  [WARN] Telegram sendMessage hatası: {resp.status_code} {resp.text}")
            return False
        return True

    print(f"  [WARN] Telegram sendMessage hatası: {resp.status_code} {resp.text}")
    return False


def send_telegram_alert(message: str) -> bool:
    """Hata veya kota uyarısı için tek yönlü kısa Telegram mesajı yollar.

    `message` düz metindir; HTML olarak yorumlanmaması için göndermeden önce kaçırılır.
    """
    token, chat_id = _load_telegram_creds()
    if not token or not chat_id:
        return False
    safe_text = html.escape(str(message or ""))
    for part in split_for_telegram(safe_text):
        if not _send_message_with_html_fallback(token, chat_id, part, timeout=20):
            return False
    return True


def send_telegram_brief(
    card_text: str,
    cross_brief_path: Path | str,
    week: str,
    dry_run: bool = False,
) -> bool:
    """60 saniyelik kokpit kartını ve çapraz sentez `.md` belgesini Telegram'a gönderir."""
    preview_path = LOGS_DIR / f"dry_run_telegram_card_{week}.txt"
    if dry_run:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        write_text(preview_path, card_text + "\n")
        print(f"  [DRY-RUN] Telegram gönderimi kapalı. Kart önizlemesi yazıldı: {preview_path}")
        return False

    token, chat_id = _load_telegram_creds()
    if not token or not chat_id:
        print("  [INFO] `.env` içinde TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID tanımlı değil; Telegram atlandı.")
        return False

    # Kart metni HTML olarak gelir; sendMessage 4096 karakter sınırına takılmamak için bölünür.
    text_to_send = (card_text or "").strip() or f"🧭 2. Beyin Haftalık Raporu hazır ({week})."
    for part in split_for_telegram(text_to_send):
        if not _send_message_with_html_fallback(token, chat_id, part):
            return False

    brief_str = str(cross_brief_path or "").strip()
    if brief_str:
        brief_file = Path(brief_str)
        if brief_file.is_file():
            try:
                with brief_file.open("rb") as fh:
                    doc_resp = requests.post(
                        f"https://api.telegram.org/bot{token}/sendDocument",
                        data={"chat_id": chat_id, "caption": f"2. Beyin Haftalık Çapraz Sentez ({week})"},
                        files={"document": (brief_file.name, fh, "text/markdown")},
                        timeout=35,
                    )
            except Exception as exc:
                print(f"  [WARN] Telegram sendDocument hatası: {exc}")
                return False
            if not doc_resp.ok:
                print(f"  [WARN] Telegram sendDocument hatası: {doc_resp.status_code} {doc_resp.text}")

    print("  [TELEGRAM] Kokpit kartı ve çapraz sentez dosyası gönderildi.")
    return True


def test_telegram() -> int:
    """`--test-telegram` bayrağı için tek yönlü bağlantı testi yapar."""
    token, chat_id = _load_telegram_creds()
    if not token or not chat_id:
        print("[HATA] `.env` içinde TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID ayarlı olmalıdır.")
        return 1
    ok = send_telegram_alert("✅ 2. Beyin Otonom Motoru: Telegram tek yönlü bildirim testi başarılı.")
    if ok:
        print("[OK] Telegram test mesajı başarıyla gönderildi.")
        return 0
    print("[HATA] Telegram API isteği başarısız oldu. Token ve Chat ID'yi kontrol edin.")
    return 1
