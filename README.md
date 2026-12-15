# Modüler 2. Beyin ve Otonom Sektör Kırılma Motoru

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](https://www.python.org/)
[![Platform: Windows 10/11](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D6.svg)](#kurulum-adım-adım)
[![Zero LLM API Keys](https://img.shields.io/badge/LLM%20API%20Keys-0%20Required-2EA44F.svg)](#neden-farklı)
[![Obsidian + NotebookLM](https://img.shields.io/badge/Output-Obsidian%20%2B%20NotebookLM%20%2B%20Telegram-7C3AED.svg)](#obsidian-ve-notebooklm-bağlantısı)

Ücretli LLM API anahtarı (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`) kullanmadan, yerel **Antigravity CLI (`agy -p`)** ve deterministik Python veri toplayıcılarıyla çalışan, Windows üzerinde haftada bir arka planda düşük öncelikle (`BelowNormal`) tetiklenen **tak-çıkar (plug-and-play) Modüler 2. Beyin** sistemi.

---

## Neden Farklı?

- **Tam Tak-Çıkar Mimari (`modules/*.yaml` + `src/sources/*.py`):** Hem takip etmek istediğiniz konular hem de veri kaynakları modülerdir; kod değiştirmeden yeni konu ve yeni kaynak ekleyebilirsiniz.
- **Çoklu Kaynak Sinyal Çarpanı (`state/seen.db`):** Önceki haftalarda işlenen içerikleri tekrar LLM'e göndermez. Aynı çalışma aynı hafta 2+ farklı kaynakta (ör. ArXiv + Hacker News + GitHub) görünürse `[🔥 ÇOKLU KAYNAK SİNYALİ (Nx)]` olarak en üste taşınır.
- **Akıllı PDF & Akademik Tarama:** ArXiv PDF'lerinden `pypdf` ile yalnızca *Abstract* ve *Limitations / Future Work / Discussion / Conclusion* bölümlerini keser; OpenAlex & Semantic Scholar üzerindeki kapalı erişimli hakemli yayınları `[Kurumsal Erişim / .edu.tr DOI]` olarak işaretler.
- **Kişisel Gelen Kutusu (`brain/inbox/`):** Hafta içinde bıraktığınız `.pdf`, `.md` veya `.txt` notlarını otomatik olarak en uygun modüle bağlar ve dış dünya sinyalleriyle çapraz sentezler.
- **Obsidian Grafiği + NotebookLM + Telegram:** Okunaklı Türkçe dosya adları (`<Modül Adı> - Ana Bilgi.md`), ortak stratejik kavram köprüleri (`brain/_kavramlar/`), çapraz fırsat raporu ve 60 saniyelik tek yönlü Telegram kokpit kartı üretir.

---

## Mimari Akış

```mermaid
flowchart LR
    M["modules/*.yaml"] --> F["src/fetchers.py"]
    S["src/sources/*.py (8+ Eklenti)"] --> F
    I["brain/inbox/ (.pdf, .md, .txt)"] --> IN["inbox_processor.py"]
    F --> DB["state/seen.db (Tekilleştirme + Nx Çarpan)"]
    IN --> AGY["agy -p (Map -> Web Search -> Reduce -> Çapraz Sentez)"]
    DB --> AGY
    AGY --> OBS["Obsidian Kasası (brain/ + DASHBOARD.md + _kavramlar/)"]
    AGY --> TG["Telegram Kokpit Kartı + .md Eki"]
    OBS --> NLM["NotebookLM / Google Drive (MCP veya rclone)"]
```

---

## Kurulum (Adım Adım)

### 1. Şablonu Kopyalayın
GitHub'da sağ üstten **"Use this template"** butonuna tıklayarak kendi deponuzu oluşturun veya klonlayın:
```powershell
git clone https://github.com/<KULLANICI_ADINIZ>/<REPO_ADINIZ>.git
cd <REPO_ADINIZ>
```

### 2. Ön Gereksinimler
- **Windows 10 / 11**
- **Python 3.11+** ([python.org](https://www.python.org/downloads/) üzerinden kurulu; *"Add Python to PATH"* işaretli)
- **Antigravity CLI (`agy`)** kurulu olmalı

### 3. Tek Komutla Ortamı Kurun
```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```
Bu betik Python 3.11+ sürümünü otomatik bulur, `.venv` oluşturur, `requirements.txt` paketlerini yükler ve `.env` şablonunu kopyalar.

### 4. Antigravity CLI (`agy`) Oturumunu Doğrulayın
```powershell
agy login
agy usage
```

### 5. Telegram Botunu Bağlayın (Opsiyonel)
1. Telegram'da **`@BotFather`** üzerinden `/newbot` ile yeni bir bot oluşturun ve verilen token'ı `.env` dosyasındaki `TELEGRAM_BOT_TOKEN=` satırına yazın.
2. Kendi botunuza Telegram'dan **`/start`** gönderin.
3. Tarayıcıdan `https://api.telegram.org/bot<TOKEN>/getUpdates` açarak `"chat":{"id": ...}` numaranızı alın ve `.env` dosyasındaki `TELEGRAM_CHAT_ID=` satırına yazın.
4. Test edin:
   ```powershell
   .\.venv\Scripts\python.exe src\run.py --test-telegram
   ```

### 6. Kendi Modüllerinizi ve Kaynaklarınızı Ekleyin
Başlangıçta örnek olarak [example-ai-trends.yaml](modules/example-ai-trends.yaml) gelir. Kendi konularınızı **3 yoldan** ekleyebilirsiniz:
- **Otomatik Sihirbaz (`agy -p`):** `.\.venv\Scripts\python.exe src\manage.py add "Konu Adı"`
- **Herhangi Bir AI Modele Ürettirme:** [AI_MODULE_GUIDE.md](AI_MODULE_GUIDE.md) içindeki hazır istemi Claude, ChatGPT, Gemini veya Antigravity'ye vererek modül YAML'ı veya yeni kaynak eklentisi (`src/sources/*.py`) ürettirin.
- **Şablondan Kopyalama:** [modules/\_template.yaml](modules/_template.yaml) veya [src/sources/\_template.py](src/sources/_template.py) dosyalarını kopyalayıp düzenleyin.

### 7. İlk Test ve İlk Tam Çalıştırma
```powershell
# Hızlı test (ilk 2 modül, kaynak başı 3 öğe, git/Telegram/rclone kapalı)
.\.venv\Scripts\python.exe src\run.py --dry-run

# Tüm aktif modüllerle ilk tam çalıştırma + Telegram yayını
.\.venv\Scripts\python.exe src\run.py --force
```

### 8. Haftalık Otomasyonu Kurun (Her Pazartesi 09:00)
Bilgisayar o saatte kapalıysa ilk açıldığında arka planda `BelowNormal` CPU önceliğiyle otomatik çalışması için:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_task_scheduler.ps1
```
Kaldırmak için: `powershell -ExecutionPolicy Bypass -File scripts\install_task_scheduler.ps1 -Uninstall`

---

## Hızlı CLI Referansı

| Komut | Ne İşe Yarar? |
| :--- | :--- |
| `.\.venv\Scripts\python.exe src\manage.py list` | Tüm modülleri durum, sıklık ve son çalışma bilgisiyle listeler |
| `.\.venv\Scripts\python.exe src\manage.py sources` | Otomatik keşfedilen kaynak eklentilerini (`src/sources/`) listeler |
| `.\.venv\Scripts\python.exe src\manage.py add "Konu"` | `agy -p` ile yeni konu modülü `.yaml` dosyası oluşturur |
| `.\.venv\Scripts\python.exe src\manage.py enable <id>` / `disable <id>` | Modülü açar veya kapatır |
| `.\.venv\Scripts\python.exe src\run.py --dry-run` | Güvenli uçtan uca test çalıştırması yapar |
| `.\.venv\Scripts\python.exe src\run.py --module <id> --force` | Yalnızca tek modülü zorla çalıştırır |
| `.\.venv\Scripts\python.exe src\run.py --skip-fetch --force` | İnternetten çekmeden mevcut `data/raw/` verisini tekrar sentezler |

---

## Obsidian ve NotebookLM Bağlantısı

- **Obsidian:** Obsidian'ı Türkçe arayüzde **"Bir klasörü kasa olarak belirle -> Aç"** diyerek bu projedeki `brain/` klasörünü seçin ve `DASHBOARD.md` dosyasını açın. `Ctrl + G` ile modüllerin ve `brain/_kavramlar/` altındaki ortak temaların görsel bilgi ağını gezebilirsiniz.
- **NotebookLM (MCP):** `npx -y @m4ykeldev/notebooklm-mcp auth` ile giriş yapıp `DASHBOARD.md`, `<Modül Adı> - Ana Bilgi.md` ve `_cross_synthesis/` dosyalarını doğrudan bir deftere kaynak olarak ekleyebilirsiniz.
- **Google Drive + NotebookLM (`rclone`):** `rclone` kurup `scripts\setup_gdrive_rclone.ps1` çalıştırın ve `config/global.yaml` içinde `rclone_remote: "gdrive:NotebookLM/SecondBrain"` ayarlayın. *(Not: Ortak `rclone` OAuth istemcisi `403 rate_limit_exceeded` verirse Google Cloud Console'dan ücretsiz kendi Desktop OAuth Client ID/Secret'ınızı oluşturup `-ClientId` / `-ClientSecret` ile geçebilirsiniz.)*

---

## Dokümantasyon ve Katkı

- AI Modelleri İçin Modül & Kaynak Eklentisi Tarifi: [AI_MODULE_GUIDE.md](AI_MODULE_GUIDE.md)
- Kodlama Ajanları Talimatı: [AGENTS.md](AGENTS.md)
- Katkıda Bulunma: [CONTRIBUTING.md](CONTRIBUTING.md)
- Lisans: [LICENSE](LICENSE) (MIT)

---

## Sık Karşılaşılan Sorunlar

| Durum | Çözüm |
| :--- | :--- |
| `agy` oturum veya kota hatası (`exit code 3`) | `agy login` ile oturumu yenileyin. Motor kaldığı adımı `state/run_YYYY-Www.json` içinde saklar; sonraki açılışta kaldığı yerden devam eder. |
| Aynı hafta tekrar çalıştırmak istiyorum | Haftalık kilidi (`state/last_run_week.txt`) aşmak için `--force` ekleyin. |
| `Reddit RSS` veya `Semantic Scholar` `429` uyarısı | İlgili API geçici hız sınırı koymuştur; motor çökmeden uyarı yazdırıp diğer kaynaklarla devam eder. |
| `rclone` Google Drive `403 rate_limit_exceeded` | Kendi ücretsiz Google Cloud Desktop OAuth anahtarınızı kullanın (`setup_gdrive_rclone.ps1 -ClientId ... -ClientSecret ...`). |
