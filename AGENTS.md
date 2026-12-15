# AI Agent Instructions (`AGENTS.md`)

Bu depo, yerel **Antigravity CLI (`agy -p`)** ve deterministik Python toplayıcılarıyla çalışan **Modüler 2. Beyin ve Otonom Sektör Kırılma Motoru** şablonudur.

## Kurallar
1. **Ücretli LLM API Anahtarı Kullanma:** `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` gerektiren hiçbir kod veya konfigürasyon ekleme. Tüm LLM işlemleri `src/agy_client.py` (`agy -p --output-format json`) üzerinden yürür.
2. **Modül ve Kaynak Oluşturma / Düzenleme:**
   - Yeni bir konu modülü oluşturmadan önce `AI_MODULE_GUIDE.md` (Bölüm 1–5) ve `modules/_template.yaml` dosyalarını oku. Modül dosya adı `modules/<id>.yaml` olmalı ve `id` alanı dosya adıyla birebir eşleşmelidir.
   - Yeni bir veri kaynağı eklentisi oluşturmadan önce `AI_MODULE_GUIDE.md` (Bölüm 6) ve `src/sources/_template.py` dosyalarını oku. Yeni kaynakları yalnızca `src/sources/<kaynak>.py` olarak ekle; `src/fetchers.py` çekirdeğini düzenleme.
   - `_` ile başlayan şablon dosyaları (`modules/_template.yaml`, `src/sources/_template.py`) motor tarafından yoksayılır.
3. **Sırlar ve Ham Veriler:** `.env` dosyasını okuma, değiştirme veya commit etme. `data/raw/`, `state/`, `logs/` klasörleri yerel çalışma çıktısıdır.
4. **Windows & UTF-8:** Tüm dosya okuma/yazma işlemleri ve PowerShell betikleri PowerShell 5.1+ uyumlu ve UTF-8 olmalıdır.
5. **Doğrulama:** Bir modül ekledikten sonra `.\.venv\Scripts\python.exe src\manage.py list`, yeni bir kaynak eklentisi ekledikten sonra `.\.venv\Scripts\python.exe src\manage.py sources` komutunu çalıştırarak doğrula.
