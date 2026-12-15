## Katkı Türü
- [ ] Topluluk Konu Modülü (`modules/community/<modul-id>.yaml`)
- [ ] Yeni Veri Kaynağı Eklentisi (`src/sources/<kaynak>.py`)
- [ ] Hata Düzeltme / Dokümantasyon

## Kısa Açıklama
<!-- Eklediğiniz modülün veya kaynağın amacını 1-2 cümleyle özetleyin -->

## Kontrol Listesi
- [ ] Topluluk konu modülünü `modules/community/` altına `enabled: false` olarak ekledim (`modules/` köküne değil).
- [ ] Modül `id` alanı dosya adıyla (`kebab-case`) birebir aynı.
- [ ] Yeni kaynak eklentisinde `SOURCE_NAME` ve `fetch(source_cfg, ctx)` tanımlı; hata/429 durumunda `[]` döndürüyor.
- [ ] Hiçbir ücretli LLM API anahtarı, `.env` dosyası veya kişisel veri içermiyor.
- [ ] Yerel doğrulamayı çalıştırdım: `python scripts/validate_repo.py`
