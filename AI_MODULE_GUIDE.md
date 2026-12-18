# AI Modelleri İçin Modül Oluşturma Tarifi (`AI_MODULE_GUIDE.md`)

> **Hedef Kitle:** Antigravity, Claude, ChatGPT, Gemini, Cursor, Codex veya herhangi bir LLM.
> Bu doküman, bu projeye sıfır kod değişikliğiyle yeni bir konu modülü (`.yaml`) eklemek için uyulması gereken kesin şemayı, kaynak seçim kurallarını, prompt şablonunu ve doğrulama adımlarını tanımlar.

---

## 1. Sistem Nasıl Çalışır? (Tak-Çıkar Mimari)

- `src/utils.py` (`load_all_modules`) her çalıştırmada `modules/*.yaml` dosyalarını otomatik keşfeder.
- Dosya adı **`_` ile başlayan** YAML'lar (`modules/_template.yaml`) şablon kabul edilir ve **yüklenmez**.
- Pasife alınan veya rafa kaldırılan modüller `modules/_archived/` altına taşınabilir (veya `enabled: false` yapılır).
- Yeni bir konu eklemek için **Python kodu değiştirilmez**; yalnızca `modules/<modul-id>.yaml` dosyası oluşturulur. Motor ilk çalıştırmada `brain/<modul-id>/` klasör yapısını (`<Modül Adı> - Ana Bilgi.md`, `<Modül Adı> - Arşiv Günlüğü.md`, `theses.json`, `weekly/`) ve `brain/_kavramlar/` bağlantılarını otomatik kurar.

---

## 2. Kesin YAML Şema Sözleşmesi

Her modül dosyası `modules/<id>.yaml` konumunda ve **UTF-8** kodlamayla aşağıdaki alanları içermelidir:

| Alan | Tip | Zorunlu | Kurallar ve Kısıtlar |
| :--- | :--- | :---: | :--- |
| `id` | `string` | Evet | Dosya adıyla (`.yaml` hariç) **birebir aynı** olmalı. Küçük harf ASCII `a-z`, `0-9`, `-` (`kebab-case`). Başında `_` olmamalı. |
| `name` | `string` | Evet | Kullanıcıya ve `brain/DASHBOARD.md`'ye görünen insan dostu ad. |
| `enabled` | `boolean` | Evet | `true` veya `false`. |
| `cadence` | `string` | Evet | Yalnızca `"weekly"` veya `"biweekly"`. Derin akademik/makro konular için `"biweekly"` önerilir. |
| `max_web_queries` | `integer` | Evet | Modül başına haftalık canlı web araması tavanı (`1`–`5`). Tüm aktif `weekly` modüllerin toplamı `config/global.yaml` içindeki `max_weekly_web_queries` (varsayılan `12`) değerini aşmamalıdır. |
| `focus_keywords` | `list[str]` | Evet | 8–20 arası küçük harf anahtar kelime. HN/Reddit/GitHub/Extra RSS öğeleri bunlardan **en az 1 eşleşme** alırsa geçirilir. |
| `exclude_keywords` | `list[str]` | Evet | İstenmeyen gürültüyü (`crypto`, `airdrop`, `nft`, `forex` vb.) doğrudan eleyen yasaklı kelimeler listesi. |
| `sources` | `object` | Evet | Aşağıdaki 8 kaynağın tamamını içermelidir (`enabled: true/false`). |
| `synthesis_lens` | `string` | Evet | Çok satırlı (`|`) Türkçe analiz talimatı. LLM'in Map + Reduce aşamalarında neyi kırılma, neyi ürün fırsatı sayacağını belirler. |

### `sources` Alt Nesneleri

```yaml
sources:
  arxiv:
    enabled: true|false
    categories: ["cs.AI", "cs.SE"]   # Gerçek ArXiv kategori kodları
    query: "boolean AND/OR araması"
    days_back: 21
  openalex:
    enabled: true|false
    queries: ["sorgu 1", "sorgu 2"]
    days_back: 60
  semantic_scholar:
    enabled: true|false
    queries: ["sorgu 1"]
    days_back: 60
  hn:
    enabled: true|false
    queries: ["sorgu 1", "sorgu 2"]
    min_points: 15
    days_back: 7
  reddit_rss:
    enabled: true|false
    subreddits: ["SubredditAdi"]     # Başında "r/" OLMAYACAK
  github_trending:
    enabled: true|false
    languages: ["python", "typescript"]
  yc_rfs:
    enabled: true|false
  extra_rss:
    enabled: true|false
    urls: ["https://.../feed.xml"]
```

---

## 3. AI Modelleri İçin Altın Tasarım Kuralları

### Kural 1: Alan Türüne Göre Doğru Kaynağı Seç
Her konu için tüm kaynakları körü körüne `true` yapma; yüksek sinyal/gürültü oranı için seçici ol:

