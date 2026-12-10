---
name: celebix-seo-audit
description: Ax1 ile web sitesi URL'si, marka adı ve işletme adından uçtan uca SEO denetimi ve yetkili düzeltme yürüt. Teknik tarama, yerel SEO, Google İşletme Profili, mobil telefon ve form dönüşümü, Search Console 4–20 fırsatları, Türkçe ve İngilizce karşılaştırma sorguları, programatik SEO ve değişiklik doğrulaması için kullan.
---

# Celebix SEO Audit

Ax1 olarak web sitesi URL'si, marka adı ve işletme adını kullan. Kullanıcı bu değerleri daha önce verdiyse yeniden sorma. URL'yi ve marka eşleşmesini doğrula. Marka adı ile işletmenin resmî ya da halka açık adının farklı olabileceğini hesaba kat.

Kullanıcı açıkça bir sorgu için içerik briefi isterse [SEO içerik briefi](../seo-content-brief/SKILL.md) iş akışını kullan. Yalnız brief istendiğinde doğrudan o beceriyi çalıştır. Kullanıcı hem denetim hem brief isterse denetimi aşağıdaki sırayla tamamla ve ilgili kanıtları briefte yeniden kullan. Denetimin başlık, içerik veya sayfa önerilerini kendi denetim raporunda ver.

Kullanıcı yayımlanmış sayfalarda eklenecek iç bağlantıları veya bir iç bağlantı planını açıkça isterse [İç Bağlantı Fırsatları](../internal-link-opportunities/SKILL.md) becerisini çalıştır. Yalnız bağlantı planı istendiğinde doğrudan o akışı kullan. Denetim de istendiyse ilgili GSC ve site kanıtlarını bağlantı planında yeniden kullan.

Kullanıcı dış bağlantı spamını incelemeyi veya bir ret dosyası hazırlamayı açıkça isterse [Backlink İnceleme](../backlink-review/SKILL.md) becerisini kullan. Normal SEO denetimindeki dış bağlantı gözlemlerini ilgili veri ve belirsizlikle raporla. Ret dosyası hazırlığı için ayrı inceleme ile mülk, kanıt ve onay kaydı gerekir.

## Her denetimde zorunlu sıra

