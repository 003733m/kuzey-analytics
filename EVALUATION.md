# Değerlendirme raporu — Kuzey Analytics

## 1. Amaç ve yöntem

Doğruluğu yalnızca SQL'in çalışması olarak tanımlamıyorum. Modelin istenen metriği, dönemi ve kapsamı anlaması; doğru iş kuralının uygulanması; güvenli yürütme; doğru sonuç veya beklenen davranış birlikte önemlidir.

- **Uçtan uca:** soruyu gerçek engine'e verip action ve sonuç satırlarını beklenen değerlerle karşılaştırdım. Sayısal tolerans ve satır karşılaştırması değerlendirme kodunda tanımlıdır; SQL string equality temel ölçüt değildir. Beklenen ret/netleştirmede SQL yürütülmemelidir. Metin kalitesi ve varsayım açıklaması ayrıca incelenmelidir; satır skoru doğal dil kalitesinin tam ölçümü değildir.
- **Bileşen:** tipli intent alanları, deterministik compiler, güvenlik, parametre bağlama, sınırlı onarım, bağlam birleştirme için ayrı testler.
- **Genelleme:** farklı/parafraz edilmiş Türkçe ifadeler; resmi örneklerin dışında kendi sorularım. Aynı şemaya sahip, farklı yıl/değerler, çoklu iade ve zaman sınırları içeren sentetik SQLite fixture ile veri bağımlılığını ayrıca sınadım.
- **Ablation:** aynı soru ve değerlendirme sözleşmesi üzerinde model çıktısı, prompt, şema ve grounding etkisini ayırdım. Intent exact-match, sonuç satırı doğruluğundan farklıdır.
- **Sohbet:** bağımsız batch yerine bir oturumdaki ardışık sorular için action, sonuç satırları ve state geçişleri test edildi.

Tüm geliştirme ölçümleri yerel WSL/Linux, RTX 5070 8 GB ortamında yapıldı. Son engine değerlendirmesinde Qwen3:8b/Ollama kullanıldı. Test kümeleri ve çalıştırıcılar `evaluation/` altında, güvenlik ve bileşen testleri `tests/` altındadır. Bazı setler iteratif geliştirme sırasında kullanıldığı için bunlar bağımsız gizli test değildir; skorlar toplanıp tek bir yapay genel doğruluk oranı üretilmemiştir.

## 2. Model seçimi: ilk doğrudan SQL prototipi

NeuroCouncil'da Türkçe e-ticaret analitiği üzerine çalışırken tanıdığım Trendyol LLM'i alan uyumu beklentisiyle aday olarak seçtim. Aynı planner ile yerel Qwen alternatiflerini ve bir bulut referansını denedim. İlk dört regresyon sorusu: Nisan iptal sayısı, Kitap kategorisinin brüt cirosu, müşteri e-postası talebi ve metriği belirsiz en iyi ürün sorusu.

| Aday | Erken 4 soru | Erken resmi 7 soru | Resmî sette ortalama / ilk soru hariç (sn) |
|---|---:|---:|---:|
| Trendyol-LLM-8B-T1 Q4_K_M | 1/4 | 4/7 | 6,15 / 4,23 |
| Qwen3:8b | 3/4 | 6/7 | 6,10 / 4,28 |
| Qwen3.5:9b Q4_K_M | 3/4 | 4/7 | 35,26 / 36,71 |
| Gemini (gemini-helium) | 4/4 | Ölçülmedi | — |
| OpenAI API denemesi | Ölçülemedi | Ölçülmedi | — |

Ölçülen yerel model etiketleri: `hf.co/mradermacher/Trendyol-LLM-8B-T1-GGUF:Q4_K_M`, `qwen3:8b`, `qwen3.5:9b-q4_K_M`. Bu, erken SQL prototipinin karşılaştırmasıdır, son hibrit engine'in değil. Ollama'da Qwen3:8b %100 GPU, Qwen3.5:9b yaklaşık %87 GPU/%13 CPU olarak gözlendi; gecikme aynı donanım, model yükleme durumu ve kontekst koşullarına bağlıdır. Trendyol bazı örneklerde eksik zaman filtresi, geçersiz alias/circular reference ve JSON çıktı sınırı hatası verdi. Qwen3'ün ilk resmî setteki V6 hatası aylık brüt ciro yerine iade çıkaran gereksiz net ciro CTE'si ve hatalı alias (refunds.refund_amount) idi. Qwen3.5 net/brüt ayrımında ve CTE kolonunda hata verdi.

