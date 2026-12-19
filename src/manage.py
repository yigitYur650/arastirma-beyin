"""Tek komutluk Modül ve Kaynak Yönetim CLI (`src/manage.py`).

Kullanım:
  python src/manage.py list
  python src/manage.py catalog
  python src/manage.py use <id>
  python src/manage.py sources
  python src/manage.py enable <id>
  python src/manage.py disable <id>
  python src/manage.py add "<Konu Adı>"
  python src/manage.py doctor [--offline]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

# Doğrudan `python src/manage.py` çağrılarını destekle
if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.agy_client import AgyExecutionError, AgyQuotaError, call_agy
from src.sources import list_registered_sources
from src.state_manager import load_module_last_runs
from src.utils import (
    COMMUNITY_MODULES_DIR,
    MODULES_DIR,
    ensure_dirs,
    ensure_module_brain_dirs,
    load_all_modules,
    load_community_modules,
    load_global_config,
    load_yaml,
    save_yaml,
    slugify,
)


def cmd_list() -> int:
    modules = load_all_modules(include_archived=True)
    last_runs = load_module_last_runs()
    if not modules:
        print("Henüz tanımlı modül yok.")
        return 0

    print(f"{'ID':<28} {'DURUM':<10} {'SIKLIK':<10} {'WEB':<5} {'SON ÇALIŞMA':<12} {'AD'}")
    print("-" * 96)
    for mod in modules:
        mod_id = mod["id"]
        if mod.get("_archived"):
            status = "ARŞİV"
        else:
            status = "AKTİF" if mod.get("enabled") else "PASİF"
        cadence = str(mod.get("cadence") or "weekly")
        web_q = str(mod.get("max_web_queries") or 0)
        last_run = last_runs.get(mod_id, "—")
        name = str(mod.get("name") or mod_id)
        print(f"{mod_id:<28} {status:<10} {cadence:<10} {web_q:<5} {last_run:<12} {name}")
    return 0


def cmd_catalog() -> int:
    catalog = load_community_modules()
    if not catalog:
        print("Topluluk kataloğunda modül bulunamadı (`modules/community/`).")
        return 0
    installed = {m["id"] for m in load_all_modules(include_archived=False)}
    print(f"{'ID':<28} {'KURULU':<8} {'SIKLIK':<10} {'WEB':<5} {'AD'}")
    print("-" * 92)
    for mod in catalog:
        mod_id = mod["id"]
        has_it = "Evet" if mod_id in installed else "Hayır"
        cadence = str(mod.get("cadence") or "weekly")
        web_q = str(mod.get("max_web_queries") or 0)
        name = str(mod.get("name") or mod_id)
        print(f"{mod_id:<28} {has_it:<8} {cadence:<10} {web_q:<5} {name}")
    return 0


def cmd_use(module_id: str) -> int:
    src_path = COMMUNITY_MODULES_DIR / f"{module_id}.yaml"
    if not src_path.exists():
        print(f"[HATA] Topluluk kataloğunda modül bulunamadı: {src_path}")
        return 1
    dest_path = MODULES_DIR / f"{module_id}.yaml"
    if dest_path.exists():
        print(f"[BİLGİ] `{module_id}` zaten kurulu ({dest_path}). Açmak için `enable {module_id}` kullanın.")
        return 1
    cfg = load_yaml(src_path)
    if not cfg:
        print(f"[HATA] Modül YAML'ı okunamadı: {src_path}")
        return 1
    cfg["id"] = module_id
    cfg["enabled"] = True
    save_yaml(dest_path, cfg)
    ensure_module_brain_dirs(module_id)
    print(f"[OK] `{module_id}` topluluk kataloğundan kuruldu ve aktif edildi: {dest_path}")
    return 0


def cmd_sources() -> int:
    sources = list_registered_sources()
    if not sources:
        print("Kayıtlı kaynak eklentisi bulunamadı (`src/sources/`).")
        return 0
    print(f"{'KAYNAK':<20} {'BYPASS':<8} {'AÇIKLAMA':<46} {'DOSYA'}")
    print("-" * 100)
    for src in sources:
        bypass = "Evet" if src.get("bypass_keyword_filter") else "Hayır"
        fname = Path(src.get("file", "")).name
        print(f"{src['name']:<20} {bypass:<8} {src.get('description', ''):<46} {fname}")
    return 0


def _set_module_enabled(module_id: str, enabled: bool) -> int:
    clean_id = module_id.removesuffix(".yaml")
    target_path = MODULES_DIR / f"{clean_id}.yaml"
    if not target_path.exists():
        print(f"[HATA] Modül bulunamadı: {target_path}")
        return 1
    modules = {m["id"]: m for m in load_all_modules(include_archived=False)}
    cfg = modules.get(clean_id)
    if not cfg:
        print(f"[HATA] Modül yüklenemedi: {clean_id}")
        return 1
    cfg.pop("_path", None)
    cfg.pop("_archived", None)
    cfg["enabled"] = enabled
    save_yaml(target_path, cfg)
    state_txt = "aktif edildi" if enabled else "pasif yapıldı"
    print(f"[OK] `{clean_id}` modülü {state_txt} ({target_path}).")
    return 0


def cmd_add(topic_name: str) -> int:
    global_cfg = load_global_config()
    slug = slugify(topic_name)
    out_path = MODULES_DIR / f"{slug}.yaml"
    if out_path.exists():
        print(f"[HATA] Bu ID ile zaten bir modül var: {out_path}")
        return 1

    registered = list_registered_sources()
    sources_list_txt = ", ".join(s["name"] for s in registered)

    prompt = (
        f"Kullanıcı 2. Beyin araştırma sistemine `{topic_name}` başlıklı yeni bir modül eklemek istiyor.\n"
        f"Sistemde şu anda kayıtlı modüler kaynak eklentileri: {sources_list_txt}.\n"
        "Bu konu için en uygun ArXiv kategorilerini, OpenAlex/Semantic Scholar sorgularını, Reddit subreddit'lerini, "
        "odak/hariç anahtar kelimelerini ve Türkçe sentez merceğini (synthesis_lens) öner.\n\n"
        "SADECE aşağıdaki JSON şemasında yanıt ver:\n"
        "{\n"
        f'  "id": "{slug}",\n'
        f'  "name": "{topic_name}",\n'
        '  "enabled": true,\n'
        '  "cadence": "weekly",\n'
        '  "max_web_queries": 3,\n'
        '  "focus_keywords": ["en az 8 İngilizce/Türkçe anahtar kelime"],\n'
        '  "exclude_keywords": ["crypto", "nft", "airdrop"],\n'
        '  "sources": {\n'
        '    "arxiv": {"enabled": true, "categories": ["cs.AI"], "query": "...", "days_back": 21},\n'
        '    "openalex": {"enabled": true, "queries": ["..."], "days_back": 60},\n'
        '    "semantic_scholar": {"enabled": true, "queries": ["..."], "days_back": 60},\n'
        '    "hn": {"enabled": true, "queries": ["..."], "min_points": 15, "days_back": 7},\n'
        '    "reddit_rss": {"enabled": true, "subreddits": ["..."]},\n'
        '    "github_trending": {"enabled": true, "languages": ["python", "typescript"]},\n'
        '    "yc_rfs": {"enabled": false},\n'
        '    "extra_rss": {"enabled": false, "urls": []}\n'
        '  },\n'
        '  "synthesis_lens": "Türkçe 3-4 cümlelik analiz talimatı"\n'
        "}"
    )

    print(f"[AGY] `{topic_name}` için modül şeması üretiliyor...")
    try:
        proposal: Any = call_agy(
            prompt=prompt,
            expect_json=True,
            enable_web_search=False,
            timeout=int(global_cfg.get("agy_timeout_seconds", 180)),
            model=str(global_cfg.get("agy_model", "")),
            effort=str(global_cfg.get("agy_effort", "medium")),
        )
    except (AgyQuotaError, AgyExecutionError) as exc:
        print(f"[HATA] `agy` çağrısı başarısız: {exc}")
        return 1

    if not isinstance(proposal, dict):
        print("[HATA] `agy` geçerli modül JSON'u döndürmedi.")
        return 1

    proposal["id"] = slug
    proposal["name"] = str(proposal.get("name") or topic_name)
    proposal["enabled"] = True if proposal.get("enabled") is None else bool(proposal["enabled"])
    if proposal.get("cadence") not in ("weekly", "biweekly"):
        proposal["cadence"] = "weekly"
    mwq = proposal.get("max_web_queries")
    if isinstance(mwq, bool) or not isinstance(mwq, int) or not (1 <= mwq <= 12):
        proposal["max_web_queries"] = 3
    if not isinstance(proposal.get("focus_keywords"), list) or not proposal.get("focus_keywords"):
        proposal["focus_keywords"] = [topic_name.lower()]
    if not isinstance(proposal.get("exclude_keywords"), list):
        proposal["exclude_keywords"] = ["crypto", "nft", "airdrop"]
    if not isinstance(proposal.get("sources"), dict) or not proposal.get("sources"):
        print("[HATA] Üretilen modülde `sources` sözlüğü eksik.")
        return 1
    if not isinstance(proposal.get("synthesis_lens"), str) or not proposal.get("synthesis_lens", "").strip():
        proposal["synthesis_lens"] = f"{topic_name} alanındaki yapısal kırılmaları ve ürün fırsatlarını analiz et."

    save_yaml(out_path, proposal)
    ensure_module_brain_dirs(slug)
    print(f"[OK] Yeni modül oluşturuldu: {out_path}")
    print(f"[OK] Kasa klasörü hazırlandı: brain/{slug}/")
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Modüler 2. Beyin Modül Yönetim Sihirbazı")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="Kurulu modülleri listeler")
    sub.add_parser("catalog", help="Topluluk kataloğundaki (`modules/community/`) modülleri listeler")
    sub.add_parser("sources", help="Otomatik keşfedilen kaynak eklentilerini listeler")

    p_use = sub.add_parser("use", help="Topluluk kataloğundan bir modülü `modules/` altına kurar")
    p_use.add_argument("module_id", help="Topluluk modülü ID (dosya adı)")

    p_en = sub.add_parser("enable", help="Modülü aktifleştirir")
    p_en.add_argument("module_id", help="Modül ID (dosya adı)")

    p_dis = sub.add_parser("disable", help="Modülü pasifleştirir")
    p_dis.add_argument("module_id", help="Modül ID (dosya adı)")

    p_add = sub.add_parser("add", help="Yeni konu modülünü `agy -p` yardımıyla oluşturur")
    p_add.add_argument("topic", help="Yeni modülün konu adı")

    p_doc = sub.add_parser("doctor", help="Kurulum ve sağlık kontrolü yapar")
    p_doc.add_argument("--offline", action="store_true", help="Ağ kontrollerini atlar")

    args = parser.parse_args()
    if args.command == "doctor":
        from src import doctor

        return doctor.main(["--offline"] if args.offline else [])
    ensure_dirs()
    if args.command == "list":
        return cmd_list()
    if args.command == "catalog":
        return cmd_catalog()
    if args.command == "use":
        return cmd_use(args.module_id)
    if args.command == "sources":
        return cmd_sources()
    if args.command == "enable":
        return _set_module_enabled(args.module_id, True)
    if args.command == "disable":
        return _set_module_enabled(args.module_id, False)
    if args.command == "add":
        return cmd_add(args.topic)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
