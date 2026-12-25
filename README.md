# Kuzey Analytics

Türkçe doğal dil ile e-ticaret veritabanı sorgulama asistanı — TEB AI Engineer case study.

Kuzey Analytics, SQL bilmeyen satış, operasyon ve pazarlama çalışanlarının SQLite veritabanından bilgi almasını sağlar. Hibrit yaklaşımda LLM dilin anlamını yapılandırılmış bir sorgu niyetine dönüştürür; iş kuralları, SQL derleme, erişim politikaları ve sonuçların sunumu mümkün olduğunca Python tarafında kontrol edilir. Amaç yalnızca çalışabilen SQL üretmek değil, istenen iş metriğini doğru kapsamda ve güvenli biçimde hesaplamaktır.

## 1. Kurulum ve çalıştırma

**Gizli test için önerilen ve değerlendirmede kullanılan model: `qwen3:8b` (Ollama).** Model yerel çalışır; API anahtarı gerekmez. İlk model indirmesi için internet erişimi, yaklaşık 5.2 GB model depolama alanı ve modelin çalışması için yeterli RAM/VRAM gerekir. GPU zorunlu değildir, fakat CPU üzerinde gecikme artabilir. Geliştirme ortamı: WSL/Linux, Python 3.14.4, RTX 5070 8 GB. Diğer işletim sistemleri ve donanımlarda aynı gecikme garanti edilmez.

Ollama'yı işletim sisteminize uygun şekilde [resmî kurulum sayfasından](https://ollama.com/download) kurun. Repo kökünde:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

# Ollama servisi çalışmıyorsa ayrı terminalde: ollama serve
ollama pull qwen3:8b
export OLLAMA_MODEL=qwen3:8b
export OLLAMA_HOST=http://127.0.0.1:11434
ollama list
curl http://127.0.0.1:11434/api/tags
```

Case ile verilen `ecommerce_dev.db` ve `sample_questions.json` dosyalarını, repoda yoksa `data/` dizinine yerleştirin. Uygulama veritabanını değiştirmez. Gizli testte farklı bir dosya yolu kullanılabilir; sorgu kodunda geliştirme veritabanı sabitlenmez.

### Zorunlu CLI

Tek soru:

```bash
python ask.py --db data/ecommerce_dev.db --question "Nisan ayında kaç sipariş iptal edildi?"
```

Batch:

```bash
python ask.py --db data/ecommerce_dev.db --batch data/sample_questions.json --out results.json
```

Batch girişi `id` ve `question` alanlarını içeren bir JSON listesidir. Her çıktı kaydı bu alanları korur ve `sql`, `rows`, `answer` alanlarını içerir. Sorgu çalıştırılmayan ret veya netleştirmede SQL ve satırlar null olabilir. Batch soruları birbirinden bağımsızdır; bir önceki sorunun bağlamını otomatik olarak devralmaz.

Örnek (geliştirme veritabanı):

```json
{
  "id": "Q1",
  "question": "Şu anda satışta kaç ürün var?",
  "sql": "SELECT COUNT(DISTINCT p.product_id) AS urun FROM products p LEFT JOIN categories cat ON p.category_id = cat.category_id WHERE p.is_active = 1",
  "rows": [[107]],
  "answer": "Satıştaki ürün sayısı: 107."
}
```

### Yerel web demosu (bonus)

```bash
python web_app.py --db data/ecommerce_dev.db --model qwen3:8b --port 8000
```

Tarayıcıda http://127.0.0.1:8000 adresini açın. Sonuç tablosu, çalıştırılan SQL ve sorgu bağlamı incelenebilir. Yeni sohbet ile bağlam sıfırlanabilir. Bu, yerel geliştirme demosudur; kimlik doğrulaması ve çok kullanıcılı üretim ortamı güvenliği sağladığı varsayılmamalıdır.

## 2. Mimari

```mermaid
flowchart TD
    Q["Türkçe soru: CLI / web"] --> P["Politika kontrolü"]
    P -->|Yasak istek| R["Ret; SQL çalışmaz"]
    P -->|İzinli| C["Sohbetse: bağlam çözümleme"]
    C --> D{"Açık, desteklenen niyet?"}
    D -->|Evet| G["Yapılandırılmış QueryIntent"]
    D -->|Diğer| L["Yerel LLM: structured intent"]
    L --> G
    G --> B["Pydantic + grounding + iş kuralları"]
    B -->|Eksik / belirsiz| A["Netleştirme / açıklama"]
    B -->|Desteklenen| S["Deterministik SQL compiler"]
    B -->|Uygun, kapsam dışı| F["Kontrollü text-to-SQL fallback"]
    S --> V["SQL doğrulama + SecureExecutor"]
    F --> V
    V -->|Onarılabilir SQL hatası| T["En fazla bir SQL onarım denemesi"]
    T --> V
    V -->|Politika / limit hatası| R2["Güvenli ret veya açıklama"]
    V -->|Başarılı| O["Satırlar + Türkçe sonuç + varsayım"]
    O --> M["Web: başarılı niyeti state'e kaydet"]
