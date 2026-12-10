# Celebix SEO Audit

`celebix-seo-audit`, Ax1'in Codex eklentisi. Bir web sitesi adresi, marka adı ve işletme adıyla teknik SEO, yerel görünürlük, Search Console fırsatları ve dönüşüm yollarını inceler. Kanıt bulunan sorunlar için uygulanabilir düzeltmeler verir. Kullanıcının istediği ve düzenleme erişimi olan değişiklikleri Codex üzerinden uygular ve doğrular.

## Codex'e ekle

Güncel Codex CLI ve tarama araçları için Python 3.9 veya üzeri gerekir.

```sh
codex plugin marketplace add Celebixco/celebix-seo-audit --ref main
codex plugin add celebix-seo-audit@celebix-seo
```

Kurulu sürümü güncellemek için:

```sh
codex plugin marketplace upgrade celebix-seo
codex plugin add celebix-seo-audit@celebix-seo
```

Bir Codex sohbetinde eklentiyi seçip şöyle çalıştır:

> https://example.com adresini uçtan uca denetle. Marka adı Örnek Marka, işletme adı Örnek İşletme.

Varsa Search Console sorgu–sayfa CSV'sini, İşletme Profili bağlantısını, hedef bölgeyi ve sayfaların bağlı olduğu projeyi ekle. Düzenleme istediğinde kapsamını belirt. Dosya gelmemişse eklenti kamuya açık denetime devam eder ve hangi kontrollerin erişim gerektirdiğini raporlar.

## İsteğe bağlı içerik briefi

Codex'te eklentinin `seo-content-brief` becerisini seç veya briefi açıkça iste.

> https://example.com için “küçük işletmelerde stok takibi” sorgusuna içerik briefi hazırla. Marka Örnek Marka, pazar Türkiye, hedef kitle mağaza sahipleri. Amaç ilk stok takibi yöntemini seçmelerine yardımcı olmak.

Brief, güncel arama sonuçlarını ve uygun mevcut URL'yi inceleyerek başlar. Uzman soruları, onaya sunulan içerik açısı, bölüm–kaynak eşleşmesi, iç bağlantılar ve yerleşimi belirtilmiş görsel planıyla teslim edilir. Kritik uzman yanıtları veya kaynaklar eksikse brief, bekleyen girdileri gösterir. Çıktı editör incelemesine sunulan Markdown briefi ve doğrulanabilir JSON kaydıdır. [Brief iş akışı](skills/seo-content-brief/SKILL.md)

## İsteğe bağlı iç bağlantı fırsatları

Codex'te `internal-link-opportunities` becerisini seç veya mevcut sayfalar için bir iç bağlantı planı iste.

> https://example.com için bu Search Console sorgu–sayfa CSV’sini kullanarak iç bağlantı fırsatları çıkar. Kaynak cümleyi, bağlantı metnini ve hedef URL’yi onay tablosunda göster.

Plan, doğrulanmış GSC sorgu–URL çiftlerini kaynak sayfaların mevcut cümleleriyle eşleştirir. Çıktıda kaynak cümle, önerilen bağlantı metni, kanonik hedef ve GSC kanıtı bulunur. Kapsamı netleştirmek için sorgu, URL ve metriklerin aynı satırda yer aldığı CSV'yi, tarih aralığını ve varsa öncelikli kaynak adresleri ver. [İç bağlantı iş akışı](skills/internal-link-opportunities/SKILL.md)

## İsteğe bağlı backlink incelemesi

Codex'te `backlink-review` becerisini seç ve Search Console'daki Bağlantılar raporundan kaynak sayfa URL'lerini içeren CSV'leri ver. Bing Webmaster Tools CSV'si ek keşif kaynağı olarak kullanılabilir.

> Bu URL öneki mülkü için ekli Search Console bağlantı kayıtlarını incele. Şüpheli örnekleri kaynak sayfada doğrula, eski marka alanlarını koru ve kanıtına göre inceleme tablosu hazırla.

Beceri, bağlantı kanıtını ve mülk düzeyindeki Google ret kararını ayrı değerlendirir. Dosya hazırlama aşaması, onaylanan tam kaynak URL'lerini mevcut listenin yedeğini koruyarak ekler. Mülk sahibi onaylı dosyayı Google'ın resmî ekranında yükler. [Backlink iş akışı](skills/backlink-review/SKILL.md)

## Zorunlu kontroller

- **Kimlik ve teknik tarama.** Site ve marka eşleşmesi, HTTP durumları, yönlendirmeler, canonical, robots, sitemap, title, H1 ve iç bağlantı adayları.
- **Arama niyeti, yerel SEO ve dönüşüm.** Canlı sorgu sonuçları, doğru mevcut URL, Haritalar görünürlüğü, işletme profili, rakipler, yorumlar, hizmet sayfaları ve mobil telefon/form yolu.
- **Search Console ve ticari karşılaştırmalar.** 4–20 konum fırsatları, Türkçe ve İngilizce karşılaştırma filtreleri, mevcut sayfayı geliştirme, doğru sayfayı güçlendirme veya yeni sayfa oluşturma kararı.
- **Programatik SEO.** Sayfa aileleri, veri kalitesi, niyet çakışması, ayırt edici kullanıcı faydası, tarama ve şablon bazında yayın kontrolü.
- **Düzeltme ve ölçüm.** Kanıt, öneri, önce/sonra doğrulaması ve aynı kapsamda takip. Zorunlu 11 kontrolün her biri için durum gereklidir.

## Yardımcı komutlar

Kamuya açık site taraması sınırlı bir statik HTML örneğini JSON olarak verir. Canlı sıralama, taranmış Google dizini, mobil cihaz davranışı ve gerçek dönüşüm verisi uygun araçla ayrıca doğrulanır.

Sistem DNS çözümlemesi hata verirse tarayıcı alan adının A ve AAAA kayıtlarını Cloudflare DNS-over-HTTPS üzerinden tekrar sorgular. Kurtarılan adreslerde de genel IP, hedef TLS sertifikası ve robots kuralları kontrol edilir. Yedek çözümleme sonucu `coverage.dns_fallback`, HTTP yanıtı alınan adres sayısı `coverage.pages_fetched` alanındadır. Kurtarma başarısız olursa komut JSON raporunu verir ve hata koduyla çıkar.

```sh
python3 skills/celebix-seo-audit/scripts/audit_site.py https://example.com --max-pages 30
python3 skills/celebix-seo-audit/scripts/analyze_gsc.py search-console.csv
python3 skills/celebix-seo-audit/scripts/verify_report.py audit-report.json
python3 skills/seo-content-brief/scripts/verify_brief.py content-brief.json
```

CSV için temel sütunlar `query,page,clicks,impressions,position` veya Türkçe eşdeğerleridir. Yalnız sorgu satırı olan bir dışa aktarım aday seçmeye yarar. URL kararı, sorgu ve sayfa birlikte doğrulanınca verilir. [Rapor biçimi](skills/celebix-seo-audit/references/rapor-sozlesmesi.md) · [Türkçe karşılaştırma filtresi ve karar tablosu](skills/celebix-seo-audit/references/karsilastirma-ve-alternatif-sorgulari.md)

Ürün varyantlarında `Offer.url` kararı, hedefte seçilen SKU'nun katalog, teklif ve sepet kanıtına bağlanır. [SKU doğrulama adımları](skills/celebix-seo-audit/references/teknik-ve-programatik-seo.md#ürün-varyantları-ve-teklif-adresleri)

Geliştirme kontrolünü çalıştırmak için:

```sh
python3 -m unittest discover -s tests -v
```
