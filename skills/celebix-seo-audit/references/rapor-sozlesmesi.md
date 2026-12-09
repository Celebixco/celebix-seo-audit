# Denetim raporu sözleşmesi

Her denetimde aşağıdaki 11 kimliği tam olarak birer kez kaydet. Kontrol gerçekleştirilemediyse hangi verinin eksik olduğunu yaz. Bir kontrol işletme türüne uymuyorsa bu kararı destekleyen gözlemi belirt. Örneğin yalnızca çevrim içi hizmet veren bir işletmede fiziksel Haritalar grid'i uygulanmaz. İşletme türü henüz doğrulanamadıysa kontrol doğrulanmamış kalır.

| Kontrol kimliği | Denetim alanı |
| --- | --- |
| `identity_and_access` | URL, marka, işletme, pazar ve erişim eşleşmesi |
| `technical_crawl` | HTTP, HTML, robots, sitemap, canonical, iç bağlantılar ve render |
| `search_intent` | Her öncelikli sorgunun niyeti, sonuçları, rekabeti ve hedef URL kararı |
| `local_visibility` | Organik ve Haritalar görünürlüğü, rakipler ve konum kapsamı |
| `local_profile_and_reputation` | Profil ve dizin tutarlılığı, hizmetler, yorumlar ve güven kanıtı |
| `local_site_and_conversion` | Yerel hizmet sayfaları, telefona ve forma erişim |
| `search_console_4_20` | Sorgu–URL eşleşmesi, 4–20 aralığı, başlık ve düşük TO fırsatı |
| `comparison_intent` | Karşılaştırma filtresi ve mevcut/yeni URL kararı |
| `programmatic_seo` | Sayfa aileleri, bağımsız fayda, veri yeterliliği ve ölçek hazırlığı |
| `change_verification` | Düzeltme veya öneri, önce/sonra karşılaştırması ve yeniden kontrol |
| `measurement` | Başlangıç metrikleri, takip kapsamı ve doğrulanmış dönüşümler |

## JSON kaydı

Üst seviyede `target` nesnesi (`website`, `brand` ve `business`), `mode` (`audit` ya da `apply`), `checks` dizisi ve `changes` dizisi kullan.

Her `checks` girdisi için `id`, `status` ve kısa bir `summary` doldur. `evidence` bir metin dizisidir. Her kanıtta ölçümün veya gözlemin kendisini ve uygun olduğunda kaynağı, URL'yi veya dosyayı belirt.

| Kontrol durumu | Gerekli ek alanlar |
| --- | --- |
| `pass` | `evidence` içinde en az bir doğrulama |
| `finding` | `evidence`, `fix` ve `verify` |
| `unverified` | `reason` içinde engel ve gereken girdi |
| `not_applicable` | `reason` ve bu kararı destekleyen `evidence` |

Birden fazla ayrıntıyı kanıt listesinde ve kullanıcıya sunulan bulgularda koru. Yanlış profil adı veya indeks engeli gibi önemli sorunlar varsa düzeltmenin hangi sayfaya ya da alana uygulanacağını göster. Düzeltme yoksa `changes` boş dizi olabilir.

Her değişiklikte `target`, `before`, `after`, `status` ve `verification` bulunur. Uygulanmayı bekleyen değişiklik `planned`, yapılıp sonucu doğrulanan `verified`, uygulanmış olup sonucu henüz doğrulanamayan `unverified` olur. `verified` için `evidence`, `unverified` için `reason` ekle. Sadece denetim çalışmasında değişiklik kaydı `planned` olabilir.

Tam raporu [verify_report.py](../scripts/verify_report.py) ile doğrula:

```sh
python3 /path/to/skills/celebix-seo-audit/scripts/verify_report.py /path/to/report.json
```

Bu doğrulama raporun biçimini, zorunlu kapsamı ve kanıt alanlarını kontrol eder. Ölçümün veya iddianın doğruluğu için ilgili site, kaynak, kullanıcı tarafından sağlanan çıktı veya yetkili rapor gerekir.
