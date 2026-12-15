<div align="center">

<img src="assets/banner.svg" alt="Modüler 2. Beyin — Otonom Sektör Kırılma Motoru" width="100%" />

<br/><br/>

[![License: MIT](https://img.shields.io/badge/License-MIT-8b5cf6?style=for-the-badge)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Windows 10/11](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white)](#-3-dakikada-kurulum)
[![Zero LLM API Keys](https://img.shields.io/badge/LLM%20API%20Keys-0%20Required-10B981?style=for-the-badge)](#-neden-farklı)
[![Obsidian Ready](https://img.shields.io/badge/Obsidian-Vault%20Ready-7C3AED?style=for-the-badge&logo=obsidian&logoColor=white)](#-obsidian-ve-notebooklm)
[![Telegram Bot](https://img.shields.io/badge/Telegram-Cockpit%20Card-26A5E4?style=for-the-badge&logo=telegram&logoColor=white)](#-telegram-bot-ve-örnek-kokpit-kartı)

<h3>Ücretli LLM API anahtarı olmadan, haftada bir arka planda çalışıp Obsidian kasası, kavram grafiği, NotebookLM kaynağı ve 60 saniyelik Telegram kokpit kartı üreten tam tak-çıkar 2. Beyin motoru.</h3>

[⚡ Özellikler](#-neden-farklı) · [🧬 Mimari](#-mimari-akış) · [🚀 Hızlı Kurulum](#-3-dakikada-kurulum) · [🧩 Modül & Kaynak](#-kendi-modüllerinizi-ve-kaynaklarınızı-ekleyin) · [⌨️ Komutlar](#-hızlı-cli-referansı) · [🤖 AI Rehberi](AI_MODULE_GUIDE.md) · [❓ SSS](#-sık-karşılaşılan-sorunlar)

</div>

---

> [!IMPORTANT]
> **Sıfır Ücretli API Anahtarı & Sıfır Sürekli RAM Tüketimi:** Sistem `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` veya `GEMINI_API_KEY` kullanmaz; tüm sentez ve web doğrulamaları yerel **Antigravity CLI (`agy -p`)** üzerinden yürür. Sürekli açık daemon/servis kurmaz; haftada 1 kez `BelowNormal` CPU önceliğiyle çalışıp kapanır.

> [!TIP]
> **Tek Tıkla Kopyala & AI ile Genişlet:** Sağ üstteki **Use this template** butonuyla kendi reponuzu açın. İstediğiniz sektörü eklemek için kod yazmak yerine [AI_MODULE_GUIDE.md](AI_MODULE_GUIDE.md) dosyasını herhangi bir AI modele vermeniz yeterlidir.

---

## ⚡ Neden Farklı?

<table>
<tr>
<td width="50%" valign="top">

### 🧩 Tam Tak-Çıkar Mimari
- **Konular Modüler (`modules/*.yaml`):** Yeni sektör eklemek = yeni bir YAML dosyası. Çekirdek kod değişmez.
- **Kaynaklar da Modüler (`src/sources/*.py`):** 8 yerleşik kaynak (`arxiv`, `openalex`, `semantic_scholar`, `hn`, `reddit_rss`, `github_trending`, `yc_rfs`, `extra_rss`) otomatik keşfedilir; yeni kaynak için `_template.py` kopyalamak yeterlidir.

</td>
<td width="50%" valign="top">

### 🔥 Çoklu Kaynak Sinyal Çarpanı
- **`state/seen.db`:** Önceki haftalarda görülen makale/ürünler bir daha LLM'e gönderilmez.
- **Çapraz Doğrulama:** Aynı çalışma aynı hafta 2+ farklı kaynakta (ör. ArXiv + Hacker News + GitHub) görünürse **`[🔥 ÇOKLU KAYNAK SİNYALİ (Nx)]`** etiketiyle en üste taşınır.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 📄 Akıllı PDF & Akademik Tarama
- **ArXiv Limitations Kesimi:** `pypdf` ile yalnızca *Abstract* ve *Limitations / Future Work / Discussion / Conclusion* bölümlerini keser; geçici PDF'yi siler.
- **`.edu.tr` Kurumsal Erişim Listesi:** OpenAlex & Semantic Scholar'da kapalı erişimli önemli hakemli yayınları **`[Kurumsal Erişim / .edu.tr DOI]`** olarak işaretler.

</td>
<td width="50%" valign="top">

### 🧠 Obsidian Grafiği + Inbox + NotebookLM
- **Gelen Kutusu (`brain/inbox/`):** Hafta içinde bıraktığınız `.pdf`, `.md` veya `.txt` notlarını otomatik eşler ve dış sinyallerle sentezler.
- **Okunaklı Yapı (`_kavramlar/`):** `<Modül Adı> - Ana Bilgi.md`, `14 Ara 2026 - <Modül Adı>.md` ve ortak stratejik kavram köprüleriyle Obsidian `Ctrl + G` grafiğini gerçek fikir haritasına dönüştürür.

</td>
</tr>
</table>

---

## 🧬 Mimari Akış

```mermaid
flowchart LR
    classDef input fill:#1e1b4b,stroke:#818cf8,color:#e0e7ff,stroke-width:1.5px;
    classDef process fill:#451a03,stroke:#f59e0b,color:#fef3c7,stroke-width:1.5px;
    classDef llm fill:#3b0764,stroke:#c084fc,color:#f3e8ff,stroke-width:1.5px;
    classDef outObs fill:#064e3b,stroke:#34d399,color:#d1fae5,stroke-width:1.5px;
    classDef outTg fill:#0c4a6e,stroke:#38bdf8,color:#e0f2fe,stroke-width:1.5px;
    classDef outNlm fill:#134e4a,stroke:#2dd4bf,color:#ccfbf1,stroke-width:1.5px;

    M["🧩 modules/*.yaml<br/>Konu Modülleri"]:::input --> F["⚙️ src/fetchers.py"]:::process
    S["🔌 src/sources/*.py<br/>8+ Eklenti Kaynağı"]:::input --> F
    I["📥 brain/inbox/<br/>.pdf · .md · .txt"]:::input --> IN["🧠 inbox_processor.py"]:::process
    F --> DB["🗄️ state/seen.db<br/>Tekilleştirme + Nx Boost"]:::process
    IN --> AGY["🤖 agy -p<br/>Map → Web → Reduce → Çapraz"]:::llm
    DB --> AGY
    AGY --> OBS["🗂️ Obsidian Kasası<br/>DASHBOARD · Ana Bilgi · _kavramlar"]:::outObs
    AGY --> TG["📬 Telegram<br/>60sn Kokpit + .md Eki"]:::outTg
    OBS --> NLM["📓 NotebookLM<br/>MCP veya Google Drive"]:::outNlm
```

---

## 🚀 3 Dakikada Kurulum

### 1. Repoyu Kopyalayın
```powershell
git clone https://github.com/yigitYur650/arastirma-beyin.git
cd arastirma-beyin
```

### 2. Tek Komutla Sanal Ortamı Kurun
*(Windows 10/11 + Python 3.11+ ve kurulu `agy` CLI gerekir)*
```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

### 3. `agy` Oturumunu Doğrulayın
```powershell
agy login
agy usage
```

### 4. İlk Test ve Tam Çalıştırma
```powershell
# Güvenli deneme (ilk 2 modül, kaynak başı 3 öğe, git/Telegram/rclone kapalı)
.\.venv\Scripts\python.exe src\run.py --dry-run

# Tüm aktif modüllerle canlı çalıştırma + Telegram yayını
.\.venv\Scripts\python.exe src\run.py --force
```

### 5. Haftalık Otomasyonu Kurun (Her Pazartesi 09:00)
Bilgisayar o saatte kapalıysa ilk açıldığında `BelowNormal` CPU önceliğiyle otomatik çalışır:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_task_scheduler.ps1
```

---

## 🧩 Kendi Modüllerinizi ve Kaynaklarınızı Ekleyin

<details>
<summary><b>📌 3 Yolla Yeni Konu Modülü ve Yeni Veri Kaynağı Ekleme (Tıklayıp Açın)</b></summary>

1. **Tek Komutluk Sihirbaz (`agy -p` önerisiyle):**
   ```powershell
   .\.venv\Scripts\python.exe src\manage.py add "B2B SaaS ve Yapay Zeka Fiyatlama"
   ```
2. **Herhangi Bir AI Modele Ürettirme (Claude, ChatGPT, Gemini, Antigravity):**
   - [AI_MODULE_GUIDE.md](AI_MODULE_GUIDE.md) içindeki hazır **Master Prompt** şablonunu kopyalayıp AI asistana yapıştırın; hem yeni konu YAML'ı (`modules/<id>.yaml`) hem yeni kaynak eklentisi (`src/sources/<kaynak>.py`) yazdırabilirsiniz.
3. **Şablondan Elle Kopyalama:**
   - Modül için: [modules/\_template.yaml](modules/_template.yaml) -> `modules/<id>.yaml`
   - Kaynak için: [src/sources/\_template.py](src/sources/_template.py) -> `src/sources/<kaynak>.py`

Başlangıç örnek modülünü kapatmak veya modülleri yönetmek için:
```powershell
.\.venv\Scripts\python.exe src\manage.py list
.\.venv\Scripts\python.exe src\manage.py sources
.\.venv\Scripts\python.exe src\manage.py disable example-ai-trends
```

</details>

---

## 📬 Telegram Bot ve Örnek Kokpit Kartı

<details>
<summary><b>📲 Telegram BotFather Kurulumu ve 60 Saniyelik Kart Örneği (Tıklayıp Açın)</b></summary>

1. Telegram'da **`@BotFather`** üzerinden `/newbot` ile bot açıp token'ı `.env` içindeki `TELEGRAM_BOT_TOKEN=` satırına yazın.
2. Kendi botunuza Telegram'dan **`/start`** gönderin.
3. Tarayıcıda `https://api.telegram.org/bot<TOKEN>/getUpdates` açarak `"chat":{"id": ...}` numarasını `.env` içindeki `TELEGRAM_CHAT_ID=` satırına yazın.
4. Test edin: `.\.venv\Scripts\python.exe src\run.py --test-telegram`

**Haftalık Gönderilen Örnek Kokpit Kartı:**
```text
🧭 STRATEJİ KOKPİTİ | 2026-W51
60 Saniyelik Çapraz Sentez

📡 MODÜL SİNYALLERİ
• Makro & Ekonomi: Kod üretim maliyeti düşerken doğrulama yükü ana darboğaza dönüştü.
• AI-Native Yazılım: MicroVM sandbox ve MCP OAuth 2.1 güvenliği standartlaşıyor.

🚀 HAFTANIN 3 ÇAPRAZ FIRSATI
1️⃣ Kanıt Zincirli Sonuç Faturalama (Provenance & Outcome Metering)
2️⃣ Durumlu Kurumsal Ajanlar İçin Deterministik Rollback Katmanı
3️⃣ Öz-Barındırmalı Kurumsal MCP Güvenlik Geçidi

🎓 .edu.tr İLE İNDİRİLECEK MAKALE LİSTESİ
• Agentic SE Roadmap (ACM): https://doi.org/10.1145/3861334
```
*(Mesajın hemen ardından tam çapraz sentez `.md` dosyası belge eki olarak gönderilir.)*

</details>

---

## 🗂️ Obsidian ve NotebookLM

<details>
<summary><b>🧠 Obsidian Kasası (Ctrl + G) ve NotebookLM / Google Drive Bağlantısı (Tıklayıp Açın)</b></summary>

### Obsidian (Türkçe Arayüz)
1. Açılışta **"Yeni kasa oluştur"** yerine **"Bir klasörü kasa olarak belirle -> Aç"** butonuna basın.
2. Proje içindeki `brain` klasörünü seçin ve `DASHBOARD.md` dosyasını açın.
3. **`Ctrl + G`** ile modüllerin ve `brain/_kavramlar/` altındaki ortak temaların birbirine nasıl bağlandığını canlı grafik olarak görün.

### NotebookLM & Google Drive
- **NotebookLM MCP:** `npx -y @m4ykeldev/notebooklm-mcp auth` ile giriş yapıp `DASHBOARD.md`, `<Modül Adı> - Ana Bilgi.md` ve `_cross_synthesis/` dosyalarını doğrudan bir deftere yükleyebilirsiniz.
- **Otomatik Google Drive (`rclone`):** `rclone` kurup [setup_gdrive_rclone.ps1](scripts/setup_gdrive_rclone.ps1) çalıştırın ve [global.yaml](config/global.yaml) içinde `rclone_remote: "gdrive:NotebookLM/SecondBrain"` ayarlayın. *(Not: Ortak `rclone` istemcisi `403 rate_limit_exceeded` verirse kendi ücretsiz Google Cloud Desktop OAuth Client ID/Secret'ınızı `-ClientId` / `-ClientSecret` ile verebilirsiniz.)*

</details>

---

## ⌨️ Hızlı CLI Referansı

| Komut | Açıklama |
| :--- | :--- |
| `.\.venv\Scripts\python.exe src\manage.py list` | Tüm modülleri durum, sıklık ve son çalışma tarihiyle listeler |
| `.\.venv\Scripts\python.exe src\manage.py sources` | Otomatik keşfedilen kaynak eklentilerini (`src/sources/`) listeler |
| `.\.venv\Scripts\python.exe src\manage.py add "Konu"` | `agy -p` ile yeni konu modülü `.yaml` dosyası oluşturur |
| `.\.venv\Scripts\python.exe src\manage.py enable <id>` / `disable <id>` | Modülü aktif veya pasif yapar |
| `.\.venv\Scripts\python.exe src\run.py --dry-run` | Güvenli uçtan uca test çalıştırması yapar |
| `.\.venv\Scripts\python.exe src\run.py --module <id> --force` | Yalnızca tek bir modülü zorla çalıştırır |
| `.\.venv\Scripts\python.exe src\run.py --skip-fetch --force` | Yeni veri çekmeden mevcut `data/raw/` verisini tekrar sentezler |
| `.\.venv\Scripts\python.exe src\run.py --test-telegram` | `.env` Telegram bot bağlantısını test eder |

---

## ❓ Sık Karşılaşılan Sorunlar

<details>
<summary><b>🛠️ Sorun Giderme Tablosu (Tıklayıp Açın)</b></summary>

| Durum | Çözüm |
| :--- | :--- |
| `agy` oturum veya kota hatası (`exit code 3`) | `agy login` ile oturumu yenileyin. Motor kaldığı adımı `state/run_YYYY-Www.json` içinde saklar; sonraki açılışta kaldığı yerden devam eder. |
| Aynı hafta tekrar çalıştırmak istiyorum | Haftalık kilidi (`state/last_run_week.txt`) aşmak için `--force` bayrağını ekleyin. |
| `Reddit RSS` veya `Semantic Scholar` `429` uyarısı | İlgili API anlık hız sınırı koymuştur; motor çökmeden uyarı yazdırıp diğer kaynaklarla devam eder. |
| `rclone` Google Drive `403 rate_limit_exceeded` | Kendi ücretsiz Google Cloud Desktop OAuth anahtarınızı kullanın (`setup_gdrive_rclone.ps1 -ClientId ... -ClientSecret ...`). |

</details>

---

<div align="center">

📖 [AI Modül & Kaynak Rehberi](AI_MODULE_GUIDE.md) · 🤖 [Ajan Talimatları](AGENTS.md) · 🤝 [Katkıda Bulunma](CONTRIBUTING.md) · 📄 [MIT Lisansı](LICENSE)

</div>
