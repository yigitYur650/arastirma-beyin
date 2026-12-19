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
  <a href="#yazar-takibi-yazar">Yazar Takibi</a> ·
  <a href="#entegrasyonlar">Entegrasyonlar</a> ·
  <a href="AI_MODULE_GUIDE.md">AI Rehberi</a>
</p>

</div>

---

Yerel **Antigravity CLI (`agy -p`)** ve deterministik Python toplayıcılarıyla çalışan, haftada bir bilgisayar açıldığında düşük öncelikle (`BelowNormal`) tetiklenip **Obsidian kasası**, **NotebookLM kaynağı** ve **60 saniyelik Telegram özeti** üreten modüler bilgi işleme sistemi. İsterseniz Telegram botuna `/yazar Ad Soyad` yazarak belirli bir akademisyenin makalelerini de özetletebilirsiniz.

Ücretli LLM API anahtarı (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`) kullanmaz. Sunucu gerektirmez. Haftalık tarama Windows Görev Zamanlayıcı tarafından başlatılır ve bitince kapanır. Yazar takibini kurarsanız, Telegram mesajlarınızı birkaç saniyede yanıtlayabilmek için bilgisayar açıkken arka planda küçük bir dinleyici çalışır (beklerken yaklaşık 40 MB RAM, işlemci neredeyse sıfır; ayrıntılar [Yazar Takibi](#yazar-takibi-yazar) bölümünde).

---

## Nasıl Çalışır?

Sistem kurulduktan sonra sizin ayrıca bir şey başlatmanıza gerek kalmadan haftalık bir araştırma döngüsüyle çalışır:

1. **Konularınızı seçersiniz ve kendi notlarınızı bırakırsınız:** `modules/` klasöründe takip etmek istediğiniz alanları belirlersiniz (ör. AI yazılım mühendisliği, B2B SaaS, makro ekonomi). Hafta içinde karşılaştığınız PDF makaleleri, linkleri veya kısa fikir notlarını da `brain/inbox/` klasörüne atarsınız.
2. **Haftada bir otomatik uyanır:** Windows Görev Zamanlayıcı her **Pazartesi 09:00**'da motoru tetikler. Bilgisayar o saatte kapalıysa, sonrasında ilk açtığınız anda bilgisayarınızı yavaşlatmadan (`BelowNormal` öncelikle) arka planda başlar.
3. **Gürültüyü eleyip haftalık tarama yapar:** Her modül için ArXiv, OpenAlex, Semantic Scholar, Hacker News, Reddit, GitHub Trending ve özel RSS kaynaklarını tarar. Önceki haftalarda gördüğü içerikleri SQLite (`state/seen.db`) üzerinden eler. Kalan öğeleri bir **alaka puanına** göre sıralar (birden çok kaynakta geçmesi, sizin inbox notunuzla eşleşmesi, modülün odak kelimelerini içermesi, ne kadar yeni olduğu ve kaynaktaki puanı) ve her kaynaktan en fazla 5 öğeyi öne alır; böylece yalnızca akademik makaleler değil, Hacker News ve GitHub gibi pazar sinyalleri de değerlendirmeye girer. ArXiv PDF'lerinin özellikle *Limitations / Future Work* kısımlarını keser; kapalı erişimli hakemli makaleleri `.edu.tr` DOI listesine ayırır.
4. **Yerel `agy -p` ile 4 aşamalı sentez kurar:**
   - **Inbox eşleştirme:** `brain/inbox/` içine bıraktığınız notları uygun modüle bağlar ve `_processed/` altına arşivler.
   - **Haritalama & canlı web doğrulaması:** Toplanan sinyalleri ve `config/watchlist.yaml` içindeki özel takip konularınızı son 7 günün güncel web aramasıyla doğrular.
   - **Katmanlı hafıza güncellemesi:** Her modülün haftalık raporunu (`weekly/`) ve max `1.800` kelimelik `<Modül Adı> - Ana Bilgi.md` özetini günceller; güncelliğini yitiren eski tezleri `Arşiv Günlüğü` dosyasına kaydırır.
   - **Çapraz sentez ve kavram köprüleri:** Tüm modülleri yukarıdan okuyarak haftanın en güçlü 3 fırsatını çıkarır ve ortak temaları `brain/_kavramlar/` altında birbirine bağlar.
5. **Özetinizi bırakıp tamamen kapanır:** İşlem yaklaşık 3–5 dakikada bittiğinde `brain/DASHBOARD.md` güncellenir, Telegram'a 60 saniyelik özet kartı + tam rapor `.md` dosyası gelir ve haftalık motor kendini kapatır (arka planda RAM tüketmez). Kartın nasıl üretildiği aşağıda, [Telegram Haftalık Kartı](#telegram-haftalık-kartı) bölümünde anlatılıyor.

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
- **Kaynağa dayalı Telegram kartı:** Model yalnızca belirli alanları doldurur, kartı Python sabit bir düzende basar. Karttaki her link o hafta gerçekten toplanan kaynaklardan biri olmak zorundadır; değilse karttan atılır.
- **Okuyucu profili (`reader_profile`):** `config/global.yaml` içinde kendinizi 1-2 cümleyle tanıtırsınız; karttaki "Senin için" satırları buna göre yazılır.
- **Alaka puanlı girdi seçimi:** Modele giden öğeler tazelik, çoklu kaynak, inbox eşleşmesi ve odak kelimelere göre sıralanır; her kaynaktan en fazla 5 öğe öne alınır.
- **Yazar takibi (`/yazar`):** Telegram botuna bir akademisyenin adını yazarsınız; sistem onu OpenAlex'te bulur, son eserlerini özetler, Obsidian'a not olarak kaydeder ve Telegram'a gönderir. Bot sürekli dinler; isteğiniz birkaç saniyede sıraya alınır.
- **Kurulum sihirbazı (`src/setup_wizard.py`):** `scripts\setup.ps1` sonunda kendiliğinden açılır; Telegram bağlantısını, okuyucu profilini, modülleri, Google Drive klasörünü ve zamanlanmış görevleri soru-cevapla ayarlar.
- **Sağlık kontrolü (`manage.py doctor`):** Kurulumun her parçasını tek komutla kontrol eder ve her sorun için ne yapmanız gerektiğini söyler.
- **Gerçek kasaya dokunmayan deneme modu:** `--dry-run` çıktıları `logs/dryrun_brain/` altına yazılır; `brain/` yalnızca okunur.
- **Birim testleri (`tests/`):** Ağ ve model çağrıları taklit edilerek (mock) çalışan testler; internet ya da kota harcamaz.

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
    AGY --> CARD["src/telegram_card.py"]:::nodeDark
    CARD --> TG["Telegram (Özet + .md)"]:::nodeDark
    OBS --> NLM["NotebookLM / Google Drive"]:::nodeDark
    TG -. "/yazar Ad Soyad (long polling)" .-> LS["src/listen_authors.py (sürekli dinleyici)"]:::nodeDark
    LS --> TI["src/telegram_inbox.py (komut + kuyruk)"]:::nodeDark
    LS -. "Sıraya alındı" .-> TG
    TI --> RA["src/run_authors.py (kuyruğu işler)"]:::nodeDark
    RA --> OA["src/author_sources.py (OpenAlex)"]:::nodeDark
    OA --> AD["src/author_digest.py"]:::nodeDark
    AD --> OBS
    AD --> TG
    W["SecondBrainAuthorRequests (bekçi, 30 dk)"]:::nodeDark -. "çalışmıyorsa başlat" .-> LS
    W -. "bekleyenleri işle" .-> RA
    SW["scripts/setup.ps1 → src/setup_wizard.py"]:::nodeDark --> DR["src/doctor.py (sağlık kontrolü)"]:::nodeDark
```

Yazar takibinde Telegram'ı yalnızca dinleyici (`listen_authors.py`) okur. Bu bilinçli bir tercih: aynı bot için iki süreç aynı anda mesaj çekmeye çalışırsa Telegram `409 Conflict` hatası verir. Bekçi görevi bu yüzden Telegram'ı okumaz; sadece dinleyicinin ayakta olduğunu kontrol eder ve kuyrukta bekleyen istekleri işler.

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
│   ├── db.py                     # SQLite tekilleştirme, çoklu kaynak çarpanı, alaka sıralaması
│   ├── fetchers.py               # Dinamik kaynak orkestratörü
│   ├── inbox_processor.py        # brain/inbox/ yönlendiricisi
│   ├── synthesize.py             # Map, canlı web araması, Reduce, çapraz sentez
│   ├── telegram_card.py          # Haftalık Telegram kartını sabit düzende basar
│   ├── publishers.py             # DASHBOARD.md, rclone, Telegram (HTML, parçalama, düz metin yedeği)
│   ├── author_sources.py         # Yazar takibi: OpenAlex'te yazar ve eser arama
│   ├── telegram_inbox.py         # Yazar takibi: bota gelen mesajları okuma + istek kuyruğu
│   ├── author_digest.py          # Yazar takibi: özet, Obsidian notu, Telegram gönderimi
│   ├── run_authors.py            # Yazar takibi: kuyruktaki bekleyen istekleri işler
│   ├── listen_authors.py         # Yazar takibi: Telegram'ı sürekli dinleyen arka plan süreci
│   ├── setup_wizard.py           # Adım adım kurulum sihirbazı
│   ├── doctor.py                 # Sağlık kontrolü (`manage.py doctor`)
│   ├── manage.py                 # Modül ve kaynak yönetim CLI'ı
│   └── run.py                    # Ana çalıştırıcı
├── brain/                        # Doğrudan Obsidian kasası olarak açılan çıktı klasörü
│   └── yazarlar/                 # /yazar ile istenen yazar özetleri
├── scripts/                      # setup.ps1, run_weekly.ps1, install_task_scheduler.ps1,
│                                 # run_authors.ps1 (bekçi), run_listener.ps1 (dinleyiciyi elle başlatma),
│                                 # install_author_listener.ps1, setup_gdrive_rclone.ps1
├── tests/                        # Birim testleri (ağ ve model çağrıları taklit edilir)
├── logs/                         # Günlükler ve deneme çıktıları (logs/dryrun_brain/)
├── AI_MODULE_GUIDE.md            # AI modelleri için modül & kaynak yazma tarifi
└── AGENTS.md                     # Kodlama ajanları için repo kuralları
```

---

## Kurulum

**Gereksinimler:** Windows 10/11, Python 3.11+ (*Add Python to PATH* işaretli), yerel Antigravity CLI (`agy`).

**Elle yapmanız gereken yalnızca iki şey var:**

- **`agy login`:** Antigravity CLI'ya Google hesabınızla giriş yapmak (Google AI Pro aboneliği olan hesap). Tarayıcıda açılan Google girişini sizin onaylamanız gerekir.
- **BotFather'da bot oluşturmak:** Telegram'da `@BotFather`'a `/newbot` yazıp botunuza ad verirsiniz; BotFather size bir token verir. Sihirbaz bu adımları ekranda da gösterir.

Geri kalan her şeyi kurulum sihirbazı soru-cevapla yapar.

1. **Depoyu klonlayın** (veya sağ üstten **Use this template** ile kopyalayın):
   ```powershell
   git clone https://github.com/yigitYur650/arastirma-beyin.git
   cd arastirma-beyin
   ```

2. **Kurulumu tek komutla başlatın:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
   ```
   Bu komut Python'u bulur, `.venv` sanal ortamını oluşturur, bağımlılıkları yükler, `.env` dosyasını hazırlar ve ardından **kurulum sihirbazını** (`src\setup_wizard.py`) açar. Sihirbazı açmadan yalnızca kurulumu yapmak isterseniz sonuna `-SkipWizard` ekleyin.

   **Sihirbazın adımları (7 adım):**

   1. **agy oturumu:** `agy`'nin kurulu ve oturumunun açık olduğunu kontrol eder. Açık değilse başka bir PowerShell penceresinde `agy login` yapmanızı bekler.
   2. **Telegram botu:** BotFather'dan aldığınız token'ı yapıştırırsınız. Token yazarken ekranda görünmez; sihirbaz Telegram'a sorarak token'ın doğru olduğunu kontrol eder. Sonra sizden bota `/start` yazmanızı ister, sohbetinizi kendisi bulur ve "Bu sohbet sen misin?" diye onaylatır. Onaylayınca token ve chat ID `.env` dosyasına yazılır ve Telegram'a bir bağlantı mesajı gelir. (Tarayıcıda adres açıp chat ID aramanıza gerek kalmaz.)
   3. **Okuyucu profili:** Kendinizi 1-2 cümleyle tanıtırsınız; `config/global.yaml` içindeki `reader_profile` alanına yazılır.
   4. **Modüller:** Kurulu ve topluluk kataloğundaki modüller numaralı listelenir; açık kalmasını istediklerinizin numaralarını yazarsınız.
   5. **Google Drive / NotebookLM:** Google Drive masaüstü uygulaması bulunursa NotebookLM klasörü (ör. `G:/Drive'ım/NotebookLM/SecondBrain`) `rclone_remote` olarak ayarlanır. Bulunamazsa seçenekler anlatılır.
   6. **Zamanlanmış görevler:** Haftalık motor görevini ve Telegram dinleyicisi görevlerini kurmak isteyip istemediğinizi sorar.
   7. **Son kontrol:** Sağlık kontrolünü ([`doctor`](#sağlık-kontrolü-doctor)) çalıştırır. Hata yoksa isteğe bağlı bir deneme çalıştırması (`--dry-run`) önerir.

   Her adım tekrar çalıştırılabilir: bir ayar zaten yapılmışsa sihirbaz bunu söyler ve değiştirmek isteyip istemediğinizi sorar; istemezseniz adımı atlar. Sihirbazı istediğiniz zaman yeniden açabilirsiniz:
   ```powershell
   .\.venv\Scripts\python.exe src\setup_wizard.py
   ```
   Hiçbir şey sormadan yalnızca mevcut durumu raporlamak için: `.\.venv\Scripts\python.exe src\setup_wizard.py --non-interactive`

Aşağıdaki 3-7. adımları **sihirbaz zaten yapar**; sihirbazı atladıysanız ya da elle yapmak isterseniz:

3. **Antigravity CLI oturumunu doğrulayın:**
   ```powershell
   agy login
   agy usage
   ```

4. **İlk test ve tam çalıştırma:**
   ```powershell
   # Güvenli deneme (ilk 2 modül, kaynak başı 3 öğe, git/Telegram/rclone kapalı;
   # çıktılar gerçek kasaya değil logs/dryrun_brain/ altına yazılır)
   .\.venv\Scripts\python.exe src\run.py --dry-run

   # Tüm aktif modüllerle tam çalıştırma
   .\.venv\Scripts\python.exe src\run.py --force
   ```

5. **Haftalık otomatik zamanlamayı kurun (her Pazartesi 09:00 + PC kapalıysa ilk açılışta):**
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\install_task_scheduler.ps1
   ```
   Kaldırmak için: `powershell -ExecutionPolicy Bypass -File scripts\install_task_scheduler.ps1 -Uninstall`

6. **Kendinizi tanıtın:** `config/global.yaml` içindeki `reader_profile` alanına kim olduğunuzu ve karttan ne beklediğinizi 1-2 cümleyle yazın. Örnek:
   ```yaml
   reader_profile: |
     Okuyucu: yazılım alanında çalışan bir öğrenci. Freelance iş ve küçük SaaS ürünleriyle gelir elde etmek istiyor. Jargonu sevmez; terim gerekiyorsa kısa açıklamalı yazılmalı.
   ```

7. **(İsteğe bağlı) Yazar takibini kurun:** Ayrıntılar [Yazar Takibi](#yazar-takibi-yazar) bölümünde.
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\install_author_listener.ps1
   ```

8. **(İsteğe bağlı) Testleri çalıştırın:**
   ```powershell
   .\.venv\Scripts\python.exe -m unittest discover -s tests
   ```
   Testler internete çıkmaz ve model kotası harcamaz; ağ ve model çağrıları taklit edilir.

### Sağlık Kontrolü (`doctor`)

Bir şey çalışmıyorsa ya da kurulumun tamam olup olmadığını görmek istiyorsanız:

```powershell
.\.venv\Scripts\python.exe src\manage.py doctor
```

İnternete çıkan kontrolleri atlamak için sonuna `--offline` ekleyin. Kontrol edilenler:

- Python sürümü (3.11 veya üstü), `.venv` sanal ortamı ve `requirements.txt` bağımlılıkları
- Antigravity CLI (`agy`) kurulu mu, oturum açık mı
- `.env` içinde Telegram token'ı ve chat ID var mı; token Telegram'da geçerli mi
- `config/global.yaml` okunuyor mu, `reader_profile` doldurulmuş mu
- En az bir aktif modül var mı, her aktif modülde en az bir açık veri kaynağı var mı
- Temel veri kaynaklarına (ArXiv, OpenAlex, Hacker News) erişilebiliyor mu
- `brain/` kasa klasörüne yazılabiliyor mu
- Zamanlanmış görevler (`SecondBrainWeeklyMotor`, `SecondBrainAuthorListener`, `SecondBrainAuthorRequests`) kurulu ve etkin mi
- Telegram dinleyicisi şu an çalışıyor mu
- Google Drive / `rclone` hedefi (`rclone_remote`) tanımlı ve erişilebilir mi

Her satır tamam, uyarı ya da hata olarak işaretlenir; sorun varsa altında ne yapmanız gerektiğini söyleyen bir ipucu yazar. En az bir hata varsa komut `1` çıkış koduyla biter (betiklerde ya da otomasyonda bunu kullanabilirsiniz); yalnızca uyarı varsa `0` döner.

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

## Telegram Haftalık Kartı

Haftalık Telegram mesajı baştan tasarlandı. Eski sürümde gözlenen sorunlar ve çözümleri:

| Eski sorun | Yeni hâli |
| :--- | :--- |
| Biçimlendirme işaretleri (`**yıldızlar**`) mesajda çıplak görünüyordu. | Mesaj Telegram'ın HTML biçimiyle gönderiliyor. Biçim hatası olursa aynı mesaj düz metin olarak tekrar deneniyor. |
| Kartı model serbest metin olarak yazıyordu; jargon ve kaynakta olmayan genellemeler çıkıyordu (ör. bir devre şeması karşılaştırma testi "yazılım ekonomisi bulgusu" diye sunulmuştu). | Model yalnızca belirli alanları (başlık, açıklama, link vb.) dolduruyor; kartı Python (`src/telegram_card.py`) her hafta aynı düzende basıyor. |
| Kartta kaynağı olmayan linkler olabiliyordu. | Karttaki her link, o hafta gerçekten toplanan kaynaklarda geçmek zorunda; geçmiyorsa atılıyor. Buna "kaynağa dayandırma" (grounding) deniyor. |
| Aşamalar arasında metin karakter sayısından kesildiği için cümleler yarıda kalıyordu. | Uzun metinler cümle sonunda kısaltılıyor. "ör.", "Prof.", "M." gibi kısaltmalar cümle sonu sayılmıyor. |
| Modele yalnızca ilk 18 öğe gidiyordu ve bunlar hep akademik kaynaklardı. | Öğeler alaka puanına göre sıralanıyor ve her kaynaktan en fazla 5 öğe öne alınıyor (`src/db.py`). |
| Uzun mesajlar Telegram sınırına takılabiliyordu. | Mesaj 4096 karakteri aşarsa düzgün parçalara bölünüyor (`src/publishers.py`). |

**Kartın bölümleri:**

1. **Bu hafta ne oldu:** Her modülden en çok 2 madde.
2. **3 fırsat:** Her biri için *Ne* (ne oldu), *Senin için* (size somut faydası) ve *kanıt* (kaynak linki).
3. **Okunacak makaleler:** O hafta öne çıkan, okumaya değer çalışmalar.

"Senin için" satırları `config/global.yaml` içindeki `reader_profile` alanına göre yazılır. Bu alan boş ya da çok genel kalırsa kart da genel kalır; kendinizi 1-2 cümleyle tanıtmanız önerilir.

---

## Yazar Takibi (`/yazar`)

İlginizi çeken bir akademisyenin makalelerini toplu hâlde özetletmek için Telegram botuna şunu yazın:

```text
/yazar Ayşe Demir
```

**Nasıl çalışır?**

1. **Bot mesajınızı bilgisayar açıkken hemen okur.** Ortada bir sunucu yok; mesajları sizin bilgisayarınızdaki küçük bir dinleyici (`src/listen_authors.py`) okur. Dinleyici Windows'ta oturum açtığınızda kendiliğinden başlar ve Telegram'a "uzun bekleme" (*long polling*) ile bağlı kalır: Telegram'a "yeni mesaj gelince haber ver" diye sorar ve cevabı bekler, böylece sürekli sorup durmadan mesajı anında alır. Birkaç saniye içinde "✅ Sıraya alındı" yanıtı gelir; özet birkaç dakika içinde hazır olur.
2. **Yazarı bulur.** Sistem kişiyi açık akademik veri tabanı **OpenAlex**'te arar. Aynı isimde birden çok kişi varsa adayları kurum ve eser sayısıyla listeler; doğru kişiyi OpenAlex kimliğiyle seçersiniz:
   ```text
   /yazar A1234567890
   ```
3. **Son eserlerini özetler** (varsayılan 20 eser; `config/global.yaml` içinde `author_max_works` ile değişir):
   - Araştırma çizgisi ve ana temalar,
   - Önce okunması önerilen 3 eser,
   - Her eser için *ne yapılmış*, *bulgu* ve *senin için*.

   OpenAlex'te özeti olmayan eserler için tahmin yürütülmez; "(özet yok)" yazılır.
4. **Sonucu kaydeder ve gönderir.** Özet `brain/yazarlar/Ayşe Demir.md` notuna yazılır ve Telegram'a gönderilir (uzunsa birkaç mesaja bölünür, ayrıca `.md` dosyası eklenir). Google Drive eşitlemesi açıksa `yazarlar/` klasörü de Drive'a gider; böylece NotebookLM'e kaynak olarak eklenebilir.

**Bot komutları:**

| Komut | Açıklama |
| :--- | :--- |
| `/yazar Ad Soyad` | Yazarı arar, tek eşleşme varsa özetler; birden çok varsa adayları listeler |
| `/yazar A1234567890` | OpenAlex kimliğiyle doğrudan o yazarı özetler |
| `/kuyruk` | Bekleyen istekleri gösterir |
| `/durum` | Dinleyicinin ne zamandan beri çalıştığını, bekleyen istek sayısını ve son işlenen ismi gösterir |
| `/yardim` | Komutların kısa açıklaması |

**Kurulum:**

Kurulum sihirbazı bu adımı sorar. Elle kurmak için:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_author_listener.ps1
```

Bu komut iki zamanlanmış görev kurar ve dinleyiciyi hemen başlatır:

| Görev | Ne yapar? |
| :--- | :--- |
| `SecondBrainAuthorListener` | Asıl dinleyici. Oturum açıldıktan 1 dakika sonra başlar ve bilgisayar açık kaldığı sürece çalışır. Çökerse Windows onu 1 dakika içinde yeniden başlatır. |
| `SecondBrainAuthorRequests` | Bekçi. Oturum açıldıktan 2 dakika sonra ve sonra her 30 dakikada bir çalışır: dinleyici çalışmıyorsa başlatır, kuyrukta bekleyen istek varsa işler. Telegram'ı kendisi okumaz. |

Neden tek okuyucu? Telegram aynı bot için iki süreç aynı anda mesaj çekerse `409 Conflict` hatası verir. Bu yüzden mesajları yalnızca dinleyici okur; bekçi sadece onu ayakta tutar.

**Bilgisayarınızdan ne kadar yer?** Beklerken yaklaşık 40 MB RAM, işlemci neredeyse %0 (zamanının çoğunu Telegram'ın cevabını bekleyerek geçirir) ve günde birkaç MB internet. Düşük öncelikte çalıştığı için diğer programlarınızı yavaşlatmaz. Özet hazırlanırken kısa süreliğine `agy` çalışır.

Kaldırmak için (iki görevi de kaldırır): `powershell -ExecutionPolicy Bypass -File scripts\install_author_listener.ps1 -Uninstall`

Telegram'a hiç dokunmadan elle denemek için (sonuç `logs/` altına yazılır):

```powershell
.\.venv\Scripts\python.exe src\run_authors.py --dry-run --name "Ayşe Demir"
```

**Bilinen sınırlar:**

- Bilgisayar kapalıyken (ya da oturum açık değilken) bot çalışmaz. Bu sürede yazdığınız mesajlar Telegram'da bekler ve bilgisayarı açınca işlenir; ancak Telegram bekleyen mesajları yaklaşık 24 saat saklar. Bilgisayar bundan uzun süre kapalı kalırsa istek kaybolabilir; o durumda komutu yeniden yazın.
- OpenAlex'teki birçok eserin özeti yoktur; bu eserler yalnızca başlık ve künyeyle listelenir.
- Aynı anda iki çalıştırma bir kilit dosyasıyla engellenir.
- `agy` kotası dolarsa size bir kez haber verilir, istek kuyrukta bekler ve yaklaşık 30 dakika sonra tekrar denenir; 3 başarısız denemeden sonra bırakılır.

---

## Komutlar

| Komut | Açıklama |
| :--- | :--- |
| `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1` | Sanal ortamı ve bağımlılıkları kurar, ardından kurulum sihirbazını açar (`-SkipWizard` ile sihirbazı atlar) |
| `.\.venv\Scripts\python.exe src\setup_wizard.py` | Kurulum sihirbazını yeniden açar (`--non-interactive`: hiçbir şey sormadan durum raporu yazar) |
| `.\.venv\Scripts\python.exe src\manage.py doctor` | Sağlık kontrolü yapar; hata varsa çıkış kodu 1 olur (`--offline`: ağ kontrollerini atlar) |
| `.\.venv\Scripts\python.exe src\manage.py list` | Kurulu modülleri durum, sıklık ve son çalışma bilgisiyle listeler |
| `.\.venv\Scripts\python.exe src\manage.py catalog` | Topluluk kataloğundaki (`modules/community/`) modülleri listeler |
| `.\.venv\Scripts\python.exe src\manage.py use <id>` | Topluluk modülünü `modules/` altına kopyalayıp aktif eder |
| `.\.venv\Scripts\python.exe src\manage.py sources` | Kayıtlı kaynak eklentilerini (`src/sources/`) listeler |
| `.\.venv\Scripts\python.exe src\manage.py add "Konu"` | Yeni konu modülü `.yaml` dosyası oluşturur |
| `.\.venv\Scripts\python.exe src\manage.py enable <id>` / `disable <id>` | Modülü aktif veya pasif yapar |
| `.\.venv\Scripts\python.exe src\run.py --dry-run` | Güvenli uçtan uca test çalıştırması yapar; çıktılar `logs/dryrun_brain/` altına yazılır, gerçek kasa yalnızca okunur |
| `.\.venv\Scripts\python.exe src\run.py --module <id> --force` | Yalnızca belirtilen modülü çalıştırır |
| `.\.venv\Scripts\python.exe src\run.py --skip-fetch --force` | Yeni veri çekmeden mevcut `data/raw/` verisini sentezler |
| `.\.venv\Scripts\python.exe src\run.py --test-telegram` | `.env` içindeki Telegram bot bağlantısını test eder |
| `.\.venv\Scripts\python.exe src\listen_authors.py` | Telegram dinleyicisini elle başlatır (normalde zamanlanmış görev başlatır; zaten çalışıyorsa ikinci kopya açılmaz; `--once`: tek tur bakıp çıkar) |
| `.\.venv\Scripts\python.exe src\run_authors.py` | Kuyrukta bekleyen `/yazar` isteklerini işler; Telegram'ı okumaz (bekçi görevi bunu kendisi çalıştırır) |
| `.\.venv\Scripts\python.exe src\run_authors.py --poll-once` | Telegram'dan bir kez mesaj çekip işler; yalnızca dinleyici çalışmıyorken kullanın |
| `.\.venv\Scripts\python.exe src\run_authors.py --dry-run --name "Ad Soyad"` | Bir yazarı Telegram'a dokunmadan dener; sonuç `logs/` altına yazılır |
| `powershell -ExecutionPolicy Bypass -File scripts\install_author_listener.ps1` | Yazar takibinin iki zamanlanmış görevini (dinleyici + bekçi) kurar ve dinleyiciyi başlatır (`-Uninstall` ile kaldırır) |
| `.\.venv\Scripts\python.exe -m unittest discover -s tests` | Birim testlerini çalıştırır (internet ve kota harcamaz) |

> **Deneme modu ve kasa yolu:** `--dry-run` gerçek kasaya (`brain/`) yazmaz; kasayı yalnızca okuyup `logs/dryrun_brain/` altına kopyalar ve orada çalışır. Güvenlik için deneme kasasının yolu `logs/` altında değilse hiçbir şey silinmez ve çalıştırma durdurulur. Kasayı başka bir klasörde tutmak isterseniz `SECOND_BRAIN_DIR` ortam değişkeniyle yolunu değiştirebilirsiniz.

---

## Entegrasyonlar

<details>
<summary><b>Telegram (Haftalık Kart + Yazar Takibi Botu)</b></summary>

**Kolay yol: kurulum sihirbazı.** Telegram'da `@BotFather`'a `/newbot` yazıp bot oluşturun, sonra sihirbazı açın (`.\.venv\Scripts\python.exe src\setup_wizard.py`). Sihirbaz token'ı sorar (ekranda görünmez) ve doğrular, bota `/start` yazmanızı ister, chat ID'nizi kendisi bulup onaylatır ve ikisini `.env` dosyasına yazar.

**Sihirbaz bunu yapar; elle yapmak isterseniz:**

1. Telegram'da `@BotFather` üzerinden `/newbot` ile bot oluşturun ve verilen token'ı `.env` dosyasındaki `TELEGRAM_BOT_TOKEN=` satırına yazın.
2. Oluşturduğunuz bota Telegram'dan `/start` gönderin.
3. Tarayıcıda `https://api.telegram.org/bot<TOKEN>/getUpdates` açarak `"chat":{"id": ...}` değerini `.env` içindeki `TELEGRAM_CHAT_ID=` satırına yazın. (Dinleyici zaten çalışıyorsa bu adres boş dönebilir ya da hata verebilir; çünkü mesajları dinleyici okur. Bu durumda sihirbazı kullanın.)
4. Test edin:
   ```powershell
   .\.venv\Scripts\python.exe src\run.py --test-telegram
   ```

*(İsteğe bağlı)* Bota komut da yazabilmek için yazar takibi görevlerini kurun: `powershell -ExecutionPolicy Bypass -File scripts\install_author_listener.ps1`. Bot yalnızca `.env` içindeki `TELEGRAM_CHAT_ID` sohbetinden gelen mesajları dikkate alır ve bilgisayar açıkken birkaç saniye içinde yanıt verir.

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
- **Otomatik Google Drive (`rclone`):** Sistem her çalışmada kasadaki dosyaları `rclone` ile `config/global.yaml` içindeki `rclone_remote` hedefine kopyalar. Bu hedefi iki yoldan kurabilirsiniz:

  **(a) Önerilen: Google Drive masaüstü uygulaması.** Google girişi Drive uygulamasında yapılır, `rclone` yalnızca yerel bir klasöre kopyalar; ayrıca bir Google izin (OAuth) ayarı gerekmez.
  ```powershell
  winget install Google.GoogleDrive
  ```
  Drive uygulamasında oturum açın, sonra [global.yaml](config/global.yaml) içinde hedefi Drive'ın bilgisayardaki klasörüne verin:
  ```yaml
  rclone_remote: "G:/Drive'ım/NotebookLM/SecondBrain"
  ```
  (Sürücü harfi ve klasör adı bilgisayarınıza göre değişebilir; Dosya Gezgini'nde Google Drive'ın göründüğü yolu kullanın. Kurulum sihirbazı Drive'ı bulursa bu yolu kendisi ayarlar.)

  Drive uygulamasının sanal diskine (`G:`) kopyalarken eskiden dosyaların sonuna boş (sıfır) baytlar ekleniyor ve `rclone` "corrupted on transfer: sizes differ" hatası veriyordu. Sistem artık bunu önleyen ayarlarla kopyalıyor (`--local-no-preallocate`, `--local-no-sparse`); sizin bir şey yapmanız gerekmez.

  **(b) Kendi Google Cloud OAuth istemciniz.** `rclone`'un herkesin ortak kullandığı Google giriş uygulaması zaman zaman `403 rate_limit_exceeded` hatası verir; ayrıca `rclone` bu ortak istemciyi Nisan 2027'den itibaren ağır biçimde kısıtlayacağını duyurdu. Kendi istemcinizi oluşturmak için:
  1. Google Cloud Console'da bir proje açın ve **Google Drive API**'yi etkinleştirin.
  2. OAuth izin ekranını **External** yapın ve mutlaka **In production** durumuna alın. *Testing* durumunda kalırsa giriş izni 7 günde bir düşer.
  3. **Masaüstü uygulaması (Desktop app)** türünde bir OAuth Client ID ve Client Secret oluşturun.
  4. Şunu çalıştırın:
     ```powershell
     powershell -ExecutionPolicy Bypass -File scripts\setup_gdrive_rclone.ps1 -ClientId "<CLIENT_ID>" -ClientSecret "<CLIENT_SECRET>"
     ```
  5. [global.yaml](config/global.yaml) içinde `rclone_remote: "gdrive:NotebookLM/SecondBrain"` satırını ayarlayın.

- **NotebookLM'e ekleme:** NotebookLM'de **Kaynak ekle → Google Drive** ile Drive'daki dosyaları seçin. Drive seçicisinde klasörün tamamı seçilemiyor; dosyaları tek tek seçmeniz gerekiyor.
  - **Önerilen kaynaklar:** her modülün `<Modül Adı> - Ana Bilgi.md` dosyası, haftalık çapraz sentez dosyası (`_cross_synthesis/`) ve `yazarlar/` altındaki yazar notları.
  - **Gerek olmayanlar:** `DASHBOARD.md` ve `_kavramlar/` notları çoğunlukla diğer notlara bağlantı listesidir; NotebookLM'e yeni bilgi katmazlar.
  - **İpucu:** Seçicideki arama kutusuna `Ana Bilgi` yazarsanız tüm modüllerin ana bilgi dosyaları bir arada listelenir ve hepsini birlikte seçebilirsiniz.
  - Drive'dan eklenen kaynaklar kendiliğinden güncellenmez; dosyalar değiştiğinde NotebookLM'de kaynağın yanındaki **senkronize et** düğmesine basmanız gerekir.

</details>

---

## Sorun Giderme

> **Önce `doctor` çalıştırın:** `.\.venv\Scripts\python.exe src\manage.py doctor` kurulumun her parçasını kontrol eder ve sorunlu satırın altına ne yapmanız gerektiğini yazar. Sorunların çoğu bu çıktıdan anlaşılır. Ayrıntılar: [Sağlık Kontrolü](#sağlık-kontrolü-doctor).

| Sorun | Çözüm |
| :--- | :--- |
| `agy` oturum veya kota hatası (`exit code 3`) | `agy login` ile oturumu yenileyin. Motor kaldığı adımı `state/run_YYYY-Www.json` içinde saklar; sonraki açılışta kaldığı yerden devam eder. |
| Aynı hafta tekrar çalıştırma | Haftalık kilidi (`state/last_run_week.txt`) aşmak için `--force` ekleyin. |
| `Reddit RSS` veya `Semantic Scholar` `429` uyarısı | İlgili API hız sınırı uygulamıştır; sistem çökmeden uyarı yazdırıp diğer kaynaklarla devam eder. |
| `rclone` Google Drive girişinde `Hata 403: rate_limit_exceeded` ("Bu uygulama oturum açma hız sınırına ulaştı") | Sorun sizde değil, `rclone`'un ortak Google giriş uygulamasının sınırı dolmuş. En kolayı Google Drive masaüstü uygulamasını kurup `rclone_remote` değerini Drive'ın yerel klasörüne vermek; ya da kendi Google Cloud OAuth istemcinizle bağlanmak (`setup_gdrive_rclone.ps1 -ClientId ... -ClientSecret ...`). Ayrıntılar: [Entegrasyonlar → NotebookLM ve Google Drive](#entegrasyonlar). |
| Kendi OAuth istemcinizle bağlandınız ama Drive girişi bir hafta sonra düşüyor | Google Cloud'daki OAuth izin ekranı *Testing* durumunda kalmış. **In production** durumuna alın ve `setup_gdrive_rclone.ps1` ile yeniden bağlanın. |
| NotebookLM eski içeriği gösteriyor | Drive'dan eklenen kaynaklar kendiliğinden yenilenmez; NotebookLM'de kaynağı senkronize edin. |
| `rclone` Google Drive klasörüne (`G:`) kopyalarken "corrupted on transfer: sizes differ" hatası | Drive uygulamasının sanal diski dosyaların sonuna boş bayt ekliyordu. Güncel sürüm `--local-no-preallocate` ve `--local-no-sparse` ayarlarıyla kopyalar; şablonun son hâlini aldığınızdan emin olun. |
| `/yazar` yazdım ama yanıt gelmedi | Bot normalde birkaç saniyede "Sıraya alındı" der. Gelmediyse dinleyici çalışmıyor olabilir: `doctor` çalıştırıp "Telegram dinleyicisi" ve "Zamanlanmış görevler" satırlarına bakın; görevler yoksa `install_author_listener.ps1` ile kurun. Bekçi görevi dinleyiciyi en geç 30 dakika içinde kendisi de yeniden başlatır. Bilgisayar 24 saatten uzun kapalı kaldıysa mesaj kaybolmuş olabilir; komutu yeniden yazın. |
| Bot "Sıraya alındı" dedi ama özet gelmedi | Bota `/durum` ya da `/kuyruk` yazarak isteğin beklediğini görün. `agy` kotası dolmuşsa istek kuyrukta bekler ve sonra tekrar denenir. Günlükler: `logs/listener_YYYY-MM-DD.log`. |
| `/yazar` birden çok aday listeledi | Aynı isimde birden çok araştırmacı var. Listeden doğru kişinin kimliğini seçip `/yazar A1234567890` biçiminde yeniden yazın. |
| Telegram kartı çok genel, "Senin için" satırları size uymuyor | `config/global.yaml` içindeki `reader_profile` alanına kendinizi ve karttan beklentinizi 1-2 cümleyle yazın. |
| `--dry-run` "deneme kasası logs/ altında değil" diye durdu | Güvenlik önlemi: deneme modunun gerçek kasayı silmesini engeller. `SECOND_BRAIN_DIR` ayarını kontrol edin. |

---

## Bu Güncelleme Nasıl Yapıldı?

Telegram kartının yeniden tasarımı, girdi seçimi, deneme modunun ayrılması ve yazar takibi bir yapay zekâ iş bölümüyle geliştirildi:

- **Claude (Anthropic)** sorunların teşhisini, tasarımı, görev tanımlarını ve denetimi yaptı.
- **Kodun tamamı DeepSeek modelleri** (DeepSeek-V4-Pro ve DeepSeek-V4.1-Flash) tarafından yazıldı. Modeller, Claude Code ajan döngüsü üzerinden DeepSeek'in Anthropic uyumlu API'siyle çalıştırıldı. İş, her biri tek bir sorumluluğu olan küçük görevlere bölündü.
- Her görevden sonra değişiklikler incelendi; kodu yazan ajanların görmediği **bağımsız kabul testleri** ve gerçek bir uçtan uca deneme çalıştırıldı.

Aynı görev iki modele de verilerek karşılaştırıldı. Flash 3-4 kat hızlıydı ve küçük işlerde Pro ile aynı sonucu verdi. Pro, birden çok modülü birleştiren bir işte iki parça arasındaki bağlantıda (arayüzde) hata yaptı; bu hata ajanın kendi testlerinde değil, bağımsız testte yakalandı. Çıkarılan ders: kodu yazan ajanın kendi testleri yetmez, bağımsız doğrulama gerekir.

Sonraki turda (sürekli dinleyici, kurulum sihirbazı ve sağlık kontrolü) gerçek çalıştırma sırasında ilginç bir hata yakalandı: birim testlerinin hepsi geçtiği hâlde program gerçek modda hiç başlamıyordu; sebep, iç içe bir yere taşınan bir `import` satırıydı. Testler bu yolu taklit ettiği için hatayı görmemişti. Bundan sonra her değişiklikten sonra statik analiz (`pyflakes`) ve kısa bir gerçek çalıştırma yapıldı; birim testi sayısı 202'ye çıktı.

Toplam model maliyeti yaklaşık 1-2 dolar.

---

[AI Modül & Kaynak Rehberi](AI_MODULE_GUIDE.md) · [Ajan Talimatları](AGENTS.md) · [Katkıda Bulunma](CONTRIBUTING.md) · [MIT Lisansı](LICENSE)
