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

Ücretli LLM API anahtarı (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`) kullanmaz. Sürekli açık arka plan servisi veya sunucu çalıştırmaz; her iş (haftalık tarama, Telegram mesajlarını kontrol etme) Windows Görev Zamanlayıcı tarafından başlatılır, bitince kapanır.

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
5. **Özetinizi bırakıp tamamen kapanır:** İşlem yaklaşık 3–5 dakikada bittiğinde `brain/DASHBOARD.md` güncellenir, Telegram'a 60 saniyelik özet kartı + tam rapor `.md` dosyası gelir ve sistem kendini kapatır (arka planda RAM tüketmez). Kartın nasıl üretildiği aşağıda, [Telegram Haftalık Kartı](#telegram-haftalık-kartı) bölümünde anlatılıyor.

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
- **Okuyucu profili (`reader_profile`):** `config/global.yaml` içinde kendinizi 1-2 cümleyle tanıtırsınız; karttaki "Sana ne" satırları buna göre yazılır.
- **Alaka puanlı girdi seçimi:** Modele giden öğeler tazelik, çoklu kaynak, inbox eşleşmesi ve odak kelimelere göre sıralanır; her kaynaktan en fazla 5 öğe öne alınır.
- **Yazar takibi (`/yazar`):** Telegram botuna bir akademisyenin adını yazarsınız; sistem onu OpenAlex'te bulur, son eserlerini özetler, Obsidian'a not olarak kaydeder ve Telegram'a gönderir.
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
    TG -. "/yazar Ad Soyad" .-> TI["src/telegram_inbox.py"]:::nodeDark
    TI --> OA["src/author_sources.py (OpenAlex)"]:::nodeDark
    OA --> AD["src/author_digest.py"]:::nodeDark
    AD --> OBS
    AD --> TG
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
│   ├── db.py                     # SQLite tekilleştirme, çoklu kaynak çarpanı, alaka sıralaması
│   ├── fetchers.py               # Dinamik kaynak orkestratörü
│   ├── inbox_processor.py        # brain/inbox/ yönlendiricisi
│   ├── synthesize.py             # Map, canlı web araması, Reduce, çapraz sentez
│   ├── telegram_card.py          # Haftalık Telegram kartını sabit düzende basar
│   ├── publishers.py             # DASHBOARD.md, rclone, Telegram (HTML, parçalama, düz metin yedeği)
│   ├── author_sources.py         # Yazar takibi: OpenAlex'te yazar ve eser arama
│   ├── telegram_inbox.py         # Yazar takibi: bota gelen mesajları okuma + istek kuyruğu
│   ├── author_digest.py          # Yazar takibi: özet, Obsidian notu, Telegram gönderimi
│   ├── run_authors.py            # Yazar takibi çalıştırıcısı
│   ├── manage.py                 # Modül ve kaynak yönetim CLI'ı
│   └── run.py                    # Ana çalıştırıcı
├── brain/                        # Doğrudan Obsidian kasası olarak açılan çıktı klasörü
│   └── yazarlar/                 # /yazar ile istenen yazar özetleri
├── scripts/                      # setup.ps1, run_weekly.ps1, install_task_scheduler.ps1,
│                                 # run_authors.ps1, install_author_listener.ps1, setup_gdrive_rclone.ps1
├── tests/                        # Birim testleri (ağ ve model çağrıları taklit edilir)
├── logs/                         # Günlükler ve deneme çıktıları (logs/dryrun_brain/)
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
2. **3 fırsat:** Her biri için *Ne* (ne oldu), *Sana ne* (size somut faydası) ve *kanıt* (kaynak linki).
3. **Okunacak makaleler:** O hafta öne çıkan, okumaya değer çalışmalar.

"Sana ne" satırları `config/global.yaml` içindeki `reader_profile` alanına göre yazılır. Bu alan boş ya da çok genel kalırsa kart da genel kalır; kendinizi 1-2 cümleyle tanıtmanız önerilir.

---

## Yazar Takibi (`/yazar`)

İlginizi çeken bir akademisyenin makalelerini toplu hâlde özetletmek için Telegram botuna şunu yazın:

```text
/yazar Ayşe Demir
```

**Nasıl çalışır?**

1. **Bot mesajınızı bilgisayar açıkken okur.** Ortada sürekli çalışan bir sunucu yok. Bunun yerine bir Windows zamanlanmış görevi, bilgisayar açıldıktan 2 dakika sonra ve bilgisayar açık kaldığı sürece 30 dakikada bir Telegram'daki bekleyen mesajlara bakar. İsteğinizi görünce "✅ Sıraya alındı" diye yanıt verir.
2. **Yazarı bulur.** Sistem kişiyi açık akademik veri tabanı **OpenAlex**'te arar. Aynı isimde birden çok kişi varsa adayları kurum ve eser sayısıyla listeler; doğru kişiyi OpenAlex kimliğiyle seçersiniz:
   ```text
   /yazar A1234567890
   ```
3. **Son eserlerini özetler** (varsayılan 20 eser; `config/global.yaml` içinde `author_max_works` ile değişir):
   - Araştırma çizgisi ve ana temalar,
   - Önce okunması önerilen 3 eser,
   - Her eser için *ne yapılmış*, *bulgu* ve *sana ne*.

   OpenAlex'te özeti olmayan eserler için tahmin yürütülmez; "(özet yok)" yazılır.
4. **Sonucu kaydeder ve gönderir.** Özet `brain/yazarlar/Ayşe Demir.md` notuna yazılır ve Telegram'a gönderilir (uzunsa birkaç mesaja bölünür, ayrıca `.md` dosyası eklenir). Google Drive eşitlemesi açıksa `yazarlar/` klasörü de Drive'a gider; böylece NotebookLM'e kaynak olarak eklenebilir.

**Bot komutları:**

| Komut | Açıklama |
| :--- | :--- |
| `/yazar Ad Soyad` | Yazarı arar, tek eşleşme varsa özetler; birden çok varsa adayları listeler |
| `/yazar A1234567890` | OpenAlex kimliğiyle doğrudan o yazarı özetler |
| `/kuyruk` | Bekleyen istekleri gösterir |
| `/yardim` | Komutların kısa açıklaması |

**Kurulum:**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_author_listener.ps1
```

Kaldırmak için: `powershell -ExecutionPolicy Bypass -File scripts\install_author_listener.ps1 -Uninstall`

Telegram'a hiç dokunmadan elle denemek için (sonuç `logs/` altına yazılır):

```powershell
.\.venv\Scripts\python.exe src\run_authors.py --dry-run --name "Ayşe Demir"
```

**Bilinen sınırlar:**

- Telegram bekleyen mesajları yaklaşık 24 saat saklar. Bilgisayar bundan uzun süre kapalı kalırsa istek kaybolabilir; o durumda komutu yeniden yazın.
- OpenAlex'teki birçok eserin özeti yoktur; bu eserler yalnızca başlık ve künyeyle listelenir.
- Aynı anda iki çalıştırma bir kilit dosyasıyla engellenir.
- `agy` kotası dolarsa istek kuyrukta bekler ve bir sonraki kontrolde tekrar denenir; 3 başarısız denemeden sonra bırakılır.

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
| `.\.venv\Scripts\python.exe src\run.py --dry-run` | Güvenli uçtan uca test çalıştırması yapar; çıktılar `logs/dryrun_brain/` altına yazılır, gerçek kasa yalnızca okunur |
| `.\.venv\Scripts\python.exe src\run.py --module <id> --force` | Yalnızca belirtilen modülü çalıştırır |
| `.\.venv\Scripts\python.exe src\run.py --skip-fetch --force` | Yeni veri çekmeden mevcut `data/raw/` verisini sentezler |
| `.\.venv\Scripts\python.exe src\run.py --test-telegram` | `.env` içindeki Telegram bot bağlantısını test eder |
| `.\.venv\Scripts\python.exe src\run_authors.py` | Telegram'daki bekleyen `/yazar` isteklerini okur ve işler (zamanlanmış görev bunu kendisi çalıştırır) |
| `.\.venv\Scripts\python.exe src\run_authors.py --dry-run --name "Ad Soyad"` | Bir yazarı Telegram'a dokunmadan dener; sonuç `logs/` altına yazılır |
| `powershell -ExecutionPolicy Bypass -File scripts\install_author_listener.ps1` | Yazar takibi zamanlanmış görevini kurar (`-Uninstall` ile kaldırır) |
| `.\.venv\Scripts\python.exe -m unittest discover -s tests` | Birim testlerini çalıştırır (internet ve kota harcamaz) |

> **Deneme modu ve kasa yolu:** `--dry-run` gerçek kasaya (`brain/`) yazmaz; kasayı yalnızca okuyup `logs/dryrun_brain/` altına kopyalar ve orada çalışır. Güvenlik için deneme kasasının yolu `logs/` altında değilse hiçbir şey silinmez ve çalıştırma durdurulur. Kasayı başka bir klasörde tutmak isterseniz `SECOND_BRAIN_DIR` ortam değişkeniyle yolunu değiştirebilirsiniz.

---

## Entegrasyonlar

<details>
<summary><b>Telegram (Haftalık Kart + Yazar Takibi Botu)</b></summary>

1. Telegram'da `@BotFather` üzerinden `/newbot` ile bot oluşturun ve verilen token'ı `.env` dosyasındaki `TELEGRAM_BOT_TOKEN=` satırına yazın.
2. Oluşturduğunuz bota Telegram'dan `/start` gönderin.
3. Tarayıcıda `https://api.telegram.org/bot<TOKEN>/getUpdates` açarak `"chat":{"id": ...}` değerini `.env` içindeki `TELEGRAM_CHAT_ID=` satırına yazın.
4. Test edin:
   ```powershell
   .\.venv\Scripts\python.exe src\run.py --test-telegram
   ```
5. *(İsteğe bağlı)* Bota komut da yazabilmek için yazar takibi görevini kurun: `powershell -ExecutionPolicy Bypass -File scripts\install_author_listener.ps1`. Bot yalnızca `.env` içindeki `TELEGRAM_CHAT_ID` sohbetinden gelen mesajları dikkate alır ve mesajlara anında değil, bir sonraki kontrolde (en geç 30 dakika) yanıt verir.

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
  (Sürücü harfi ve klasör adı bilgisayarınıza göre değişebilir; Dosya Gezgini'nde Google Drive'ın göründüğü yolu kullanın.)

  **(b) Kendi Google Cloud OAuth istemciniz.** `rclone`'un herkesin ortak kullandığı Google giriş uygulaması zaman zaman `403 rate_limit_exceeded` hatası verir; ayrıca `rclone` bu ortak istemciyi Nisan 2027'den itibaren ağır biçimde kısıtlayacağını duyurdu. Kendi istemcinizi oluşturmak için:
  1. Google Cloud Console'da bir proje açın ve **Google Drive API**'yi etkinleştirin.
  2. OAuth izin ekranını **External** yapın ve mutlaka **In production** durumuna alın. *Testing* durumunda kalırsa giriş izni 7 günde bir düşer.
  3. **Masaüstü uygulaması (Desktop app)** türünde bir OAuth Client ID ve Client Secret oluşturun.
  4. Şunu çalıştırın:
     ```powershell
     powershell -ExecutionPolicy Bypass -File scripts\setup_gdrive_rclone.ps1 -ClientId "<CLIENT_ID>" -ClientSecret "<CLIENT_SECRET>"
     ```
  5. [global.yaml](config/global.yaml) içinde `rclone_remote: "gdrive:NotebookLM/SecondBrain"` satırını ayarlayın.

- **NotebookLM'e ekleme:** NotebookLM'de **Kaynak ekle → Google Drive** ile Drive'daki klasörden dosyaları seçin (`DASHBOARD.md`, `<Modül Adı> - Ana Bilgi.md`, `yazarlar/` notları vb.). Drive'dan eklenen kaynaklar kendiliğinden güncellenmez; dosyalar değiştiğinde NotebookLM'de kaynağın yanındaki **senkronize et** düğmesine basmanız gerekir.

</details>

---

## Sorun Giderme

| Sorun | Çözüm |
| :--- | :--- |
| `agy` oturum veya kota hatası (`exit code 3`) | `agy login` ile oturumu yenileyin. Motor kaldığı adımı `state/run_YYYY-Www.json` içinde saklar; sonraki açılışta kaldığı yerden devam eder. |
| Aynı hafta tekrar çalıştırma | Haftalık kilidi (`state/last_run_week.txt`) aşmak için `--force` ekleyin. |
| `Reddit RSS` veya `Semantic Scholar` `429` uyarısı | İlgili API hız sınırı uygulamıştır; sistem çökmeden uyarı yazdırıp diğer kaynaklarla devam eder. |
| `rclone` Google Drive girişinde `Hata 403: rate_limit_exceeded` ("Bu uygulama oturum açma hız sınırına ulaştı") | Sorun sizde değil, `rclone`'un ortak Google giriş uygulamasının sınırı dolmuş. En kolayı Google Drive masaüstü uygulamasını kurup `rclone_remote` değerini Drive'ın yerel klasörüne vermek; ya da kendi Google Cloud OAuth istemcinizle bağlanmak (`setup_gdrive_rclone.ps1 -ClientId ... -ClientSecret ...`). Ayrıntılar: [Entegrasyonlar → NotebookLM ve Google Drive](#entegrasyonlar). |
| Kendi OAuth istemcinizle bağlandınız ama Drive girişi bir hafta sonra düşüyor | Google Cloud'daki OAuth izin ekranı *Testing* durumunda kalmış. **In production** durumuna alın ve `setup_gdrive_rclone.ps1` ile yeniden bağlanın. |
| NotebookLM eski içeriği gösteriyor | Drive'dan eklenen kaynaklar kendiliğinden yenilenmez; NotebookLM'de kaynağı senkronize edin. |
| `/yazar` yazdım ama yanıt gelmedi | Bot mesajları en geç 30 dakikada bir ve bilgisayar açıkken okur. Görevin kurulu olduğunu kontrol edin (`install_author_listener.ps1`). Bilgisayar 24 saatten uzun kapalı kaldıysa mesaj kaybolmuş olabilir; komutu yeniden yazın. |
| `/yazar` birden çok aday listeledi | Aynı isimde birden çok araştırmacı var. Listeden doğru kişinin kimliğini seçip `/yazar A1234567890` biçiminde yeniden yazın. |
| Telegram kartı çok genel, "Sana ne" satırları size uymuyor | `config/global.yaml` içindeki `reader_profile` alanına kendinizi ve karttan beklentinizi 1-2 cümleyle yazın. |
| `--dry-run` "deneme kasası logs/ altında değil" diye durdu | Güvenlik önlemi: deneme modunun gerçek kasayı silmesini engeller. `SECOND_BRAIN_DIR` ayarını kontrol edin. |

---

## Bu Güncelleme Nasıl Yapıldı?

Telegram kartının yeniden tasarımı, girdi seçimi, deneme modunun ayrılması ve yazar takibi bir yapay zekâ iş bölümüyle geliştirildi:

- **Claude (Anthropic)** sorunların teşhisini, tasarımı, görev tanımlarını ve denetimi yaptı.
- **Kodun tamamı DeepSeek modelleri** (DeepSeek-V4-Pro ve DeepSeek-V4.1-Flash) tarafından yazıldı. Modeller, Claude Code ajan döngüsü üzerinden DeepSeek'in Anthropic uyumlu API'siyle çalıştırıldı. İş, her biri tek bir sorumluluğu olan küçük görevlere bölündü.
- Her görevden sonra değişiklikler incelendi; kodu yazan ajanların görmediği **bağımsız kabul testleri** ve gerçek bir uçtan uca deneme çalıştırıldı.

Aynı görev iki modele de verilerek karşılaştırıldı. Flash 3-4 kat hızlıydı ve küçük işlerde Pro ile aynı sonucu verdi. Pro, birden çok modülü birleştiren bir işte iki parça arasındaki bağlantıda (arayüzde) hata yaptı; bu hata ajanın kendi testlerinde değil, bağımsız testte yakalandı. Çıkarılan ders: kodu yazan ajanın kendi testleri yetmez, bağımsız doğrulama gerekir.

Toplam model maliyeti 1 doların altında kaldı.

---

[AI Modül & Kaynak Rehberi](AI_MODULE_GUIDE.md) · [Ajan Talimatları](AGENTS.md) · [Katkıda Bulunma](CONTRIBUTING.md) · [MIT Lisansı](LICENSE)
