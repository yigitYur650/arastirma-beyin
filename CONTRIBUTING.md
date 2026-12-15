# Katkıda Bulunma Rehberi (`CONTRIBUTING.md`)

Bu repo topluluk katkılarıyla büyüyen tak-çıkar modül ve kaynak kataloğudur. Katkılar **Fork -> Pull Request** akışıyla alınır; yalnızca depo sahibi (`CODEOWNERS`) inceleyip `main` dalına birleştirir.

## 1. Topluluk Konu Modülü Ekleme (`modules/community/`)
1. `modules/_template.yaml` ve `AI_MODULE_GUIDE.md` kurallarına göre modülünüzü hazırlayın.
2. Dosyayı `modules/` köküne değil **`modules/community/<modul-id>.yaml`** altına **`enabled: false`** olarak koyun (böylece repoyu yeni çekenlerin haftalık kotası otomatik dolmaz; isteyen `python src/manage.py use <modul-id>` ile kurar).
3. `id` alanı dosya adıyla (`kebab-case`) birebir aynı olmalıdır.

## 2. Yeni Veri Kaynağı Eklentisi Ekleme (`src/sources/`)
1. `src/sources/_template.py` dosyasını `src/sources/<kaynak_adi>.py` olarak kopyalayın.
2. `SOURCE_NAME`, `DESCRIPTION`, `BYPASS_KEYWORD_FILTER` ve `fetch(source_cfg, ctx)` imzasını doldurun (`AI_MODULE_GUIDE.md` Bölüm 6).
3. Ağ hatalarında veya hız sınırlarında (`403`/`429`) programı çökertmeden uyarı basıp `[]` döndürün.

## 3. PR Öncesi Doğrulama
PR açmadan önce mutlaka şu doğrulama betiğini çalıştırın (GitHub Actions CI da aynı kontrolü koşar):

```powershell
.\.venv\Scripts\python.exe scripts\validate_repo.py
.\.venv\Scripts\python.exe src\manage.py catalog
.\.venv\Scripts\python.exe src\manage.py sources
```

## 4. Kurallar
- **Sıfır Ücretli LLM API Anahtarı:** `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` veya `GEMINI_API_KEY` gerektiren hiçbir kod eklemeyin.
- **Sır ve Çalışma Çıktısı Paylaşmayın:** `.env`, `.venv/`, `state/`, `data/raw/`, `logs/` dosyalarını kesinlikle commit etmeyin.
- **Windows & UTF-8:** Tüm dosya okuma/yazmaları UTF-8 olmalı; PowerShell betikleri PowerShell 5.1+ ile uyumlu kalmalıdır.
