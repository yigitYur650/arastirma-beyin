"""Tak-çıkar kaynak eklenti keşif kayıt defteri (`src/sources/`).

`src/sources/*.py` altındaki (`base.py` ve `_` ile başlayanlar hariç) tüm
dosyaları otomatik keşfeder ve `SOURCE_NAME` anahtarıyla kaydeder.
Yeni bir kaynak eklemek için `src/sources/_template.py` şablonunu kopyalayıp
`fetch(source_cfg, ctx)` tanımlamanız yeterlidir; çekirdek kod değişmez.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any


def discover_sources() -> dict[str, dict[str, Any]]:
    """`src/sources/*.py` altındaki tüm geçerli kaynak eklentilerini dinamik olarak yükler."""
    sources_dir = Path(__file__).resolve().parent
    registry: dict[str, dict[str, Any]] = {}

    for path in sorted(sources_dir.glob("*.py")):
        if path.name == "base.py" or path.name.startswith("_"):
            continue
        mod_name = f"src.sources.{path.stem}"
        try:
            mod = importlib.import_module(mod_name)
        except Exception as exc:
            print(f"  [WARN] Kaynak eklentisi yüklenemedi ({path.name}): {exc}")
            continue

        fetch_fn = getattr(mod, "fetch", None)
        if not callable(fetch_fn):
            print(f"  [WARN] Kaynak eklentisinde `fetch(source_cfg, ctx)` eksik ({path.name}); atlandı.")
            continue

        source_name = str(getattr(mod, "SOURCE_NAME", path.stem) or path.stem).strip()
        description = str(getattr(mod, "DESCRIPTION", "") or (mod.__doc__ or "")).strip().splitlines()[0]
        bypass_filter = bool(getattr(mod, "BYPASS_KEYWORD_FILTER", False))

        registry[source_name] = {
            "name": source_name,
            "description": description,
            "bypass_keyword_filter": bypass_filter,
            "fetch": fetch_fn,
            "file": str(path),
        }

    return registry


def list_registered_sources() -> list[dict[str, Any]]:
    """Kayıtlı kaynak eklentilerini ada göre sıralı döndürür."""
    reg = discover_sources()
    return [reg[k] for k in sorted(reg.keys())]
