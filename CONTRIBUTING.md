# Katkıda Bulunma Rehberi (`CONTRIBUTING.md`)

Bu projeye yeni konu modülleri (`modules/*.yaml`), veri kaynağı eklentileri (`src/sources/*.py`) veya hata düzeltmeleriyle katkıda bulunabilirsiniz.

## 1. Yeni Veri Kaynağı Eklentisi Ekleme (`src/sources/`)
1. `src/sources/_template.py` dosyasını `src/sources/<kaynak_adi>.py` olarak kopyalayın.
2. `SOURCE_NAME`, `DESCRIPTION`, `BYPASS_KEYWORD_FILTER` ve `fetch(source_cfg, ctx)` imzasını doldurun (`AI_MODULE_GUIDE.md` Bölüm 6).
3. Ağ hatalarında veya hız sınırlarında (`403`/`429`) programı çökertmeden uyarı basıp `[]` döndürün.
4. Doğrulayın:
   ```powershell
   .\.venv\Scripts\python.exe src\manage.py sources
   ```

## 2. Yeni Örnek Modül Ekleme (`modules/`)
1. `modules/_template.yaml` ve `AI_MODULE_GUIDE.md` kurallarına uyun.
2. `id` alanı dosya adıyla (`modules/<id>.yaml`) birebir aynı ve küçük harf ASCII `kebab-case` olmalıdır.
3. Doğrulayın:
   ```powershell
   .\.venv\Scripts\python.exe src\manage.py list
   ```

## 3. PR ve Kod Standartları
- **Sıfır Ücretli LLM API Anahtarı:** `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` veya `GEMINI_API_KEY` gerektiren hiçbir kod eklemeyin.
- **Sır ve Çalışma Çıktısı Paylaşmayın:** `.env`, `.venv/`, `state/`, `data/raw/`, `logs/` dosyalarını kesinlikle commit etmeyin.
- **Windows & UTF-8:** Tüm dosya okuma/yazmaları UTF-8 olmalı; PowerShell betikleri PowerShell 5.1+ ile uyumlu kalmalıdır.
