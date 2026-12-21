# TEST ONLY: görüntüleyici test verileri

Bu klasördeki dosyalar yalnız WP05 görüntüleyici testleri için elle yazılmış küçük sentetik örneklerdir. Motor çıktısı değildir ve operasyonel anlam taşımaz. Olay türleri (`SampleEvent`, `SampleNote`, `SampleEnd`) ve kimlikler (`TEST-A`, `TEST-B`) bilerek sözleşmedeki olay türlerinden ve senaryo platformlarından farklıdır. Her dosya adında `TEST_ONLY` geçer, her payload'da `"label": "TEST ONLY"` bulunur ve görüntüleyici bu dosyaları açtığında ekranda TEST ONLY etiketi gösterir. Bu dosyalar `out/` klasörüne veya gerçek bir koşunun çıktısına kopyalanmaz.

| Dosya | Beklenen sonuç |
| --- | --- |
| `valid_small.TEST_ONLY.jsonl` | 5 olay açılır. Aynı `t` değerinde iki olay, `null` gözlemci ve HTML benzeri metin içerir |
| `empty.TEST_ONLY.jsonl` | "dosya boş" hatası |
| `bad_json.TEST_ONLY.jsonl` | 2. satırda geçersiz JSON hatası |
| `bad_order.TEST_ONLY.jsonl` | 2. satırda `seq` boşluğu ve `t` geriye gidiyor hatası |
| `bad_fields.TEST_ONLY.jsonl` | 1. satırda eksik `subject` ve tanımsız `extra` alanı |
