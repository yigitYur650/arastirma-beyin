"""Modüler 2. Beyin Ana Çalıştırma Motoru (`src/run.py`).

CLI bayrakları:
  --dry-run        İlk 2 aktif modül, kaynak başına max 3 öğe, max 2 web sorgusu; push/rclone/Telegram/state kapalı
  --module <id>    Yalnızca belirtilen modülü çalıştırır (genel inbox/cross_synthesis/DASHBOARD üzerine yazmaz)
  --force          Haftalık kilidi, biweekly aralığını ve checkpoint'i sıfırlayıp zorla çalıştırır
  --skip-fetch     İnternetten yeni veri çekmeden mevcut `data/raw/` verisini kullanır
  --test-telegram  `.env` Telegram kimlik bilgilerini tek yönlü test eder
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent

# Doğrudan `python src/run.py` çağrılarını destekle
if __package__ is None or __package__ == "":
    sys.path.insert(0, str(ROOT_DIR))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Modüler 2. Beyin ve Otonom Sektör Kırılma Motoru")
    parser.add_argument("--dry-run", action="store_true", help="İlk 2 modül, kaynak başı 3 öğe, max 2 web sorgusu; push/rclone/Telegram/state kapalı")
    parser.add_argument("--module", type=str, default=None, help="Sadece belirtilen modül ID'sini çalıştır")
    parser.add_argument("--force", action="store_true", help="Haftalık kilidi ve checkpoint'i yoksayıp zorla çalıştır")
    parser.add_argument("--skip-fetch", action="store_true", help="Yeni veri çekmeden mevcut data/raw/ dosyalarını kullan")
    parser.add_argument("--test-telegram", action="store_true", help=".env Telegram bağlantısını test et")
    return parser


def prepare_environment(argv: list[str] | None = None) -> argparse.Namespace:
    """CLI argümanlarını ayrıştırır; `--dry-run` için kasa kökünü import'tan ÖNCE ayarlar.

    `SECOND_BRAIN_DIR` zaten tanımlıysa ona dokunulmaz; tanımlı değilse dry-run
    yazımlarını `logs/dryrun_brain/` altına yönlendirmek için ortam değişkeni atanır.
    Bu noktada henüz hiçbir `src.*` modülü import edilmediği için `src.utils.BRAIN_DIR`
    (import anında çözülür) atanan değeri görür.
    """
    args = _build_parser().parse_args(argv)
    if args.dry_run and not os.environ.get("SECOND_BRAIN_DIR"):
        os.environ["SECOND_BRAIN_DIR"] = str(ROOT_DIR / "logs" / "dryrun_brain")
    return args


def _ignore_for_dryrun(dir_path: str, names: list[str]) -> set[str]:
    """`shutil.copytree` için: `.obsidian` ile `inbox/_processed` içeriğini kopyaya taşımaz."""
    ignored: set[str] = set()
    parent = Path(dir_path)
    for name in names:
        if name == ".obsidian":
            ignored.add(name)
        elif name == "_processed" and parent.name == "inbox":
            ignored.add(name)
    return ignored


def prepare_dryrun_brain() -> Path:
    """Dry-run kasa kökünü (`SECOND_BRAIN_DIR`) temizleyip gerçek `brain/` içeriğiyle doldurur.

    Gerçek kasa ASLA değiştirilmez; yalnızca okunur ve `logs/dryrun_brain/` altına
    kopyalanır. Böylece reduce mevcut Ana Bilgi ve theses.json dosyalarını görür;
    inbox ise gerçek inbox'taki üst düzey dosyaların kopyasından okunur ve taşınmaz
    (`process_inbox` dry-run'da `shutil.move` yapmaz).
    """
    real_brain = (ROOT_DIR / "brain").resolve()
    logs_dir = (ROOT_DIR / "logs").resolve()
    dry_brain = Path(os.environ["SECOND_BRAIN_DIR"]).resolve()
    # Güvenlik: silme/kopyalama yalnızca ROOT_DIR/logs'un ALTINDA bir yolda yapılır
    # (logs'un kendisi ve gerçek kasa dahil). Aksi halde kullanıcı verisi silinebilir.
    if dry_brain == logs_dir or not dry_brain.is_relative_to(logs_dir) or dry_brain == real_brain:
        raise RuntimeError(f"Dry-run kasa yolu logs/ altında olmalı: {dry_brain}")
    if dry_brain.exists():
        shutil.rmtree(dry_brain)
    if real_brain.exists():
        shutil.copytree(real_brain, dry_brain, ignore=_ignore_for_dryrun)
    else:
        dry_brain.mkdir(parents=True, exist_ok=True)
    return dry_brain


def _select_target_modules(
    all_modules: list[dict[str, Any]],
    last_runs: dict[str, str],
    week: str,
    only_module: str | None,
    force: bool,
    dry_run: bool,
) -> list[dict[str, Any]]:
    # Modül düzeyindeki yardımcı fonksiyonlar `run_pipeline`'dan önce çalışır;
    # `src.*` import'ları bilinçli olarak burada yapılır (üstte yapılırsa
    # `src.utils` dry-run kasa kökünü import anında yanlış çözer).
    from src.state_manager import should_run_module

    selected: list[dict[str, Any]] = []
    for mod in all_modules:
        if only_module and mod["id"] != only_module:
            continue
        due, reason = should_run_module(mod, week, last_runs, force=force or bool(only_module))
        if due:
            selected.append(mod)
        else:
            print(f"  [ATLA] `{mod['id']}` çalıştırılmıyor ({reason}).")
    if dry_run and len(selected) > 2:
        print(f"  [DRY-RUN] Modül sayısı 2 ile sınırlandı: {[m['id'] for m in selected[:2]]}")
        selected = selected[:2]
    return selected


def run_pipeline(args: argparse.Namespace) -> int:
    # `src.*` import'ları bilinçli olarak burada yapılır: `main()` önce argümanları
    # ayrıştırıp dry-run için `SECOND_BRAIN_DIR`'i ayarlar, sonra burayı çağırır.
    # Böylece `src.utils` sabitleri (BRAIN_DIR vb.) doğru kasa köküyle oluşur.
    from src.agy_client import AgyExecutionError, AgyQuotaError, check_agy_session
    from src.db import SeenDatabase
    from src.fetchers import fetch_module_sources
    from src.inbox_processor import process_inbox
    from src.publishers import send_telegram_alert, send_telegram_brief, sync_rclone, test_telegram, update_dashboard
    from src.state_manager import (
        RunCheckpoint,
        is_week_locked,
        load_module_last_runs,
        mark_week_completed,
        save_module_last_run,
        should_run_module,
    )
    from src.synthesize import map_module_signals, reduce_module, run_cross_synthesis, run_module_web_search
    from src.utils import (
        DATA_RAW_DIR,
        STATE_DIR,
        ensure_dirs,
        get_iso_week,
        load_all_modules,
        load_global_config,
        load_json,
        load_watchlist,
    )

    ensure_dirs()
    if args.test_telegram:
        return test_telegram()

    week = get_iso_week()
    global_cfg = load_global_config()
    watchlist = load_watchlist()
    all_modules = load_all_modules(include_archived=False)
    last_runs = load_module_last_runs()

    if args.module:
        known_ids = {m["id"] for m in all_modules}
        if args.module not in known_ids:
            print(f"[HATA] Bilinmeyen modül ID: '{args.module}'. Mevcut modüller: {sorted(known_ids)}")
            return 1

    if not args.dry_run and not args.force and not args.module and is_week_locked(week):
        print(f"[LOCK] {week} haftası zaten başarıyla tamamlandı (`state/last_run_week.txt`). Çıkılıyor.")
        return 0

    agy_ok, agy_info = check_agy_session()
    if not agy_ok:
        msg = f"Antigravity CLI (`agy`) oturum doğrulaması başarısız: {agy_info}"
        print(f"[HATA] {msg}")
        if not args.dry_run:
            send_telegram_alert(f"⚠️ 2. Beyin Durdu ({week}): {msg}")
        return 3

    target_modules = _select_target_modules(
        all_modules=all_modules,
        last_runs=last_runs,
        week=week,
        only_module=args.module,
        force=args.force,
        dry_run=args.dry_run,
    )
    if not target_modules:
        print("[BİLGİ] Bu çalıştırmada işlenecek aktif modül yok.")
        return 0

    print(f"=== 2. Beyin Motoru Başladı | Hafta: {week} | Dry-Run: {args.dry_run} ===")
    print(f"Hedef Modüller: {[m['id'] for m in target_modules]}")

    checkpoint = RunCheckpoint(week=week, dry_run=args.dry_run, scope=args.module)
    if args.force:
        checkpoint.reset()

    db_path = (STATE_DIR / "seen_dryrun.db") if args.dry_run else (STATE_DIR / "seen.db")
    db = SeenDatabase(db_path=db_path)

    try:
        # 1. INBOX (--module tekil modülde genel inbox boşaltılmaz)
        if args.module:
            routed_inbox: dict[str, list[dict[str, Any]]] = {m["id"]: [] for m in target_modules}
            checkpoint.mark_step_done("inbox", True)
            print("\n[1/7] --module modu aktif; genel brain/inbox/ korundu.")
        elif not checkpoint.is_step_done("inbox"):
            print("\n[1/7] brain/inbox/ taranıyor...")
            existing_routed = checkpoint.data.get("inbox_routed") or {m["id"]: [] for m in target_modules}
            seen_inbox_files = set(checkpoint.data.get("inbox_processed_files") or [])

            def _on_inbox_item(fname: str, tgt_id: str, item: dict[str, Any]) -> None:
                existing_routed.setdefault(tgt_id, []).append(item)
                seen_inbox_files.add(fname)
                checkpoint.data["inbox_routed"] = existing_routed
                checkpoint.data["inbox_processed_files"] = sorted(seen_inbox_files)
                checkpoint.save()

            process_inbox(
                target_modules,
                week=week,
                agy_cfg=global_cfg,
                dry_run=args.dry_run,
                processed_files=seen_inbox_files,
                on_file_processed=_on_inbox_item,
            )
            routed_inbox = existing_routed
            checkpoint.mark_step_done("inbox", True)
        else:
            print("\n[1/7] inbox adımı checkpoint'ten yüklendi.")
            routed_inbox = checkpoint.data.get("inbox_routed", {})

        # 2. FETCH
        if not checkpoint.is_step_done("fetch"):
            print("\n[2/7] Kaynaklardan veri toplanıyor...")
            fetched_map: dict[str, Any] = checkpoint.data.get("fetched_modules", {})
            raw_suffix = "_dryrun" if args.dry_run else ""
            for mod in target_modules:
                mod_id = mod["id"]
                if mod_id in fetched_map and not args.force:
                    continue
                raw_file = DATA_RAW_DIR / f"{week}_{mod_id}{raw_suffix}.json"
                if not raw_file.exists() and args.dry_run:
                    raw_file = DATA_RAW_DIR / f"{week}_{mod_id}.json"
                if args.skip_fetch and raw_file.exists():
                    print(f"  [SKIP-FETCH] Mevcut ham veri yüklendi: {raw_file.name}")
                    fetched_map[mod_id] = load_json(raw_file)
                else:
                    print(f"  [FETCH] `{mod_id}` kaynakları çekiliyor...")
                    payload = fetch_module_sources(
                        module_cfg=mod,
                        global_cfg=global_cfg,
                        db=db,
                        week=week,
                        dry_run=args.dry_run,
                        force=args.force,
                    )
                    stats = payload.get("stats", {})
                    print(
                        f"    -> ham={stats.get('fetched_total', 0)}, "
                        f"filtre={stats.get('after_keyword_filter', 0)}, "
                        f"tekil={stats.get('kept_unique', 0)}, "
                        f"çoklu_kaynak={stats.get('multi_source_boosted', 0)}"
                    )
                    fetched_map[mod_id] = payload
                checkpoint.data["fetched_modules"] = fetched_map
                checkpoint.save()
            checkpoint.mark_step_done("fetch", True)
        else:
            print("\n[2/7] fetch adımı checkpoint'ten yüklendi.")
            fetched_map = checkpoint.data.get("fetched_modules", {})

        # 3. MAP
        if not checkpoint.is_step_done("map"):
            print("\n[3/7] Modül sinyalleri haritalanıyor (Map / agy -p)...")
            mapped_map: dict[str, Any] = checkpoint.data.get("mapped_modules", {})
            for mod in target_modules:
                mod_id = mod["id"]
                if mod_id in mapped_map:
                    continue
                print(f"  [MAP] `{mod_id}`...")
                raw_items = (fetched_map.get(mod_id) or {}).get("items", [])
                inbox_items = routed_inbox.get(mod_id, [])
                mapped_map[mod_id] = map_module_signals(mod, raw_items, inbox_items, global_cfg)
                checkpoint.data["mapped_modules"] = mapped_map
                checkpoint.save()
            checkpoint.mark_step_done("map", True)
        else:
            print("\n[3/7] map adımı checkpoint'ten yüklendi.")
            mapped_map = checkpoint.data.get("mapped_modules", {})

        # 4. WEB SEARCH
        if not checkpoint.is_step_done("web_search"):
            print("\n[4/7] Canlı web doğrulaması yapılıyor (agy -p --mode auto)...")
            web_map: dict[str, Any] = checkpoint.data.get("web_modules", {})
            total_budget = 2 if args.dry_run else int(global_cfg.get("max_weekly_web_queries", 12))
            remaining_budget = total_budget

            for mod in target_modules:
                mod_id = mod["id"]
                mod_cap = 1 if args.dry_run else int(mod.get("max_web_queries", 3))
                budget = min(mod_cap, remaining_budget)
                if mod_id in web_map:
                    remaining_budget = max(0, remaining_budget - budget)
                    continue
                print(f"  [WEB] `{mod_id}` (bütçe: {budget} sorgu)...")
                web_res = run_module_web_search(mod, mapped_map.get(mod_id, {}), watchlist, budget, global_cfg)
                web_map[mod_id] = web_res
                remaining_budget = max(0, remaining_budget - budget)
                checkpoint.data["web_modules"] = web_map
                checkpoint.save()
            checkpoint.mark_step_done("web_search", True)
        else:
            print("\n[4/7] web_search adımı checkpoint'ten yüklendi.")
            web_map = checkpoint.data.get("web_modules", {})

        # 5. REDUCE & LAYERED MEMORY
        if not checkpoint.is_step_done("reduce"):
            print("\n[5/7] Katmanlı hafıza ve raporlar yazılıyor (Reduce / agy -p)...")
            reduced_map: dict[str, Any] = checkpoint.data.get("reduced_modules", {})
            for mod in target_modules:
                mod_id = mod["id"]
                if mod_id in reduced_map:
                    continue
                print(f"  [REDUCE] `{mod_id}` -> haftalık rapor, Ana Bilgi, Arşiv Günlüğü, kavramlar, theses.json...")
                reduced_res = reduce_module(
                    module_cfg=mod,
                    map_result=mapped_map.get(mod_id, {}),
                    web_result=web_map.get(mod_id, {}),
                    inbox_items=routed_inbox.get(mod_id, []),
                    week=week,
                    global_cfg=global_cfg,
                )
                reduced_map[mod_id] = reduced_res
                if not args.dry_run:
                    save_module_last_run(mod_id, week)
                checkpoint.data["reduced_modules"] = reduced_map
                checkpoint.save()
            checkpoint.mark_step_done("reduce", True)
        else:
            print("\n[5/7] reduce adımı checkpoint'ten yüklendi.")
            reduced_map = checkpoint.data.get("reduced_modules", {})

        # 6. CROSS SYNTHESIS (--module tekil modülde genel çapraz sentez/DASHBOARD ezilmez)
        if args.module:
            print("\n[6/7] --module modu aktif; genel çapraz sentez ve DASHBOARD korundu.")
            checkpoint.mark_step_done("cross_synthesis", True)
            checkpoint.mark_step_done("publish", True)
            print(f"\n[TAMAM] `{args.module}` tek modül çalıştırması tamamlandı.")
            return 0

        if not checkpoint.is_step_done("cross_synthesis"):
            print("\n[6/7] Modüller arası çapraz sentez üretiliyor (agy -p)...")
            module_outputs = [reduced_map[m["id"]] for m in target_modules if m["id"] in reduced_map]
            cross_res = run_cross_synthesis(module_outputs, week=week, global_cfg=global_cfg)
            checkpoint.data["cross_synthesis"] = cross_res
            checkpoint.mark_step_done("cross_synthesis", True)
        else:
            print("\n[6/7] cross_synthesis adımı checkpoint'ten yüklendi.")
            cross_res = checkpoint.data.get("cross_synthesis", {})

        # 7. PUBLISH
        print("\n[7/7] Kokpit ve yayıncılar güncelleniyor...")
        updated_last_runs = load_module_last_runs()
        dash_path = update_dashboard(all_modules, updated_last_runs, cross_res, week=week)
        print(f"  [DASHBOARD] Güncellendi: {dash_path}")

        sync_rclone(global_cfg, dry_run=args.dry_run)
        send_telegram_brief(
            card_text=cross_res.get("telegram_card", ""),
            cross_brief_path=cross_res.get("cross_brief_path", ""),
            week=week,
            dry_run=args.dry_run,
        )
        checkpoint.mark_step_done("publish", True)

        if not args.dry_run:
            mark_week_completed(week)
            print(f"\n[TAMAM] {week} haftalık kilidi işaretlendi.")
        else:
            print(f"\n[TAMAM] Çalıştırma bitti (dry_run={args.dry_run}).")
        return 0

    except AgyQuotaError as exc:
        err_msg = f"Kota/hız sınırı nedeniyle duruldu; checkpoint korundu ({week}): {exc}"
        print(f"\n[KOTA DURUMU] {err_msg}")
        checkpoint.record_error(err_msg)
        if not args.dry_run:
            send_telegram_alert(f"⚠️ 2. Beyin Kota Uyarısı ({week}): Kaldığı adımdan devam etmek üzere durdu.\n{str(exc)[:300]}")
        return 3
    except (AgyExecutionError, Exception) as exc:
        err_msg = f"Çalışma hatası ({week}): {exc}"
        print(f"\n[HATA] {err_msg}")
        checkpoint.record_error(err_msg)
        if not args.dry_run:
            send_telegram_alert(f"❌ 2. Beyin Hatası ({week}): {str(exc)[:350]}")
        return 1


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = prepare_environment()
    try:
        dry_brain = prepare_dryrun_brain() if args.dry_run else None
    except RuntimeError as exc:
        print(f"[HATA] {exc}")
        return 2
    code = run_pipeline(args)
    if dry_brain is not None:
        try:
            rel: Path | str = dry_brain.relative_to(ROOT_DIR)
        except ValueError:
            rel = dry_brain
        print(f"\nKasa yazımları: {rel}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
