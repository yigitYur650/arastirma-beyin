<div align="center">

![Araştırma Beyni](assets/header.svg)

<br/>

[![License: MIT](https://img.shields.io/badge/license-MIT-171717?style=flat-square&labelColor=0a0a0a)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-171717?style=flat-square&labelColor=0a0a0a)](https://www.python.org/)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%2F11-171717?style=flat-square&labelColor=0a0a0a)](#kurulum)
[![LLM API Keys: None](https://img.shields.io/badge/API%20keys-none-171717?style=flat-square&labelColor=0a0a0a)](#özellikler)

<p>
  <a href="#nasıl-çalışır">Nasıl Çalışır?</a> ·
  <a href="#özellikler">Özellikler</a> ·
  <a href="#mimari">Mimari</a> ·
  <a href="#kurulum">Kurulum</a> ·
  <a href="#modül-ve-kaynak-ekleme">Modül &amp; Kaynak</a> ·
  <a href="#komutlar">Komutlar</a> ·
  <a href="#entegrasyonlar">Entegrasyonlar</a> ·
  <a href="AI_MODULE_GUIDE.md">AI Rehberi</a>
</p>

</div>

---

Yerel **Antigravity CLI (`agy -p`)** ve deterministik Python toplayıcılarıyla çalışan, haftada bir bilgisayar açıldığında düşük öncelikle (`BelowNormal`) tetiklenip **Obsidian kasası**, **NotebookLM kaynağı** ve **60 saniyelik Telegram özeti** üreten modüler bilgi işleme sistemi.

Ücretli LLM API anahtarı (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`) kullanmaz. Sürekli açık arka plan servisi veya daemon çalıştırmaz; işini bitirip kapanır.

---

## Nasıl Çalışır?

Sistem kurulduktan sonra sizin ayrıca bir şey başlatmanıza gerek kalmadan haftalık bir araştırma döngüsüyle çalışır:

1. **Konularınızı seçersiniz ve kendi notlarınızı bırakırsınız:** `modules/` klasöründe takip etmek istediğiniz alanları belirlersiniz (ör. AI yazılım mühendisliği, B2B SaaS, makro ekonomi). Hafta içinde karşılaştığınız PDF makaleleri, linkleri veya kısa fikir notlarını da `brain/inbox/` klasörüne atarsınız.
2. **Haftada bir otomatik uyanır:** Windows Görev Zamanlayıcı her **Pazartesi 09:00**'da motoru tetikler. Bilgisayar o saatte kapalıysa, sonrasında ilk açtığınız anda bilgisayarınızı yavaşlatmadan (`BelowNormal` öncelikle) arka planda başlar.
3. **Gürültüyü eleyip haftalık tarama yapar:** Her modül için ArXiv, OpenAlex, Semantic Scholar, Hacker News, Reddit, GitHub Trending ve özel RSS kaynaklarını tarar. Önceki haftalarda gördüğü içerikleri SQLite (`state/seen.db`) üzerinden eler; aynı konu aynı hafta 2+ farklı yerde konuşuluyorsa en üste taşır. ArXiv PDF'lerinin özellikle *Limitations / Future Work* kısımlarını keser; kapalı erişimli hakemli makaleleri `.edu.tr` DOI listesine ayırır.
4. **Yerel `agy -p` ile 4 aşamalı sentez kurar:**
   - **Inbox eşleştirme:** `brain/inbox/` içine bıraktığınız notları uygun modüle bağlar ve `_processed/` altına arşivler.
   - **Haritalama & canlı web doğrulaması:** Toplanan sinyalleri ve `config/watchlist.yaml` içindeki özel takip konularınızı son 7 günün güncel web aramasıyla doğrular.
   - **Katmanlı hafıza güncellemesi:** Her modülün haftalık raporunu (`weekly/`) ve max `1.800` kelimelik `<Modül Adı> - Ana Bilgi.md` özetini günceller; güncelliğini yitiren eski tezleri `Arşiv Günlüğü` dosyasına kaydırır.
   - **Çapraz sentez ve kavram köprüleri:** Tüm modülleri yukarıdan okuyarak haftanın en güçlü 3 fırsatını çıkarır ve ortak temaları `brain/_kavramlar/` altında birbirine bağlar.
5. **Özetinizi bırakıp tamamen kapanır:** İşlem yaklaşık 3–5 dakikada bittiğinde `brain/DASHBOARD.md` güncellenir, Telegram'a 60 saniyelik özet kartı + tam rapor `.md` dosyası gelir ve sistem kendini kapatır (arka planda RAM tüketmez).

### Haftalık Çalışma Döngüsü

| Zaman | Ne Olur? | Tekrar Çalışır mı? |
| :--- | :--- | :--- |
| **Pazartesi 09:00** (veya PC kapalıysa ilk açılışta) | Tüm `weekly` modüller ve zamanı gelen `biweekly` modüller taranır, sentezlenir ve dağıtılır. | Hayır; `state/last_run_week.txt` haftalık kilidi konur. |
| **Aynı hafta PC yeniden açıldığında** | Motor haftalık kilidi görüp milisaniyeler içinde çıkar; kotanızı harcamaz. | Yalnızca `--force` ile zorlanırsa. |
| **Hafta içi herhangi bir an** | `brain/inbox/` içine attığınız yeni not/PDF bir sonraki Pazartesi çalışmasını bekler. | İsterseniz `src/run.py --force` ile hemen çalıştırılır. |
| **Kota/ağ kesintisi olursa** | Kaldığı adım `state/run_YYYY-Www.json` içine yazılır; sonraki çalışmada kaldığı yerden devam eder. | Evet, tamamlanana kadar. |

---

## Özellikler

- **Tak-çıkar konu modülleri (`modules/*.yaml`):** Yeni araştırma alanı eklemek için kod değiştirilmez; tek bir YAML dosyası eklenir.
- **Tak-çıkar veri kaynakları (`src/sources/*.py`):** 8 yerleşik kaynak (`arxiv`, `openalex`, `semantic_scholar`, `hn`, `reddit_rss`, `github_trending`, `yc_rfs`, `extra_rss`) otomatik keşfedilir. Yeni kaynak eklemek için `src/sources/_template.py` kopyalanır.
- **SQLite tekilleştirme ve çoklu kaynak çarpanı (`state/seen.db`):** Önceki haftalarda görülen öğeler tekrar işlenmez. Aynı çalışma aynı hafta 2+ farklı kaynakta görünürse `[🔥 ÇOKLU KAYNAK SİNYALİ (Nx)]` olarak en üste taşınır.
- **ArXiv PDF kesimi ve `.edu.tr` DOI listesi:** ArXiv PDF'lerinden `pypdf` ile yalnızca *Abstract* ve *Limitations / Future Work / Discussion / Conclusion* bölümleri kesilir. OpenAlex ve Semantic Scholar üzerindeki kapalı erişimli hakemli makaleler `[Kurumsal Erişim / .edu.tr DOI]` etiketiyle okuma listesine ayrılır.
- **Kişisel gelen kutusu (`brain/inbox/`):** Hafta içinde bırakılan `.pdf`, `.md` ve `.txt` notları otomatik olarak ilgili modüle eşlenir, dış sinyallerle birleştirilir ve `_processed/` altına taşınır.
- **Katmanlı hafıza ve kavram grafiği:** Her modül için `1.800` kelime tavanlı `<Modül Adı> - Ana Bilgi.md`, haftalık raporlar, eskiyen tezler için `Arşiv Günlüğü`, 4 haftalık `theses.json` hafızası ve modülleri birbirine bağlayan `brain/_kavramlar/` düğümleri üretilir.
- **Checkpoint kurtarma:** `agy -p` kota veya ağ hatasında kaldığı adımı `state/run_YYYY-Www.json` içine yazar ve sonraki çalışmada kaldığı yerden devam eder.

---

## Mimari

```mermaid
flowchart LR
    classDef nodeDark fill:#111111,stroke:#404040,color:#e5e5e5,stroke-width:1px;
    classDef nodeFocal fill:#fafafa,stroke:#ffffff,color:#0a0a0a,stroke-width:1.5px;

    M["modules/*.yaml"]:::nodeDark --> F["src/fetchers.py"]:::nodeDark
    S["src/sources/*.py"]:::nodeDark --> F
    I["brain/inbox/"]:::nodeDark --> IN["src/inbox_processor.py"]:::nodeDark
    F --> DB["state/seen.db"]:::nodeDark
    IN --> AGY["agy -p (Map / Web / Reduce / Cross)"]:::nodeFocal
    DB --> AGY
    AGY --> OBS["brain/ (Obsidian + _kavramlar/)"]:::nodeDark
    AGY --> TG["Telegram (Özet + .md)"]:::nodeDark
    OBS --> NLM["NotebookLM / Google Drive"]:::nodeDark
```

```text
arastirma-beyin/
├── config/
│   ├── global.yaml               # Dil, kelime sınırı, haftalık web arama bütçesi
│   └── watchlist.yaml            # Tek satırla eklenen özel takip konuları
├── modules/
│   ├── _template.yaml            # Yeni modül şablonu (yoksayılır)
│   ├── community/                # Topluluk PR modül kataloğu (`manage.py use <id>`)
│   └── example-ai-trends.yaml    # Başlangıç örnek modülü
├── src/
│   ├── sources/                  # Tak-çıkar veri kaynağı eklentileri (_template.py dahil)
│   ├── agy_client.py             # Yerel `agy -p --output-format json` sarmalayıcısı
│   ├── db.py                     # SQLite tekilleştirme ve çoklu kaynak çarpanı
│   ├── fetchers.py               # Dinamik kaynak orkestratörü
│   ├── inbox_processor.py        # brain/inbox/ yönlendiricisi
│   ├── synthesize.py             # Map, canlı web araması, Reduce, çapraz sentez
│   ├── publishers.py             # DASHBOARD.md, rclone, Telegram
│   ├── manage.py                 # Modül ve kaynak yönetim CLI'ı
│   └── run.py                    # Ana çalıştırıcı
├── brain/                        # Doğrudan Obsidian kasası olarak açılan çıktı klasörü
├── scripts/                      # setup.ps1, run_weekly.ps1, install_task_scheduler.ps1
├── AI_MODULE_GUIDE.md            # AI modelleri için modül & kaynak yazma tarifi
└── AGENTS.md                     # Kodlama ajanları için repo kuralları
```

---

## Kurulum

**Gereksinimler:** Windows 10/11, Python 3.11+ (*Add Python to PATH* işaretli), yerel Antigravity CLI (`agy`).

1. **Depoyu klonlayın** (veya sağ üstten **Use this template** ile kopyalayın):
   ```powershell
   git clone https://github.com/yigitYur650/arastirma-beyin.git
   cd arastirma-beyin
   ```

2. **Sanal ortamı ve bağımlılıkları tek komutla kurun:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
   ```

3. **Antigravity CLI oturumunu doğrulayın:**
   ```powershell
   agy login
   agy usage
   ```

4. **İlk test ve tam çalıştırma:**
   ```powershell
   # Güvenli deneme (ilk 2 modül, kaynak başı 3 öğe, git/Telegram/rclone kapalı)
   .\.venv\Scripts\python.exe src\run.py --dry-run

   # Tüm aktif modüllerle tam çalıştırma
   .\.venv\Scripts\python.exe src\run.py --force
   ```

5. **Haftalık otomatik zamanlamayı kurun (her Pazartesi 09:00 + PC kapalıysa ilk açılışta):**
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\install_task_scheduler.ps1
   ```
   Kaldırmak için: `powershell -ExecutionPolicy Bypass -File scripts\install_task_scheduler.ps1 -Uninstall`

---

## Modül ve Kaynak Ekleme

Başlangıçta yalnızca örnek olarak [example-ai-trends.yaml](modules/example-ai-trends.yaml) gelir. Kendi konularınızı 3 yoldan ekleyebilirsiniz:

1. **CLI sihirbazı (`agy -p` önerisiyle):**
   ```powershell
   .\.venv\Scripts\python.exe src\manage.py add "Konu Adı"
   ```
2. **Herhangi bir AI modele ürettirme:** [AI_MODULE_GUIDE.md](AI_MODULE_GUIDE.md) içindeki hazır istemi kopyalayıp Claude, ChatGPT, Gemini veya Antigravity'ye vererek hem yeni konu YAML'ı (`modules/<id>.yaml`) hem de yeni veri kaynağı eklentisi (`src/sources/<kaynak>.py`) yazdırabilirsiniz.
3. **Şablondan elle kopyalama:**
   - Modül: [modules/\_template.yaml](modules/_template.yaml) -> `modules/<id>.yaml`
   - Kaynak: [src/sources/\_template.py](src/sources/_template.py) -> `src/sources/<kaynak>.py`

Örnek modülü kapatmak, topluluk kataloğundan modül kurmak ve mevcut yapıyı görmek için:
```powershell
.\.venv\Scripts\python.exe src\manage.py list
.\.venv\Scripts\python.exe src\manage.py catalog
.\.venv\Scripts\python.exe src\manage.py use ai-native-software
.\.venv\Scripts\python.exe src\manage.py sources
.\.venv\Scripts\python.exe src\manage.py disable example-ai-trends
```

Kendi oluşturduğunuz modül veya kaynak eklentisini başkalarının da kullanabilmesi için Fork -> Pull Request açabilirsiniz (`modules/community/` altına veya `src/sources/` içine). Ayrıntılar için [CONTRIBUTING.md](CONTRIBUTING.md) dosyasına bakın.

---

## Komutlar

| Komut | Açıklama |
| :--- | :--- |
| `.\.venv\Scripts\python.exe src\manage.py list` | Kurulu modülleri durum, sıklık ve son çalışma bilgisiyle listeler |
| `.\.venv\Scripts\python.exe src\manage.py catalog` | Topluluk kataloğundaki (`modules/community/`) modülleri listeler |
| `.\.venv\Scripts\python.exe src\manage.py use <id>` | Topluluk modülünü `modules/` altına kopyalayıp aktif eder |
| `.\.venv\Scripts\python.exe src\manage.py sources` | Kayıtlı kaynak eklentilerini (`src/sources/`) listeler |
| `.\.venv\Scripts\python.exe src\manage.py add "Konu"` | Yeni konu modülü `.yaml` dosyası oluşturur |
| `.\.venv\Scripts\python.exe src\manage.py enable <id>` / `disable <id>` | Modülü aktif veya pasif yapar |
| `.\.venv\Scripts\python.exe src\run.py --dry-run` | Güvenli uçtan uca test çalıştırması yapar |
| `.\.venv\Scripts\python.exe src\run.py --module <id> --force` | Yalnızca belirtilen modülü çalıştırır |
| `.\.venv\Scripts\python.exe src\run.py --skip-fetch --force` | Yeni veri çekmeden mevcut `data/raw/` verisini sentezler |
| `.\.venv\Scripts\python.exe src\run.py --test-telegram` | `.env` içindeki Telegram bot bağlantısını test eder |

---

## Entegrasyonlar

<details>
<summary><b>Telegram (Tek Yönlü Bildirim Botu)</b></summary>

1. Telegram'da `@BotFather` üzerinden `/newbot` ile bot oluşturun ve verilen token'ı `.env` dosyasındaki `TELEGRAM_BOT_TOKEN=` satırına yazın.
2. Oluşturduğunuz bota Telegram'dan `/start` gönderin.
3. Tarayıcıda `https://api.telegram.org/bot<TOKEN>/getUpdates` açarak `"chat":{"id": ...}` değerini `.env` içindeki `TELEGRAM_CHAT_ID=` satırına yazın.
4. Test edin:
   ```powershell
   .\.venv\Scripts\python.exe src\run.py --test-telegram
   ```

</details>

<details>
<summary><b>Obsidian Kasası ve Kavram Grafiği</b></summary>

1. Obsidian açılışında **"Yeni kasa oluştur"** yerine **"Bir klasörü kasa olarak belirle -> Aç"** seçeneğini kullanın.
2. Proje içindeki `brain` klasörünü seçin ve `DASHBOARD.md` dosyasını açın.
3. `Ctrl + G` ile modüllerin, haftalık raporların ve `brain/_kavramlar/` altındaki ortak temaların bağlantı grafiğini görebilirsiniz.

</details>

<details>
<summary><b>NotebookLM ve Google Drive (rclone)</b></summary>

- **NotebookLM MCP:** `npx -y @m4ykeldev/notebooklm-mcp auth` ile oturum açıp `DASHBOARD.md`, `<Modül Adı> - Ana Bilgi.md` ve `_cross_synthesis/` dosyalarını doğrudan bir deftere kaynak olarak ekleyebilirsiniz.
- **Otomatik Google Drive (`rclone`):** `rclone` kurup [setup_gdrive_rclone.ps1](scripts/setup_gdrive_rclone.ps1) çalıştırın ve [global.yaml](config/global.yaml) içinde `rclone_remote: "gdrive:NotebookLM/SecondBrain"` satırını ayarlayın. *(Ortak `rclone` OAuth istemcisi `403 rate_limit_exceeded` verirse kendi ücretsiz Google Cloud Desktop OAuth Client ID/Secret'ınızı `-ClientId` ve `-ClientSecret` ile geçebilirsiniz.)*

</details>

---

## Sorun Giderme

| Sorun | Çözüm |
| :--- | :--- |
| `agy` oturum veya kota hatası (`exit code 3`) | `agy login` ile oturumu yenileyin. Motor kaldığı adımı `state/run_YYYY-Www.json` içinde saklar; sonraki açılışta kaldığı yerden devam eder. |
| Aynı hafta tekrar çalıştırma | Haftalık kilidi (`state/last_run_week.txt`) aşmak için `--force` ekleyin. |
| `Reddit RSS` veya `Semantic Scholar` `429` uyarısı | İlgili API hız sınırı uygulamıştır; sistem çökmeden uyarı yazdırıp diğer kaynaklarla devam eder. |
| `rclone` Google Drive `403 rate_limit_exceeded` | Kendi Google Cloud Desktop OAuth anahtarınızla bağlayın (`setup_gdrive_rclone.ps1 -ClientId ... -ClientSecret ...`). |

---

[AI Modül & Kaynak Rehberi](AI_MODULE_GUIDE.md) · [Ajan Talimatları](AGENTS.md) · [Katkıda Bulunma](CONTRIBUTING.md) · [MIT Lisansı](LICENSE)
