# SEO içerik briefi kaydı

Markdown brief ve JSON kaydı aynı kararları ve kaynakları göstermeli. Kesinleşen bilgiyi, öneriyi ve eksik girdiyi her iki çıktıda tutarlı yaz. Tüm tarihleri `YYYY-MM-DD` biçiminde ver.

| Alan | Beklenen değer |
| --- | --- |
| `status` | `needs_input` açık girdi veya doğrulama var. `ready_for_review` brief insan incelemesine hazır. |
| `target` | `site` tam HTTP(S) URL'si, `brand` marka, `keyword` hedef sorgu, `market` konum ve dil, `audience` hedef okur, `goal` amaç. |
| `research` | `date` gözlem tarihi, `device` cihaz veya doğrulanamadığına dair bilgi, `source` araç adı ya da kalıcı kayıt, `results` rakip sonuçları, `limitations` kapsam ve erişim sınırları. Sonuç yoksa gerekçeyi `limitations` içinde belirt. |
| `research.results[]` | `url`, `title`, `intent`, `format`, `content_gap`, `visual_gap`. Bir boşluk gözlenmediyse veya içerik incelenemediyse durumu ilgili alanda yaz. |
| `decision` | `action` değeri `update`, `new` veya `hold`. `url` güncellenecek ya da önerilen site içi tam URL, `reason` gerekçe, `angle` önerilen içerik açısı, `angle_approval` `pending` veya `approved`. `hold` kararında `url` ve `angle` değerleri `null`, `angle_approval` değeri `pending`. |
| `sources[]` | Benzersiz `id`, `kind` kaynak türü, `reference` tam URL veya yetkili kayıt başvurusu, `date` gözlem tarihi, `observation` çıkarılan kanıt ve konumu. `primary` özgün çalışma veya resmî şart, `first_party` doğrulanmış kurum kaydı veya doğrudan uzman gözlemi, `secondary` ikincil yorum veya haber. |
| `questions[]` | Benzersiz `id`, `question` uzmana soru, `reason` etkilediği karar, `answer` alınmış cevap veya `null`, `source_ids` cevabın dayanakları. Yanıt bekliyorsa `source_ids` boş olabilir. |
| `headline` ve `sections[]` | H1 metni ve sıralı bölüm listesi. Her bölümde `heading`, `purpose`, `claims`. Her iddia `text` ve dayanak `source_ids` içerir. Açık iddia `needs_input` kaydında boş kaynak listesiyle gösterilebilir. `hold` kararında `headline` `null`, bölümler boş olabilir. |
| `internal_links[]` | `url` site içi hedef adres, `anchor` önerilen bağlantı metni, `reason` ilgili bölümde okuyucuya katkısı. |
| `visuals[]` ve `visual_note` | Her görselde `section` eşleşen bölüm başlığı, `format` tür, `purpose` konum ve fayda, `source_ids` dayanak, `alt_text` erişilebilir metin, `check` teslim kontrolü. Liste boşsa veya karar `hold` ise `visual_note` gerekçeyi açıklar. Görseller varsa `visual_note` `null` olabilir. |

`ready_for_review` için canlı arama gözlemi, `update` ya da `new` kararı, en az bir uzman cevabı ve en az bir bölüm iddiası gerekir. Her uzman cevabı, olgusal bölüm iddiası ve planlanan görsel birincil ya da birinci el kaynağa bağlanır. Görsel gerekmiyorsa `visual_note` gerekçeyi açıklar. Karar için gerekli yanıtlar veya görsel verisi beklemedeyse `needs_input` kullan. İlgisiz soruları aktif briefin dışında tut. Açı değerlendirmesi kullanıcıya açıksa `angle_approval` alanı `pending` kalabilir.

## Kurgusal `ready_for_review` örneği