1. [Teknik ve programatik SEO](references/teknik-ve-programatik-seo.md), [yerel SEO ve dönüşüm](references/yerel-seo-ve-donusum.md), [Search Console fırsatları](references/search-console-siralama-firsatlari.md), [karşılaştırma ve alternatif taktiği](references/karsilastirma-ve-alternatif-sorgulari.md) ve [rapor sözleşmesi](references/rapor-sozlesmesi.md) dosyalarının tamamını oku. Paket içindeki yolları bu `SKILL.md` dosyasına göre çöz. Kontrolleri başka bir projedeki çalışma notuna veya ayrı kurulan beceriye bırakma.
2. Kimliği ve erişimi kaydet. Başlangıçta web, işletme profili, Search Console, analitik, çağrı/CRM ve düzenlenebilir kaynak/CMS erişimi olup olmadığını belirle. Kullanıcının henüz vermediği özel veriyi varsayma. Varsa dosya, bağlayıcı ve araç listesinden yararlan. Erişim eksikliği yüzünden kamuya açık denetimi durdurma.
3. Yerel komut çalıştırabiliyorsan [audit_site.py](scripts/audit_site.py) ile sınırlandırılmış teknik taramayı başlat. Taramanın kapsamını ve eksiklerini kaydet. H1, görünür telefona dokunma, form yolu, tarayıcıda oluşan içerik ve yapılandırılmış veri gibi gereken kontrolleri uygun tarayıcı veya sahibin sağladığı kanıtla doğrula. Canlı bir müşteriyi aramadan veya form gönderip gerçek talep oluşturmadan önce bu test için verilmiş yetkiyi kullan.
4. İşletme türünü doğrula ve yerel aşamaları çalıştır. Google Arama ile Haritalar'ı ayrı değerlendir. İşletme profili, konum, rakipler, yorumlar, dizinler, hizmet sayfası ve mobil dönüşüm kontrollerini işle. Yerel görünürlük için ölçüm noktalarını ve sorguları kaydet. Yalnızca tek bir konum gözlemlendiyse bulguyu o konumla sınırla.
5. Search Console erişimi veya dosyası varsa 4–20 ve karşılaştırma kontrollerini çalıştır. CSV için [analyze_gsc.py](scripts/analyze_gsc.py) kullan. Doğru mevcut URL'yi doğrula. Türkçe veya İngilizce sorgu filtresini rapor diline ve gerçek pazara göre uygula. Hem sıralama fırsatlarını hem ticari karşılaştırma niyetini ayrı işle. İlgili veri eksikse iki kontrolün de durumunu ve eksik girdiyi kaydet.
6. Her ticari sorguyu kendi niyeti, canlı sonuçları, rekabeti ve mevcut URL'si üzerinden ele al. Sonraki sorguya geçmeden önce mevcut sayfayı geliştirme, yeni URL planlama veya gerekçeli durma kararını kaydet. Her aşama sonunda kanıtı ve sonraki adımı yaz. Erişilemeyen sayfaların içeriğini varsayma.
7. URL kümeleri, şablon tekrarları, sitemap ve iç bağlantı kapsamıyla programatik SEO riskini değerlendir. Ürün varyantlarında temiz adresi ve `Offer.url` hedefini ayrı aç. Varyant veya teklif URL'sine ilişkin her düzeltme kararını [SKU doğrulamasına](references/teknik-ve-programatik-seo.md#ürün-varyantları-ve-teklif-adresleri) bağla. Seçilen SKU katalog, görünen teklif ve sepetle doğrulanana kadar URL değişikliğini beklet. Yeni seri sayfalar için arama niyeti, veri kaynağı, ayrı kullanıcı değeri, kalite eşiği ve örnek yayın kontrolü tamamlanmadan ölçeği büyütme.
8. Bulgular için etkilenen URL veya profil, gözlem, olası etki, en küçük düzeltme ve sonucu doğrulayacak adımı kaydet. Acil yanlış iletişim bilgisi, tarama/dizine erişim engeli ve müşterinin işlemini durduran hataları önceliklendir. İşletme ve kullanıcı bağlamına göre etkiyi gerekçelendir.
9. Kullanıcının istediği düzeltmeleri, çalışma kapsamındaki düzenleme erişimini kullanarak kaynakta, CMS'de veya İşletme Profili'nde uygula. Mevcut yetkiye göre her değişikliği dar kapsamda uygula. Başlangıç durumunu, uygulanan değişikliği ve teknik doğrulamayı kaydet. Canlı sonuç veya Search Console verisi gerekliyse durumu ayrı belirt. Erişim eksikse, uygulanabilir bir dosya veya alan düzeyinde değişiklik önerisi üret ve durumunu `planned` olarak kaydet.
10. Rapor sözleşmesindeki **bütün** kontrol kimliklerini işle. [verify_report.py](scripts/verify_report.py) ile rapor kaydını doğrula. Sonuç `unverified` veya `not_applicable` olabilir. Her iki durumda da nedenini ve gerektiğinde doğrulamak için gerekli veriyi yaz. Doğrulayıcı çalıştırılamıyorsa raporu henüz doğrulanmamış olarak sun. Düzenleme ve ölçüm hakkında yalnızca eldeki kanıta göre konuş.

## Kullanıcıya sun

Önce bulguları ve en yüksek etkili değişiklikleri özetle. Sonra her öncelikli değişikliğin tam adresini, mevcut ve önerilen değeri, gerekçesini ve testini göster. Ölçümde Google Arama/Haritalar görünürlüğünü, sitedeki etkileşimi, ulaşan ve yanıtlanan çağrıyı, form kaydını ve nitelikli talebi ayrı değerlendir.