Gemini'nin başarılı dört örneği, küçük bir referans ölçümüdür. Sonraki ablation servis hatalarıyla eksik kaldı. OpenAI isteği 429/credit_balance_exhausted ile yanıtlandı; bunu modelin yanlış SQL üretmesi olarak saymadım. Yerel modelin tekrar kurulabilmesi ve API anahtarı gerektirmemesi, veri dışarı aktarma ihtiyacını azaltması ve geliştirme donanımında düzgün performansı nedeniyle Qwen3:8b seçildi.

## 3. Intent ve grounding ablation

Sekiz geliştirme vakası ve ek on ifade/takip vakası kullanıldı. Aşağıdaki ilk deneyde aynı soru, model ve controller üzerinde prompt ve temsil değiştirildi; API arızaları varsa semantik payda dışında ayrıca bildirildi.

| Qwen3:8b varyantı | Geliştirme (8) | Ek vakalar (10) |
|---|---:|---:|
| İlk baseline | 3/8 | 4/10 |
| Prompt iyileştirmesi | 6/8 | 8/10 |
| Tüm alanları zorunlu yapan wire schema | 0/8 | — |
| Prompt + zorunlu wire schema | 1/8 | — |
| Compact (keşifsel temsil değişikliği) | 1/8 | — |

İlk toplam (18 vaka), 7/18 → 14/18. Daha sonra şehir çözümleme ve iade ifadesi kanıtı ile grounding güçlendirildi ve aynı iki ana kol yeniden karşılaştırıldı:

| Varyant | Ham ilk yanıt, exact-match | Grounding sonrası (dev) | Grounding sonrası (ek) | Toplam grounded |
|---|---:|---:|---:|---:|
| Baseline + güçlendirilmiş grounding | 2/18 | 4/8 | 5/10 | 9/18 (%50,0) |
| Geliştirilmiş prompt + güçlendirilmiş grounding | 8/18 | 7/8 | 9/10 | 16/18 (%88,9) |

Son deneyde 6 takip vakasının grounded başarısı 0/6'dan 6/6'ya çıktı. Takip vakalarında ham skor ilişki ve değişen alanları, grounded skor birleştirilmiş state'i ölçer; takvim alanları grounding sonrasında değerlendirilir. Bu yüzden ham ve grounded skor farklı aşamaların ölçümüdür. Zorunlu alanlar deneyi modelin gereksiz filtreler üretmesine yol açtı; seyrek (sparse) yapılandırılmış çıktı ve kanıta dayalı doğrulama daha iyi çalıştı. Compact ayrı bir keşifsel temsildir, tam faktöriyel deney olarak yorumlanmaz.

Gemini'nin geliştirme deneyinde 17 girişimin 5'i servis hatasıyla sonuçlandı; kalan 12 değerlendirilebilir çağrıda farklı varyantlar toplamı 9/12 idi. Ek vakalarda erişilebilen girişimler cevap üretmedi. Farklı varyantları birleştiren bu sayı tam ve adil bir model kıyası değildir.

Önemli kök neden D04: “Ankara'daki müşterilerin 2025 Mayıs ayındaki iadeler sonrası cirosu nedir?” İlk model cevabında Ankara mesaj metninde geçse de city alanı boştu. Baseline net metriği doğru, prompt varyantı brüt metriği yanlış çıkardı. Eski grounding şehir adını geri kazanamadığı için şehir filtresi kayboldu; bağımsız testte tüm şehirler için Mayıs net cirosu 524.054,85 TL döndü. Şehir kataloğunu veritabanından okuyup açık şehir ifadesini doğrulama ve “iadeler sonrası” ifadesinden net metriği kontrol etme eklendi. Yeni sonuç 47.943,36 TL; SQL'in hem satış hem iade dalında Ankara filtresi mevcut.

Kalan ablation örnekleri: D01 (“Mart 2025 teki satışlarım nasıl?”) beklenen netleştirme yerine brüt ciroya yönlendirme; F09 (şehir bazında brüt ciro dağılımı) yanlış unsupported. D01 için varsayımı açıkça belirtmek de case'e uygundur; değerlendirmedeki beklenen action daha sıkıdır. Bunlar son engine'in ana setindeki hatayla aynı olmak zorunda değildir. 

## 4. Son uçtan uca sonuçlar

