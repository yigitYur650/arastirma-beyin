"""Yeni Kaynak Eklentisi Şablonu (`src/sources/_template.py`).

Bu dosya `_` ile başladığı için otomatik keşif tarafından YÜKLENMEZ; yalnızca şablondur.
Yeni bir kaynak eklentisi oluşturmak için:
  1) Bu dosyayı `src/sources/<kaynak_adi>.py` olarak kopyalayın.
  2) `SOURCE_NAME`, `DESCRIPTION`, `BYPASS_KEYWORD_FILTER` ve `fetch(source_cfg, ctx)` alanlarını doldurun.
  3) Modül YAML dosyalarınızda `sources:` altında `<SOURCE_NAME>:` bloğu açın.
  4) `python src/manage.py sources` ile yeni kaynağın algılandığını doğrulayın.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from .base import REQUEST_TIMEOUT, FetchContext, clean_whitespace

# Modül YAML'ında `sources:` altında kullanılacak benzersiz anahtar (dosya adıyla aynı önerilir)
SOURCE_NAME = "ornek_kaynak"

# `python src/manage.py sources` çıktısında gösterilecek kısa Türkçe açıklama
DESCRIPTION = "Örnek veri kaynağı açıklaması"

# True ise doğrudan odak sorgusuyla gelen sonuçlar `focus_keywords` eşleşmesi olmadan da tutulur
# (Akademik API'ler veya SHA-256 diff kaynakları için True, genel akışlar için False önerilir)
BYPASS_KEYWORD_FILTER = False


def fetch(source_cfg: dict[str, Any], ctx: FetchContext) -> list[dict[str, Any]]:
    """`source_cfg` ayarlarına göre ham öğe listesi döndürür.

    Her öğe sözlüğü en az şu alanları içermelidir:
      - source_type (str): Kaynak etiketi (ör. SOURCE_NAME veya f"{SOURCE_NAME}:alt")
      - title (str): Öğe başlığı
      - url (str): Kanıt veya kaynak bağlantısı
      - published_at (str): "YYYY-MM-DD" veya tarih metni
      - summary (str): Kısa özet (<= 1600 karakter önerilir)
      - points (int): Sıralama/ilgi puanı (yoksa 0)

    İsteğe bağlı zenginleştirme alanları:
      - doi, doi_url, arxiv_id, external_url, pdf_url
      - extracted_text (str): PDF veya uzun metin kesiti
      - institutional_access (bool), access_badge (str): "[Kurumsal Erişim / .edu.tr DOI]"
    """
    if not source_cfg.get("enabled"):
        return []

    items: list[dict[str, Any]] = []
    # Örnek:
    # resp = ctx.session.get("https://api.example.com/items", timeout=REQUEST_TIMEOUT)
    # resp.raise_for_status()
    # items.append({
    #     "source_type": SOURCE_NAME,
    #     "title": clean_whitespace("Başlık"),
    #     "url": "https://example.com/item/1",
    #     "published_at": dt.date.today().isoformat(),
    #     "summary": "Özet...",
    #     "points": 0,
    # })
    return items[: ctx.max_items]