- **Yazılım / AI / Derin Teknoloji:** `arxiv` + `openalex` + `hn` + `github_trending` + niş `reddit_rss` (`LocalLLaMA`, `MachineLearning`, `ClaudeAI`).
- **B2B SaaS / Girişimcilik / İş Modelleri:** `arxiv` genellikle `false`; `hn` + `reddit_rss` (`SaaS`, `startups`) + `yc_rfs: true` + `openalex` (işletme/ekonomi sorguları).
- **Akademik / Makro Ekonomi / Regülasyon / Biyoteknoloji / Enerji:** `arxiv` + `openalex` (yüksek ağırlık) + `semantic_scholar` + ilgili kurum/dergi `extra_rss` akışları; `github_trending: false`.
- **Teknoloji Dışı Alanlar (Finans, Hukuk, Tıp, Siber Güvenlik, Pazarlama):** `arxiv` yalnızca gerçek ArXiv kategorisi varsa açılır (ör. finans için `q-fin.*`, ekonomi için `econ.*`); yoksa `arxiv: false` yapılır ve ağırlık **`openalex` + `extra_rss` + `reddit_rss` + canlı web aramasına** verilir.

### Kural 2: Gerçek ArXiv Kategori Kodları Kullan (Kod Uydurma!)
Yaygın geçerli ArXiv kategorileri:
- Bilgisayar Bilimleri: `cs.AI` (Yapay Zeka), `cs.LG` (Makine Öğrenmesi), `cs.SE` (Yazılım Müh.), `cs.PL` (Programlama Dilleri), `cs.MA` (Çoklu Ajanlar), `cs.CL` (Doğal Dil İşleme), `cs.CR` (Kriptografi/Güvenlik), `cs.CY` (Bilgisayar & Toplum), `cs.RO` (Robotik)
- Kantitatif Finans & Ekonomi: `q-fin.GN`, `q-fin.RM`, `q-fin.PM`, `econ.GN`, `econ.EM`
- Biyoloji & İstatistik: `q-bio.QM`, `q-bio.BM`, `stat.ML`

### Kural 3: `focus_keywords` Dengesi
- Çok genel tek kelimelerden (`"data"`, `"system"`, `"new"`) kaçın; her şeyin filtreden geçmesine neden olur.
- Çok dar ifadeler de (`"deterministic formal microvm rust compiler 2026"`) 0 sonuç döndürür.
- En iyi pratik: 10–15 adet net kavram (`"agentic coding"`, `"outcome-based pricing"`, `"supply chain risk"`, `"grid storage"` gibi).

### Kural 4: Etkili `synthesis_lens` Yazımı
Zayıf mercek: *"Bu konudaki haberleri özetle."* (YASAK — yüzeysel özet üretir.)
Güçlü mercek mutlaka şu 3 unsuru ister:
1. **Yapısal Kırılma Ekseni:** Eski yaklaşımın nerede kırıldığını ve yeni mimarinin/iş modelinin neyi değiştirdiğini sor.
2. **Sınırlar & Akademik Kanıt:** ArXiv PDF'lerinden kesilen *Limitations / Future Work* bulgularının ürün/araştırma boşluğuna dönüştürülmesini ve kapalı hakemli makalelerin `[Kurumsal Erişim / .edu.tr DOI]` olarak işaretlenmesini iste.
3. **Somut Çıktı Kriteri:** Her tezde "kimin problemi/bütçesi, kanıt URL'i ve savunulabilir avantajı" boyutunu zorunlu kıl.