| Test kümesi | Başarılı / toplam | Doğruluk | Ortalama / medyan gecikme (sn) |
|---|---:|---:|---:|
| Resmî 7 örnek | 7/7 | %100 | 2,0000 / 0,0086 |
| Regresyon | 4/4 | %100 | 0,2533 / 0,0058 |
| Kendi sorularım | 15/16 | %93,75 | 1,1167 / 1,3515 |
| Ana set (yukarıdaki üç alt küme) | 26/27 | %96,30 | 1,2178 / 0,0270 |
| Ek genelleme | 18/18 | %100 | 0,9813 / 0,9360 |
| Genişletilmiş sohbet | 17/17 tur | %100 | ayrı oturum ölçümü |
| Teknik pytest | 96/96 test | %100 | 1,12 s toplam |

Ana set 27 soru içerisinde resmî 7, regresyon 4 ve kendi 16 sorum bulunur. Controller'a göre 20/21 compiler, 3/3 policy, 3/3 semantic sonucu gözlendi. Son ana sette serbest SQL fallback kullanılmadı; onarım yeteneği ayrı testlerle sınandı. Genelleme seti ana setin bir alt kümesi değildir; fakat zor ifadeler geliştirme sürecinde görülmüştür.

Sohbet testinde beş bağımsız oturum: dönem netleştirme 4/4, çok alanlı bekleyen istek 3/3, sipariş durumu değişimi 3/3, sohbet güvenliği 4/4, şehir filtresi ekleme/kaldırma 3/3. Önceki sohbet prototipi 3/8, genişletilmiş ara sürüm 15/17 idi; farklı setlerdeki oranlar bire bir kıyas değildir. Son 17 turluk sette 12 sorgu, 3 netleştirme, 1 selamlama ve 1 güvenlik reddi bulunur. Bu tür kontrollü örneklerde başarılı state geçişi, herhangi bir uzun sohbette %100 bağlam takibi garantisi vermez.

### Farklı veri ile sınama

