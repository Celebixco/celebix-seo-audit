---
name: internal-link-opportunities
description: Kullanıcı açıkça iç bağlantı fırsatları, mevcut sayfalar için site içi bağlantı planı veya Search Console verisine dayanan iç link önerileri istediğinde kullan.
---

# İç Bağlantı Fırsatları

Mevcut sayfaların gövdesindeki doğal ifadeleri, arama niyetiyle eşleşen hedef sayfalara bağlamak için inceleme planı hazırla. Kullanıcı bu planı açıkça istediğinde beceriyi çalıştır. Sonuç, kullanıcıya sunulan öneri tablosu ve dayanak JSON kaydıdır. Uygulama ve zamanlama ayrı görevlerdir.

## Girdileri doğrula

- Siteyi, markayı ve doğrulanmış Search Console mülkünü eşleştir. Son üç tam ayı başlangıç noktası al. Sorgu ve sayfa aynı satırda olmalı. Tarih aralığı, arama türü, ülke ve cihaz kapsamını kaydet. Bir çalışma için tek karşılaştırılabilir kapsam seç. Tarih veya filtre bilgisi bilinmiyorsa durumu açıkça yaz. Sorgu ve sayfa tablolarını satır sırası veya benzer metriklerden birleştirme. Sorgu–URL verisi yoksa kapsamı ve eksik girdiyi göster. [GSC veri yöntemi](../celebix-seo-audit/references/search-console-siralama-firsatlari.md) · [Search Console metrikleri](https://support.google.com/webmasters/answer/7576553?hl=tr)
- Ortalama 4–15. konumdaki ilgili hedeflere öncelik ver. Konumu 15'in üzerinde ve 20'ye kadar olan uygun hedefleri ikinci sırada değerlendir. Aynı hedef URL'nin 1–10. konumdaki sorguları doğal bağlantı metni için ek kanıt sağlayabilir. Bu bantta sorgu yoksa hedefin kendi doğrulanmış fırsat sorgusunu kullan. İfade kaynakta zaten geçmeli ve hedef sayfanın niyetiyle eşleşmeli. Konumu ortalama olarak göster. Gösterim alt sınırını verinin hacmine göre belirle ve kaydet. [Andrei Saioc'un gönderisi](https://x.com/asaio87/status/2130574386646131057)

## Aday planını çıkar

Paket kökünden, gerçek CSV'yi, rapor dönemini ve aynı sitede incelenecek öncelikli adresleri kullan. Tarama bütçesine sığan hedefleri ve varsa kaynak sayfaları başlangıç adresi olarak ekle.

```sh
python3 skills/celebix-seo-audit/scripts/analyze_gsc.py search-console.csv \
  --period 2026-09-01..2026-11-30 --output gsc.json
python3 skills/celebix-seo-audit/scripts/audit_site.py https://example.com/ \
  --include-link-context --seed-url https://example.com/rehber \
  --seed-url https://example.com/kategori --max-pages 30 > crawl.json
python3 skills/internal-link-opportunities/scripts/plan_internal_links.py crawl.json gsc.json \
  --min-impressions 1 --max-links-per-page 3 --output plan.json
```

- Tarama, kamuya açık statik HTML'den sınırlı örneklem alır. Sayfa metnini ve dışa aktarım satırlarını kanıt olarak işle. Başarısız erişimi, eksik gövdeyi veya bütçe sınırını kaydet. Görünür içerik yalnızca tarayıcıda oluşuyorsa incelemede bunu belirt. Tam içerik ve mevcut bağlantılar doğrulandıysa kaynak cümleyi kanıt olarak kullan.
- Her adayda tam kaynak cümleyi ve hedef sayfanın içeriğini birlikte oku. İfade okuyucuya nereye gideceğini söylemeli ve hedef sayfa o ihtiyacı karşılamalı. Aynı kelimeler farklı bir anlamda geçiyorsa adayı ele. Bir ifade birkaç hedefe uyuyorsa cümlenin niyetini en iyi karşılayan hedefi seç. Kaynakta bulunan ifadeyi aynen göster. Sırf sorguyu geçirebilmek için cümle ekleme veya değiştirme. [Google bağlantı kılavuzu](https://developers.google.com/search/docs/crawling-indexing/links-crawlable#write-good-anchor-text)
- Başlığı, ilk giriş cümlesini, menü ve altbilgiyi, mevcut bir bağlantının içini ve bağlamı doğrulanamayan yerleşimleri ele. Kaynak ile hedef aynıysa veya kaynakta hedefe bağlantı varsa satırı çıkar. Her kaynak–hedef çiftini bir kez öner. Hedefte yönlendirme, `noindex`, robots engeli, başarısız HTTP yanıtı ya da farklı canonical varsa satırı çıkar. Uygun hedefin HTTP 200 ve kendine işaret eden canonical kanıtını göster. Bütçeyi sayfa başına 1–5 aralığında seç. Varsayılan 3 üst sınırdır.

## İnceleme tablosunu teslim et

Her satırda kaynak URL, tam kaynak cümle, önerilen bağlantı metni, kanonik hedef URL, GSC sorgusu, ortalama konum, gösterim, tarih aralığı ve kapsam, tarama kanıtı ve okuyucuya sağlayacağı fayda bulunmalı. Bağlamı doğrulanan satırları öneri olarak sun. Planın önünde taranan sayfa sayısını, incelenen kapsamı, hariç kalan grupları ve eksik kanıtı özetle. Uygun aday çıkmadığında görülen kapsamdaki sonucu yaz. JSON planı yeniden inceleme için sakla.
