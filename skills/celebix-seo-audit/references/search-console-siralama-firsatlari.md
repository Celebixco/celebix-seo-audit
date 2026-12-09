# Ax1 çalışma notu · Search Console ile mevcut sıralama fırsatları

Sarvesh Shrivastava’nın 9 Aralık 2026 tarihli yöntemi, Search Console’da son üç ayın verisini alıp ortalama 4–20. konumdaki sorguları bulmak, uygun mevcut sayfaların HTML başlığı ve H1’ini bu sorguyla uyumlu hâle getirmek ve öncelikli URL’lerde yeniden tarama istemek üzerine kurulu. Yazar analizi Grok’a yaptırıyor. Ax1 için asıl girdi, güvenilir sorgu ve URL verisi. [Gönderi](https://x.com/bloggersarvesh/status/2130476272593625373)

## Veriyi doğru eşleştir

- Doğrulanmış Search Console mülkünün **Performans → Arama sonuçları → Web** verisiyle başla. Son üç ayı temel al. Güncel ivmeyi görmek için yeterli veri varsa son 28 tam günü önceki 28 tam günle aynı kapsamda karşılaştır. Tarih aralığını, ülkeyi, cihazı ve arama türünü kayda ekle.
- Satır düzeyinde en az **sorgu, URL, tıklama, gösterim, TO ve ortalama konum** tut. Arayüzde bir sorguyu filtreleyip **Sayfalar** sekmesini, ya da URL’yi filtreleyip **Sorgular** sekmesini kullan. Ölçek gerekiyorsa yetkili Search Analytics API’de sorgu ve sayfa boyutlarını birlikte çek. Bağımsız sorgu ve sayfa tablolarını sıra veya benzer metrik üzerinden eşleştirme.
- Arayüz dışa aktarımı 1.000 örnek satırla sınırlı. Gizlilik nedeniyle bazı sorgular görünmeyebilir. API yanıtı da kapsamlı bir bütünlük garantisi vermez. Erişim yoksa sorgu ve konum verisini bilinmiyor olarak işaretle. Alt kırılımları toplarken TO’yu toplam tıklama bölü toplam gösterim, ortalama konumu gösterim ağırlığıyla hesapla. Aynı toplama düzeyinde ve çakışmayan kırılımları kullan. [Google Performans raporu](https://support.google.com/webmasters/answer/7576553?hl=tr) · [Metrik tanımları](https://support.google.com/webmasters/answer/7042828?hl=tr) · [Dışa aktarım sınırı](https://support.google.com/webmasters/answer/12919797?hl=tr) · [Search Analytics API](https://developers.google.com/webmaster-tools/v1/how-tos/all-your-data)

## Teşhis ve öncelik

1. **Adayları çıkar.** 4–20 aralığı yazarın tarama filtresi. Gösterim hacmi, zaman içindeki istikrar, işletme için ticari değer ve sayfanın sorgu niyetine uygunluğuyla birlikte değerlendir. Ortalama konumu canlı arama sırası veya Haritalar sıralaması olarak kullanma.
2. **Doğru URL’yi doğrula.** Sorgu için görünen URL’leri ve aynı ihtiyacı karşılayan mevcut sayfaları incele. İki URL görünüyorsa hangisinin işlevi ve içeriği en iyi eşleşiyor, dönem veya cihaz değişince sıralanan URL değişiyor mu kontrol et. Birden fazla URL görülmesi tek başına birleştirme kararı verdirmez.
3. **En küçük gerekçeli düzeltmeyi seç.** Sayfa aranan ihtiyacı karşılıyor fakat başlıklar belirsizse, birincil sorguyu doğal biçimde `<title>` ve görünür ana başlığa yerleştir. Benzer niyetli sorguları bir sayfada değerlendir. Başlıklar zaten uyumluysa içeriği, rakip sayfa türlerini, iç bağlantıları ve tıklama oranını araştır. Bir CMS şablonunu düzeltiyorsan etkilenen sayfaları örnekle.
4. **Tıklama fırsatını ayrıca değerlendir.** İlk sayfada yüksek gösterim ve beklenenden düşük TO varsa title ve meta açıklamasını arama niyeti açısından incele. Nimit Kapoor’un %2 eşiği bir başlangıç fikri. Benzer sıra, cihaz, sorgu tipi ve marka niteliği daha iyi karşılaştırma verir. Google sonuçta kendi başlık bağlantısını ve açıklama metnini oluşturabilir. [Google başlık bağlantıları](https://developers.google.com/search/docs/appearance/title-link) · [Google sonuç açıklamaları](https://developers.google.com/search/docs/appearance/snippet) · [Nimit Kapoor’un yanıtı](https://x.com/nimitkapoor07/status/2130494674372837787)

## Yayın, doğrulama ve takip

- Önceki ve yeni title/H1 metnini, seçilen sorguyu, gerekçeyi, etkilenen URL’yi ve yayın tarihini kaydet. Güncellenen sayfayı canlı olarak aç ve görünür başlığı, render edilen HTML title’ını, HTTP yanıtını, canonical’ı ve dizine uygunluğu doğrula.
- Az sayıda önemli URL için yetkili kullanıcıyla Search Console **URL Denetleme → Dizine eklenmesini iste** adımını değerlendir. Tek bir isteğin durumunu kaydet. Tekrarlanan istekler işlemi hızlandırmaz. URL Inspection API, Google’ın kayıtlı sürümünü sorgular. Dizine ekleme isteği ayrı bir arayüz işlemidir.
- Güncelleme sonrası yeniden tarama bilgisi varsa kaydet. Aynı sorgu ve URL çiftini, tarih, arama türü, ülke ve cihaz kapsamı tutarlı iki dönemde karşılaştır. Ortalama konum, gösterim, TO ve tıklamayı birlikte oku. Varsa nitelikli talep ve dönüşümleri ayrı veri kaynağından ekle. Hacim düşükse veya dönemler farklı mevsim ve kampanyalara denk geliyorsa sonuç yorumuna bu bilgiyi ekle. [Yeniden tarama isteme](https://developers.google.com/search/docs/crawling-indexing/ask-google-to-recrawl) · [URL Inspection API](https://developers.google.com/webmaster-tools/v1/urlInspection.index/inspect)

## Görselin gösterdiği

Paylaşımdaki grafik 146 bin tıklama, 25 milyon gösterim, %0,6 ortalama TO ve 5 ortalama konum gösteriyor. Görselde tarih aralığı, mülk, değiştirilen sayfalar ve değişiklik tarihleri görünmüyor. Rakamları paylaşımın görselindeki toplu metrikler olarak kaydet. Yöntemin bağımsız etkisini değerlendirmek için değiştirilen sorgu ve URL’lere ait önce-sonra veri gerekir. [Gönderi görseli](https://pbs.twimg.com/media/HY8rrG6bMAA_MYb.jpg?name=orig)
