# Onaylı ret dosyasını hazırla

1. Search Console'un [bağlantı reddetme ekranında](https://search.google.com/search-console/disavow-links) tam URL öneki mülkünü ve mülk sahibi erişimini doğrula. Mevcut listeyi ayrı dosyaya kaydet veya ekranın o mülk için liste olmadığını gösterdiğini teyit et. Durum belirsizse inceleme raporu aşamasında kal. Yeni dosya öncekinin tamamının yerine geçer.
2. Kullanıcıya tam mülkü, korunacak mevcut listeyi ve eklenmesi önerilen kaynak URL'leri göster. Hedef URL'leri kanıt tablosunda tut. Kullanıcının her ekleme için açık onayını kaydet. Önceki listeyi veya inceleme kaydını onaydan sonra değiştirme. Değişirse farkı yeniden göster.
3. Onaylanan `review.json` ve varsa `old.txt` dosyasının **tam baytları** üzerinden SHA-256 değerlerini al. Örneğin `shasum -a 256 review.json old.txt` kullan. Doğrulanmış boş liste durumunda `baseline_sha256` değeri `none` olur. Yalnızca onaylanan girdilerle `approval.json` oluştur.

| Alan | Kaydedilecek bilgi |
| --- | --- |
| `property` | İnceleme ve önceki listenin ait olduğu tam URL öneki mülkü. |
| `review_sha256` | Kullanıcıya gösterilen `review.json` dosyasının SHA-256 değeri. |
| `baseline_sha256` | Önceki dosyanın SHA-256 değeri veya doğrulanmış boş durum için `none`. |
| `approved_by` | Onayı veren kullanıcının adı veya onayı izlemeye yarayan kayıt. |
| `gate.status` | `manual_action` ya da `documented_likely_action`. |
| `gate.scale_evidence`, `gate.evidence` | Etkilenen yapay bağlantıların kapsamı ve manuel işlem kaydı veya belgelenmiş riskin dayanağı. |
| `entries[]` | Her onaylı satır için `source_url`, `reason`, `removal_status` (`not_removed` ya da `not_possible`) ve `removal_evidence`. |

## Önizleme ve dosya

Önce çıktı dosyası belirtmeden betiği çalıştır ve sonucu onaylanan farkla karşılaştır. Betik kayıtların tutarlılığını ve dosya biçimini doğrular. Manuel işlem ve kaldırma kanıtlarının doğruluğunu inceleyen kişi teyit eder.

```sh
python3 skills/backlink-review/scripts/prepare_disavow.py review.json approval.json \
  --baseline old.txt
```

Sonuç eşleşirse yeni bir dosya yoluna yaz.

```sh
python3 skills/backlink-review/scripts/prepare_disavow.py review.json approval.json \
  --baseline old.txt --output disavow.txt
```

Doğrulanmış boş liste için `--baseline old.txt` yerine `--confirm-no-existing-list` kullan. Kaydedilen eski dosyayı sakla. Yeni dosya hazırlanırken önceki URL ve `domain:` kuralları korunur. Bu sürümün yeni girdileri desteklenen tam kaynak URL'lerdir.

## Mülk sahibinin yükleme adımı

Mülk sahibi, onaylanan dosyayı resmî ekranda doğru mülke yükler. Sonucu **hazırlandı**, **ekran tarafından kabul edildi** ve **Google tarafından işlenme durumu** olarak kaydet. İşleme haftalar sürebilir. Ret satırları GSC Bağlantılar raporunda görünmeye devam edebilir.

[Google reddetme aracı, dosya sınırları ve yükleme kapsamı](https://support.google.com/webmasters/answer/2648487?hl=tr)