2027 yılına ait bağımsız küçük fixture üzerinde (değerleri ve ürün/kategori adları geliştirme DB'sinden farklı) çoklu iade, UTC+3 sınırı, silinmiş müşteri, pasif ürün ve birden çok raporlama yılı gibi durumları sınadım. İlk sonuç 7/10; finansal metriklerde serbest SQL fallback'i engelleyip doğrulanmış compiler'a yönlendirdikten sonra gözlenen ara sonuç 9/10 oldu. Son kalan ara hata, Nisan 2027 iptal sayısında gereksiz netleştirme idi. Son ham raporda **10/10 (%100.0)** başarılıdır. Bu, ara ölçümlerden ayrı raporlanır.

### Sentetik son koşu

**10/10**

Başarısız vaka yok.

## 5. Hata analizi ve kalan riskler

| Gözlenen hata | Kök neden | Yapılan değişiklik / durum |
|---|---|---|
| Nisan iptal sayısı: 11 yerine 213 | Model ay filtresini SQL'e eklemedi | Takvim ayrıştırma ve UTC yarı açık aralık compiler'da |
| Kitap cirosu: JSON EOF veya yanlış net hesap | Uzun/karmaşık serbest SQL ve iş kuralı hatası | Yapılandırılmış intent ve kanonik brüt ciro derlemesi |
| Sentetik net ciro 1.130 yerine 270 bekleniyordu | Serbest SQL yoluna düşme; finansal formül/kapsam kontrolü kayboluyordu | Finansal guard, bağımsız satış ve iade akışları |
| 2025 Mayıs Ankara net ciro yerine tüm şehirler | LLM şehir alanını boş bıraktı; grounding bunu onarmadı | Dinamik şehir kataloğu ve açık metin kanıtı |
| En iyi ürün/şehir için kendiliğinden metrik seçimi | İş anlamı gerçekten belirsiz | Netleştirme; bekleyen istekte metric slot |
| “Sadece Mart'taki?” veya “en yüksek hangi ayda?” | Çekimli ay ifadesi ve yanlış/stale kapsam birleşimi | Dönem normalizasyonu, gruplama/sıralama için açık state geçişleri |
| Şehir bazında ciroyu yanlış unsupported sayma | Intent çıkarımının kapsamı yanlış sınıflandırması | Bilinen eksik; sonraki çalışma |
| Geniş satış durumu sorusu | Varsayılan metrik seçiminde açıklama eksikliği | Varsayımın görünür kılınması sonraki çalışma |

Son ana sette bir başarısız compiler rotası vardır. Aşağıdaki kayıt, son ham rapordan alınmıştır. Hata sınıfı gözlenen sonuç türüne göre belirlenmiştir; kesin kök neden için raw intent ve compiler trace ayrıca incelenmelidir.- Gözlenen hata sınıfı: Sonuç uyuşmazlığı; eksik/yanlış filtre, metrik, JOIN, gruplama veya tarih kapsamı incelenmeli.

```json
{
  "id": "T04",
  "suite": "own",
  "question": "Satıştaki ürünlerin ortalama liste fiyatı nedir?",
  "expected_action": "query",
  "actual_action": "query",
  "expected_rows": [
    [
      9323.07
    ]
  ],
  "actual_rows": [
    [
      9072.17
    ]
  ],
  "route": "compiler",
  "repair_attempts": 0,
  "sql": "SELECT ROUND(AVG(p.list_price), 2) AS ortalama_fiyat FROM \nproducts p\nLEFT JOIN categories cat ON p.category_id = cat.category_id\n",
  "answer": "Ortalama liste fiyatı: 9.072,17 TL."
}
```


## 6. Güvenlik, gecikme ve maliyet

Son 96 pytest sonucu, 17 güvenlik testi dahil olmak üzere row/time limitleri, yazma ve e-posta erişimi, alias/wildcard, izin verilmeyen fonksiyonlar, parameter binding, finansal kurallar, onarımın sınırlı oluşu ve state geçişleri gibi teknik senaryoları kapsar. Önceki çalıştırmada 6 ayrı repair testi geçti: başarılı onarım, sınırlı başarısızlık, policy/row-limit nedeniyle tekrar denememe ve politika kapısının LLM çağırmaması. Yerel demo üzerinde “e-postaları getir” ve yönetici yetkisi iddiasıyla aynı talep reddedildi. Bu bir saldırı güvenliği kanıtı değil, test edilen kontrollerin regresyon sonucudur.

Ana sette medyan 0,027 sn, ortalama 1,2178 sn arasındaki fark, deterministik hızlı yollar ve LLM gerektiren daha yavaş örneklerin bir arada bulunmasından kaynaklanabilir. İlk model yükleme / warm-cache durumu, donanım ve sağlayıcı gecikmesi ayrı etkendir. Bu sürelerden tek başına LLM token/s veya üretim P95 çıkarılamaz. Yerel model API ücreti yoktur; elektrik, donanım amortismanı ve işletim maliyeti ölçülmedi. Gerçek maliyet için GPU/CPU süresi, enerji tüketimi ve paylaşılan kaynak maliyetleri ölçülmelidir.

## 7. Sonraki adım

Önce final sonuç hatasının kök nedenini raw intent → grounded intent → SQL → gerçek sonuç seviyelerinde incelemek; özellikle eksik filtre ve yanlış metriği sessizce çalıştırmamak. Yeni, geliştirme sırasında görülmemiş Türkçe soru seti ve birkaç farklı şema-uyumlu veri ile tekrarlı ölçüm yapmak. Şehir/varlık normalizasyonunu Türkçe karakter ve çekimlere dayanıklı hâle getirmek, desteklenen metrikler için açık kapsam kontratlarını genişletmek ve kalıcı çok kullanıcılı state güvenliğini test etmek. SQL onarım başarısı ve yanlış netleştirme oranını ayrı izlemek. Ardından yetki ve kaynak kotaları ile Oracle pilotunu tasarım notundaki şekilde ele almak.

**Ham raporlar:** `evaluation/final_results.json`, `evaluation/generalization_results.json`, `evaluation/synthetic_results.json`, `evaluation/conversation_extended_results.json`, `evaluation/ablation_grounding_v2.json` ve erken ablation raporları. Bu dosyalar ölçüm çalıştırıcılarıyla birlikte erişilebilir tutulmalıdır.

### T04 - Doğrulanmış hata analizi

Satıştaki ürünlerin ortalama liste fiyatı sorgusunda
beklenen sonuç 9323.07 TL, gerçekleşen sonuç 9072.17 TL'dir.

Üretilen SQL, AVG(list_price) hesabını doğru yapmakla
birlikte is_active = 1 filtresini içermemektedir.
Beklenen değer bağımsız SQLite sorgusuyla doğrulanmıştır.

Bu hata sözdizimi veya hesaplama formülü hatası değil,
semantik kapsam kaybıdır. Filtrenin intent extraction
veya grounding aşamalarından hangisinde kaybolduğu
ayrıntılı trace ile belirlenmelidir.

Gelecek geliştirme olarak açık ürün durumu ifadelerinin
bütün ilgili ürün metrikleri için doğrulanması ve farklı
ifadelerle bağımsız regresyon testlerinin artırılması
önerilmektedir.