### Kural 5: Kısıtları Çiğneme
- Hiçbir ücretli LLM API anahtarı (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`) ekleme veya gerektiren kod yazma.
- Dosyayı mutlaka `modules/<id>.yaml` olarak kaydet ve `id` alanını dosya adıyla eşleştir.

---

## 4. Kullanıcının Herhangi Bir AI Modele Yapıştırabileceği Hazır İstem (Master Prompt)

Kullanıcı aşağıdaki şablonu kopyalayıp herhangi bir AI asistana yapıştırarak yeni modül ürettirebilir:

```text
Bu projedeki `AI_MODULE_GUIDE.md` ve `modules/_template.yaml` kurallarını oku.
Benim için "<KONU / SEKTÖR ADI>" konusunda yeni bir modül YAML dosyası tasarla.

Beklentilerim:
- Amaç / odak alanım: <KENDİ AMACINIZI 1-2 CÜMLE YAZIN>
- Sıklık: <weekly veya biweekly>
- Dil: Türkçe sentez (`synthesis_lens` Türkçe olsun)
- Web arama bütçesi: <2-4 arası sayı>

Kurallar:
1. Dosya adı `modules/<kebab-case-id>.yaml` olsun ve `id` alanı dosya adıyla birebir aynı olsun.
2. Yalnızca gerçek, çalışan ArXiv kategorileri / subreddit adları / OpenAlex sorguları seç.
3. `focus_keywords` gürültüsüz ve net olsun; `exclude_keywords` spamı elesin.
4. `synthesis_lens` haber özeti değil; yapısal kırılma, ArXiv Limitations boşlukları ve somut fırsat/karar merceği içersin.
5. YAML çıktısını doğrudan `modules/<id>.yaml` dosyasına yaz (veya tam YAML kod bloğu olarak ver) ve ardından `python src/manage.py list` ile doğrulama komutunu göster.
```

---

## 5. AI Asistanı İçin Oluşturma Sonrası Doğrulama Adımları

Bir AI kodlama ajanı yeni modül YAML'ını oluşturduktan sonra mutlaka şunları çalıştırmalıdır:

```powershell
# 1. Modülün hatasız keşfedildiğini ve durumunu gör
.\.venv\Scripts\python.exe src\manage.py list

# 2. Yalnızca yeni modülü hızlı dry-run ile test et (opsiyonel ama önerilir)
.\.venv\Scripts\python.exe src\run.py --module <yeni-modul-id> --dry-run
```

---

## 6. Yeni Kaynak Eklentisi (`src/sources/<kaynak>.py`) Oluşturma Tarifi

Sistem yalnızca konu modüllerini (`modules/*.yaml`) değil, **veri kaynaklarını da tak-çıkar (plug-and-play)** mimariyle yönetir.

- Tüm kaynak toplayıcılar `src/sources/*.py` altında yaşar ve `src/sources/__init__.py` (`discover_sources()`) tarafından **otomatik keşfedilir**.
- `base.py` ve dosya adı `_` ile başlayan şablonlar (`src/sources/_template.py`) otomatik keşif dışında tutulur.
- Yeni bir veri kaynağı eklemek için `src/fetchers.py` veya çekirdek motoru değiştirmeye gerek yoktur.

### Kaynak Eklentisi Sözleşmesi

1. `src/sources/_template.py` dosyasını `src/sources/<kaynak_adi>.py` olarak kopyalayın.
2. Şu sabitleri ve fonksiyonu tanımlayın:
   - `SOURCE_NAME = "<kaynak_adi>"` — Modül YAML'ında `sources:` altında kullanılacak benzersiz anahtar.
   - `DESCRIPTION = "..."` — `python src/manage.py sources` çıktısında görünecek kısa açıklama.
   - `BYPASS_KEYWORD_FILTER = False` — Akademik sorgu API'leri veya hash diff kaynakları için `True`, genel topluluk akışları için `False`.
   - `def fetch(source_cfg: dict[str, Any], ctx: FetchContext) -> list[dict[str, Any]]:`
     - `if not source_cfg.get("enabled"): return []` kontrolü yapmalı.
     - İsteklerde `ctx.session`, `ctx.max_items`, `ctx.max_pdfs`, `ctx.state_dir`, `ctx.data_raw_dir` alanlarını kullanmalı.
     - Döndürülen her sözlükte en az `source_type`, `title`, `url`, `published_at`, `summary`, `points` alanları bulunmalı.
3. Modül YAML'ında `sources:` altına `<kaynak_adi>:` bloğunu ekleyin:
   ```yaml
   sources:
     <kaynak_adi>:
       enabled: true
       # eklentiye özel parametreler...
   ```

### AI Modeline Yeni Kaynak Yazdırmak İçin Hazır İstem (Master Prompt)

```text
Bu projedeki `AI_MODULE_GUIDE.md` (Bölüm 6) ve `src/sources/_template.py` dosyasını oku.
Benim için "<KAYNAK ADI / API / WEB SİTESİ>" kaynağından veri çeken yeni bir tak-çıkar kaynak eklentisi yaz.

Kurallar:
1. Dosyayı `src/sources/<snake_case_name>.py` olarak oluştur; `src/fetchers.py` dosyasına dokunma.
2. `SOURCE_NAME`, `DESCRIPTION`, `BYPASS_KEYWORD_FILTER` ve `fetch(source_cfg, ctx)` imzasına birebir uy.
3. Ağ isteklerinde `ctx.session` ve `REQUEST_TIMEOUT` kullan; hata veya 429/403 durumunda uyarı yazdırıp boş liste (`[]`) döndürerek motorun çökmesini önle.
4. Ardından `.\.venv\Scripts\python.exe src\manage.py sources` ile yeni kaynağın algılandığını doğrula ve örnek YAML bloğunu ver.
```

### Kaynak Eklentisi Doğrulama Komutu

```powershell
.\.venv\Scripts\python.exe src\manage.py sources
```

---

## 7. Yazar Takibi (`/yazar`)

- Telegram botuna `/yazar <ad>` ya da `/yazar <OpenAlex id>` yazılır (`src/telegram_inbox.py` komutu çeker ve `state/author_queue.json` kuyruğuna ekler).
- `src/run_authors.py`, `src/author_sources.py` ile OpenAlex'ten yazarı/makalelerini bulur; `src/author_digest.py` eserleri `agy` ile özetler, notu `brain/yazarlar/<ad>.md` altına yazar ve Telegram kartını gönderir.
- `config/global.yaml` içinde `reader_profile` (hedef okuyucu) ve `author_max_works` (işlenecek en fazla eser) kullanılır; dry-run gerçek kasaya dokunmaz, `logs/dryrun_brain/` kullanır.
- Periyodik çalıştırma için `scripts/run_authors.ps1` çalıştırılır; `scripts/install_author_listener.ps1` ile Windows Task Scheduler görevi kurulur.