Bu örnekte mağaza uzmanının görüşü ürün kaydıyla eşleştirildi. Editör mevcut rehber için önerilen açıyı ve görsel planını inceleyebilir. Uzman yanıtı veya dayanağı bekleniyorsa `needs_input` kullan, ilgili sorunun `answer` alanını `null` ve `source_ids` listesini boş bırak. Markdown briefte açık kalan soruyu ve karar üzerindeki etkisini belirt.

```json
{
  "status": "ready_for_review",
  "target": {
    "site": "https://store.example",
    "brand": "Örnek Kuyumcu",
    "keyword": "zincirli mi zincirsiz mi",
    "market": "Türkiye, Türkçe",
    "audience": "İlk kez kolye ucu alacak müşteriler",
    "goal": "Müşteriye kutu içeriğini kontrol etmeyi öğretmek"
  },
  "research": {
    "date": "2026-12-09",
    "device": "mobile",
    "source": "Kurgusal mobil arama kaydı",
    "results": [
      {
        "url": "https://shop.example/kolye-ucu-rehberi",
        "title": "Kolye ucu rehberi",
        "intent": "Karşılaştırma",
        "format": "Alışveriş rehberi",
        "content_gap": "Ürün sayfasında kutu içeriğinin nereden kontrol edildiği gösterilmiyor.",
        "visual_gap": "İlgili katalog alanının ekran görüntüsü yok."
      }
    ],
    "limitations": ["Bu kurgusal kayıtta bir sonuç gözlemi örnekleniyor.", "Arama hacmi bilinmiyor."]
  },
  "decision": {
    "action": "update",
    "url": "https://store.example/kolye-ucu-rehberi",
    "reason": "Mevcut rehber aynı alıcı sorusunu hedefliyor.",
    "angle": "Ürün sayfasındaki katalog bilgisinden zincirin dahil olup olmadığını bulma.",
    "angle_approval": "pending"
  },
  "sources": [
    {
      "id": "K1",
      "kind": "first_party",
      "reference": "https://store.example/urun/ornek-kolye-ucu",
      "date": "2026-12-09",
      "observation": "Ürün sayfasındaki Kutu İçeriği bölümünde zincirin dahil olmadığı yazıyor."
    }
  ],
  "questions": [
    {
      "id": "S1",
      "question": "Zincirin dahil olduğunu hangi katalog alanından doğrularız?",
      "reason": "Önerilen görsel ve rehber adımı bu alana bağlı.",
      "answer": "Mağaza uzmanı olarak Kutu İçeriği alanını kullanıyoruz. Örnek üründe alan zincirin dahil olmadığını belirtiyor.",
      "source_ids": ["K1"]
    }
  ],
  "headline": "Kolye ucuna zincir dahil mi?",
  "sections": [
    {
      "heading": "Kutu içeriği nereden kontrol edilir?",
      "purpose": "Ürün sayfasındaki doğru alanı buldurmak.",
      "claims": [
        {"text": "Örnek kolye ucunda zincir dahil bilgisi Kutu İçeriği bölümünde bulunur.", "source_ids": ["K1"]}
      ]
    }
  ],
  "internal_links": [
    {"url": "https://store.example/urun/ornek-kolye-ucu", "anchor": "Kutu içeriği gösterilen örnek kolye ucu", "reason": "Okur katalog alanını gerçek sayfanın üzerinde bulabilir."}
  ],
  "visuals": [
    {
      "section": "Kutu içeriği nereden kontrol edilir?",
      "format": "Açıklamalı ekran görüntüsü",
      "purpose": "Kutu içeriği kontrol adımının hemen altında alıcının arayacağı alanı gösterir.",
      "source_ids": ["K1"],
      "alt_text": "Ürün sayfasında Kutu İçeriği başlığı ve zincirin dahil olmadığını belirten satır.",
      "check": "Son görselde Kutu İçeriği başlığı ve zincir satırı birlikte, kesilmeden okunmalı."
    }
  ],
  "visual_note": null
}
```