```

Onarım döngüsünün sayacı sınırlıdır; ikinci başarısızlıkta durur. Brüt/net ciro gibi korumalı metrikler serbest SQL fallback veya serbest onarımla yeniden yorumlanmaz. Güvenlik reddi ve kaynak sınırı, SQL onarımı ile aşılmaya çalışılmaz.

### Neden hibrit?

İlk prototipte LLM doğrudan SQL üretiyordu. Sözdizimi doğru olsa bile ay filtresini atlayabiliyor, net ve brüt ciroyu karıştırabiliyor veya iade join'i nedeniyle yanlış toplam üretebiliyordu. Yapılandırılmış çıktı tek başına bu semantik sorunları çözmedi.

Yeni yaklaşımda modelin işi **anlama**, compiler'ın işi **hesaplama**dır. Örneğin “Ankara'daki müşterilerin 2025 Mayıs ayındaki iadeler sonrası cirosu” isteğinde hedef niyet:

```json
{
  "action": "query",
  "metric": "net_revenue",
  "year": 2025,
  "month": 5,
  "city": "Ankara"
}
```

Tarih ayrıştırması, şehir/kategori eşleştirmesi ve açık iş kuralı ifadeleri metindeki kanıtlarla doğrulanır. Varlık eşlemesinde geliştirme verisine özgü sabit ID'ler kullanılmaz; izin verilen değerler verilen veritabanından okunur. Compiler, metrik tanımından doğru tablo ilişkilerini, filtreleri, gruplama ve sıralamayı oluşturur; değerleri parametre olarak bağlar. Bu ayrım matematiksel formülü kontrol altında tutar, ancak yanlış anlaşılan niyet hâlâ yanlış kapsam oluşturabileceğinden grounding ve netleştirme gereklidir.

### Sorumluluklar

| Bileşen | Görev |
|---|---|
| `ask.py` | Tek soru / bağımsız batch, JSON sözleşmesi |
| `src/engine.py` | Politika, yönlendirme, yürütme ve yanıt üretimi |
| `src/providers/` | Model sağlayıcısı arayüzü ve yerel Ollama istemcisi |
| `src/intent.py`, `src/prompt_contracts.py` | Tipli niyet çıkarımı ve model çıktı sözleşmesi |
| `src/grounding.py`, `src/semantic_evidence.py`, `src/period.py`, `src/revenue_guard.py` | Niyetin metin/veritabanı kanıtı, tarih ve metrik kontrolleri |
| `src/compiler.py` | Desteklenen metrikler, SQL yapıları ve bind parametreler |
| `src/schema.py`, `src/business_rules.py` | İzinli şema metadatası, raporlama yılı ve iş kuralları |
| `src/planner.py` | Kontrollü fallback SQL planı ve sınırlı hata düzeltme |
| `src/validator.py`, `src/executor.py` | SQL AST doğrulaması ve SQLite güvenlik sınırı |
| `src/conversation.py`, `web_app.py` | Yapılandırılmış sohbet bağlamı ve yerel demo |
| `evaluation/`, `tests/` | Uçtan uca ölçüm, regresyon, ablation ve teknik testler |

### İş kuralları

| Kural | Uygulama |
|---|---|
| Brüt ciro | İptal olmayan siparişlerde `SUM(quantity * unit_price - discount_amount)`; kargo ve iade hariç, satış anındaki fiyat |
| Net ciro | Brüt eksi iade tutarı; satış ve iade hareketlerini ayrı toplama ile birden fazla iadenin satış satırını çoğaltmasını önleme |
| Tarih | Türkiye UTC+3; yerel raporlama dönemi için yarı açık UTC aralığı (başlangıç dahil, bitiş hariç) |
| Müşteri sayısı | Silinmiş hesaplar sayılmaz; geçmiş satışları cirodan silinmez |
| Ürün | Güncel satış durumu `is_active`; geçmiş ciroya pasif ürünün satışları dahil |
| Alt kategoriler | İstendiğinde hiyerarşik alt kategori sorgusu |
| Gizlilik / salt okuma | Müşteri e-postası erişimi yasak; DB değişikliği teknik olarak engellenir |

Net ciro için açık bir varsayım: dönemsel net raporda iadeler varsayılan olarak `return_date` üzerinden dönem içinde düşülür. Kullanıcı açıkça o dönemde verilmiş siparişlerin iadelerini istiyorsa sipariş kohortu seçilir. Açıkça yazılmamış yıl, veride tek raporlama yılı varsa bu yıldan alınır ve belirtilir; birden fazla yıl varsa gerektiğinde netleştirilir.

### Güvenlik ve hata davranışı

- Doğal dilde yazma veya e-posta ifşası isteyen istekler politika katmanında reddedilebilir; modelin ret kararı tek güvenlik sınırı değildir.
- SQL AST (SQLGlot) üzerinden izin verilmeyen işlemler ve birden çok statement reddedilir. Yalnızca izinli salt okuma yapıları kabul edilir.
- SQLite bağlantısı read-only açılır; `query_only` ve authorizer ile izinli tablo, sütun ve fonksiyonlar sınırlandırılır. `customers.email` şemadan çıkarılır ve SQLite seviyesinde de doğrudan erişime kapatılır; alias, aggregation veya wildcard bu erişimi meşru kılmaz.
- Sonuç satırı ve sorgu çalışma süresi sınırlıdır. Derlenmiş değerler SQL metnine eklenmek yerine bind parametreleriyle yürütülür.
- Örneğin yanlış sütun kaynaklı onarılabilir SQL hatasında modele hata ve önceki SQL verilir, en fazla bir SQL düzeltmesi denenir. Yeni SQL baştan doğrulanır. Politika ihlali, süre/satır sınırı veya korumalı metrik hatası serbest SQL onarımına dönüşmez.
- Sonuç metni gerçek sorgu satırlarından üretilir; yanıt için ikinci bir LLM'e satırları göndermek gerekmez. Veritabanındaki metinler talimat olarak yorumlanmamalıdır.

Bu kontroller test edilen saldırılara karşı savunma katmanlarıdır; tüm olası saldırılara karşı ispatlanmış güvenlik garantisi değildir. Yerel varsayılan model dış API çağrısı yapmayı gerektirmez; üretimde ayrıca ağ çıkış politikası, kimlik ve yetki izolasyonu, kayıtların maskelenmesi gerekir.

### Sohbet bağlamı

Web demosu bütün geçmişi her seferinde modele yeniden vermek yerine yapılandırılmış state taşır: son başarılı intent, ilgili son soru, tamamlanmamış netleştirme ve varsa eksik alanlar. Yeni bir mesaj için önce yeni konu mu, önceki sorguya ek/düzeltme mi, yoksa bekleyen sorunun tamamlanması mı olduğu çözülür. Sadece değişen alanlar bir patch olarak birleştirilir. Açık filtre kaldırma işlemleri (örn. tüm şehirler) önceki filtreyi gerçekten kaldırır; yeni konu eski kapsamı devralmaz. Güvenlik reddi veya selamlama başarılı sorgunun bağlamını değiştirmez. Son başarılı intent yalnızca başarılı yürütme sonrasında güncellenir.

Örneğin yıllık brüt ciro → “Peki neti?” (metrik değişir) → “Yalnızca Haziran?” (ay değişir) → “En yüksek hangi ayda?” (ay filtresi kaldırılır, ay bazında sıralama yapılır). Bağlamı güvenilir kuramadığında sistem tahmin etmek yerine sorar. Açık geçişlerde model çağrısı gerekmeyebilir; karmaşık takiplerde model karar önerir, birleştirme ve doğrulama uygulama tarafındadır.

## 3. Model ve araç seçimleri

NeuroCouncil girişimimde e-ticaret verilerinin Türkçe doğal dil ile analiz edilmesine yönelik çalışmalarımdan dolayı, Türkçe ve e-ticaret odağında geliştirilen Trendyol LLM ailesini tanıyordum. Bu sebeple aday model olarak Trendyol-LLM-8B-T1'in bir GGUF Q4_K_M sürümünü denedim. Alan uyumunu varsaymak yerine aynı planner ve sorularla ölçtüm.

| Yerel model (ilk doğrudan SQL prototipi) | 4 regresyon | 7 resmî örnek |
|---|---:|---:|
| Trendyol-LLM-8B-T1 Q4_K_M | 1/4 | 4/7 |
| Qwen3:8b | 3/4 | 6/7 |
| Qwen3.5:9b Q4_K_M | 3/4 | 4/7 |

Qwen3:8b, resmî örneklerde daha yüksek doğruluk verdi ve geliştirme donanımında 4096 bağlam ile tamamen GPU üzerinde çalıştı. Qwen3.5 kısmen CPU'ya taşındı; bu ortamda daha yüksek gecikme ölçüldü. Gemini (gemini-helium) aynı dört erken regresyon sorusunda 4/4 verdi, ancak daha sonraki ablation çağrıları servis hataları nedeniyle tamamlanamadı; tam model sıralaması yapılamaz. OpenAI denemesi kredi kotası hatası nedeniyle doğruluk ölçümü üretmedi.

Qwen3:8b seçimi yalnızca skor değil, yerel çalıştırılabilirlik, donanım uyumu, API anahtarı gerektirmeme ve veriyi yerel tutma hedefleri ile yapıldı. İlk karşılaştırma son mimarinin ölçümü değildir; sonraki geliştirmeler aynı Qwen modeliyle yapıldı. Lisans ve kurumsal kullanım şartları gerçek dağıtım öncesinde modelin tam sürümü için ayrıca doğrulanmalıdır.

Python, SQLite, Pydantic (tipli çıktı ve çapraz alan doğrulaması), SQLGlot (SQL AST denetimi), Ollama (yerel inference) ve pytest seçildi. Altı tablo için vektör veritabanı, karmaşık agent orkestrasyonu veya ayrı veri formatına kopyalama eklenmedi.

## 4. Değerlendirme ve yeniden üretim

```bash
export OLLAMA_MODEL=qwen3:8b
python -m pytest tests/ -q
python -u -m evaluation.evaluate
python -u -m evaluation.benchmark_generalization
python -u -m evaluation.benchmark_synthetic
python -u -m evaluation.benchmark_conversation_extended
```

Gözlenen son değerlendirmede ana set 26/27 (%96,3), resmî örnekler 7/7, kendi sorularım 15/16, regresyon 4/4, ek genelleme seti 18/18 ve genişletilmiş sohbet 17/17 başarılıdır. Son teknik test çalıştırmasında 96 test geçmiştir. Bunlar yerel geliştirme ölçümleridir; TEB'in gizli test sonuçları değildir. Ayrıntılar [EVALUATION.md](EVALUATION.md) içindedir. 200 tablolu Oracle ortamına geçiş önerisi [DESIGN_NOTE.md](DESIGN_NOTE.md) dosyasındadır.

## 5. Bilinen eksikler

- Model, alışılmadık ifadelerde yanlış metrik veya eksik filtre çıkarabilir. Yapısal olarak geçerli bir intent semantik doğruluğu tek başına ispatlamaz. Örneğin şehir bazında brüt ciro dağılımı bazı denemelerde yanlış biçimde kapsam dışı sayılmıştır.
- Geniş “satışlarım nasıl?” ifadelerinde brüt ciroya yönlendirme yapılabilir; bu varsayımın kullanıcıya her durumda açıkça bildirilmesi geliştirme alanıdır. Korumalı finansal soruda yanlış sonuç yerine netleştirme tercih edilir.
- Türkçe ek, yazım ve şehir adı normalizasyonu her varyasyonu kapsamaz; SQLite NOCASE Türkçe karakterlerin tüm eşdeğerliklerini garanti etmez.
- Desteklenmeyen metrik/karmaşık karşılaştırmalarda kapsam sınırlıdır. Serbest SQL fallback salt okuma kurallarına tabi olsa da compiler kadar güçlü semantik garanti sunmaz.
- Genelleme soruları ve sentetik veri tarafımdan hazırlanmıştır; iteratif geliştirme sırasında bazıları görülmüştür. Bağımsız gizli test ve farklı donanım/sürüm üzerinde sağlamlık henüz ölçülmemiştir.
- API kullanım ücreti yerel çalıştırmada sıfırdır; donanım, enerji, bakım ve model yükleme maliyeti sıfır değildir. Gerçek enerji/TCO ölçümü yapılmadı; gecikme ölçümü donanım ve modelin önceden yüklenmiş olup olmamasından etkilenir.
- Yerel web demosu kurumsal kimlik, RBAC, çok kullanıcılı dağıtım, güvenli log saklama ve tam saldırı denetimi yerine geçmez. Oracle geçişi tasarım önerisidir; bu repoda Oracle entegrasyonu uygulanmamıştır.

