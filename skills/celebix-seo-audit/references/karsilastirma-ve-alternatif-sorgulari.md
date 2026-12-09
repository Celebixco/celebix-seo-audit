# Ax1 taktiği · Karşılaştırma ve alternatif sorguları

Jake Ward’ın 26 Kasım 2026 tarihli yöntemi, sitenin Search Console’da zaten görünürlük kazandığı karşılaştırma ve alternatif sorgularını ayırır. Amaç, seçenek değerlendiren kullanıcının karar vermesine yardımcı olacak sayfayı bulmak veya planlamaktır. [Ana gönderi](https://x.com/jakezward/status/2125949192522928434)

## Türkçe filtre

Search Console’da **Performans → Arama sonuçları → Filtre ekle → Sorgu → Özel (normal ifade) → Eşleşen normal ifade** yolundan bu tek satırı uygula. Toplu analizde Search Analytics API’nin sorgu boyutunda `includingRegex` kullanılabilir.

```regex
(?i)(^|[^\p{L}\p{M}\p{N}_])(vs\.?|versus|kar[sş][ıiİI]la[sş]t[ıiİI]r[\p{L}\p{M}]*|alternat[ıiİI]f[\p{L}\p{M}]*|yer[ıiİI]ne|daha\s+[ıiİI]y[ıiİI]|fark[ıiİI]|farklar[ıiİI]|aras[ıiİI]nda(k[ıiİI])?\s+fark(lar)?[ıiİI]?|m[ıiİIuüUÜ]\s+yoksa|[\p{L}\p{M}\p{N}_]+\s+m[ıiİIuüUÜ][\s,/?]+([\p{L}\p{M}\p{N}_]+[\s.-]+){0,7}[\p{L}\p{M}\p{N}_]+\s+m[ıiİIuüUÜ])([^\p{L}\p{M}\p{N}_]|$)
```

“X mi yoksa Y”, “14 ayar mı 22 ayar mı”, “zincirli mi zincirsiz mi”, “kolye ucu ile kolye arasındaki fark”, “X alternatifleri” ve “X karsilastirmasi” eşleşir. İki seçenekli soru kalıbı, soru ekleri arasında bir ila sekiz sözcük veya sayı arar. “Altın kolye pahalı mı” gibi tek soru eki bu kalıbı tetiklemez. Search Console filtresi ham sorguya RE2 ile uygulanır. CSV betiği eşleşmeden önce Türkçe karakterleri sadeleştirir ve raporda sorguyu özgün yazımıyla gösterir. “Alternatif akım” gibi alakasız eşleşmeleri işletmenin ürünleri ve rakipleriyle kontrol et. Karşılaştırma belirteci olmadan yan yana yazılan iki doğrulanmış marka adını ayrı bir aday taramasıyla yakala. [Google normal ifade kılavuzu](https://support.google.com/webmasters/answer/17011165?hl=tr) · [RE2 sözdizimi](https://github.com/google/re2/wiki/Syntax) · [Search Analytics API](https://developers.google.com/webmaster-tools/v1/searchanalytics/query)

## İngilizce filtre ve ilgili niyetler

İngilizce pazar için Jake'in özgün filtresini kullan:

```regex
\b(vs|versus|compare|compared|comparing|comparisons?|alternatives?|competitors?|instead of|replacements?|better than|difference between|switch from|switching from)\b
```

Sorgu envanterini fiyat ve maliyet, yorum ve puan, en iyi seçenek, satın alma veya rezervasyon gibi niyetlerle de incele. Bir karşılaştırma sayfasının eksik alt sorularını, gerçekte gösterim aldığı sorgulardan çıkar ve ilgili olanları sayfada doğrudan cevapla. Belirli rakipleri hedefliyorsan karşılaştırma sinyalini ve doğrulanmış marka adını birlikte kontrol et. [Jake’in filtreleri](https://x.com/jakezward/status/2125228444531179554) · [Soru filtresi](https://x.com/jakezward/status/2125280032662696172)

## Fırsatı seç ve doğru URL’yi doğrula

1. Filtrelenen sorguları gösterime göre sırala. Ortalama 4–20. konumda görünen ve yüksek gösterime kıyasla az tıklama alan adaylarla başla. Bu aralıklar ön eleme içindir. Önceliği ticari uygunluk, istikrar, gösterim ve benzer konum, ülke, cihaz ve sorgu türündeki tıklama oranı belirlesin.
2. Sorguyu seçip **Sayfalar** sekmesini aç veya sorgu ve URL’yi API’den birlikte çek. Görünen URL’yi, site envanterindeki ilgili sayfaları ve canlı arama sonuçlarında baskın sayfa türünü kaydet. Ayrı sorgu ve sayfa tablolarını sıraya göre eşleştirme. Arayüzdeki temsili 1.000 satırı kapsam sınırı olarak belirt.
3. Sorguları verdikleri karara göre grupla. Aynı ihtiyacı taşıyan “X alternatifi”, “X alternatifleri” ve yakın yazım varyantları için ortak bir hedef URL değerlendir. Eşleşme işareti tek başına talep kanıtı oluşturmaz. İlgisiz terimleri ele, alışılmadık veya sıfır tıklamalı kümeleri kanıta göre incele. [Search Console dışa aktarım sınırı](https://support.google.com/webmasters/answer/12919797?hl=tr) · [Ron’un Sayfalar sekmesi önerisi](https://x.com/ronchumaceiro/status/2126261235402571992) · [Talha’nın API önerisi](https://x.com/talhajaved/status/2125978547579949258)

## Mevcut mu, yeni mi?

| Gözlenen durum | Ax1 kararı |
| --- | --- |
| Sıralanan URL karşılaştırma niyetini karşılıyor, ancak önemli karar bilgileri eksik. | **Mevcut sayfayı güncelle.** Eksik fiyat, paket, özellik, kullanım senaryosu, geçiş veya doğrulanmış artı ve eksileri ekle. Title ve H1 zaten uyumluysa içerikteki gerçek boşluğa odaklan. |
| Sıralanan URL genel bir ürün veya ana sayfa. Site envanterinde aynı niyeti karşılayan bir karşılaştırma URL’si var. | **Mevcut karşılaştırma sayfasını güçlendir.** Niyetini, içeriğini ve taranabilir iç bağlantılarını incele. İlgili genel sayfadan açıklayıcı bir bağlantı ver ve doğru URL’nin görünürlüğünü izle. Aynı sorguda iki URL görmek, tek başına birleştirme ya da yönlendirme gerekçesi oluşturmaz. |
| Sıralanan URL genel, aynı niyeti karşılayan mevcut URL yok. Canlı sonuçlar ayrı karşılaştırma sayfası türünü destekliyor ve doğrulanabilir ayrı karar bilgisi var. | **Yeni sayfa planla.** Talebe göre doğrudan ürün karşılaştırması, belirli ürünün alternatifleri ya da iki rakibin karşılaştırması seç. İlgili sayfalardan linkle. |
| Sorgu siteyle ilgisiz, niyet belirsiz veya güvenilir karşılaştırma verisi yetersiz. | **Ele veya doğrulama beklet.** Adayı durdurma gerekçesini ve eksik kanıtı kaydet. |

Karşılaştırmada ürün ve paket adını, ülke ve para birimini, faturalandırma dönemini ve kontrol tarihini yaz. Kritik özellikleri ve fiyatları resmi kaynakla veya ürün testiyle doğrula. Kendi ürününü, aynı müşteri ihtiyacına cevap verdiği durumda seçenek olarak ekle. [Ana gönderi](https://x.com/jakezward/status/2125949192522928434) · [Mevcut karşılaştırma sayfası örneği](https://x.com/SerpNomad/status/2126075622250471737)

## Yayın ve ölçüm

Sorgu kümesini, görünen URL’yi, seçilen hedef URL’yi, karar gerekçesini ve rakip verisinin kaynağını kaydet. Yayında title, H1, karşılaştırma verisi, mobil tablo, iç bağlantılar, canonical ve CTA’yı doğrula. Sonraki dönemde aynı sorgu ve URL için tıklama, gösterim, ortalama konum ve tıklama oranını aynı ülke ve cihaz kapsamıyla karşılaştır. Hedef URL değiştiyse eski ve yeni adresi birlikte izle. Varsa doğrulanmış demo, teklif ve nitelikli talebi ayrı ölç. [Google performans metrikleri](https://support.google.com/webmasters/answer/7042828?hl=tr) · [Ax1 sıralama fırsatları](search-console-siralama-firsatlari.md)
