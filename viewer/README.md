# WP05 görüntüleyici: genel replay okuyucusu

Bu paket genel, çevrimdışı ve salt okunur bir replay JSONL görüntüleyicisidir. Olay türlerini ve payload içeriğini yorumlamaz. Karar, sınıf, güven veya görev durumu hesaplamaz. Canlı bağlantı ya da kontrol işlevi içermez. SIMDIS gösterimi, güven matrisi, LLR, topoloji ve komut kartları henüz yoktur.

## Dosyalar

| Yol | İçerik |
| --- | --- |
| [replay_reader.py](replay_reader.py) | `load_replay(path) -> ReplayView`, `ReplayError`. Zarf denetimi; dosyaya yazmaz |
| [../panel/index.html](../panel/index.html) | Yerel dosya seçme, olay listesi, tür ve metin süzgeci, hata kutusu, TEST ONLY etiketi |
| [../panel/replay.js](../panel/replay.js) | Python okuyucusuyla aynı kuralları uygulayan tarayıcı ayrıştırıcısı |
| [../panel/event_log.js](../panel/event_log.js) | Olay listesi ve sayfalama; içerik yalnız metin olarak yazılır |
| [../tools/package_panel.py](../tools/package_panel.py) | Paneli tek dosyalık çevrimdışı HTML'e paketler |
| [../tests/visual/](../tests/visual/) | Okuyucu, panel, eşlik ve paket testleri, [TEST ONLY verileri](../tests/visual/data/README.md) |

## Okuma kuralları

Alan adları ortak sözleşmeden (`engine.contracts.REPLAY_FIELDS`) gelir. Her satır tam olarak `seq, t, type, observer, subject, payload` alanlarını taşır. `seq` 0'dan başlar ve birer artar, `t` negatif olmayan tamsayıdır ve azalmaz, `observer` ve `subject` metin veya `null`, `payload` nesnedir. Boş, UTF-8 olmayan, bozuk JSON içeren veya sırasız bir dosya hiç açılmaz. Sorunlar satır numarasıyla gösterilir: en çok 20 sorun, fazlası varsa ardından "denetim durduruldu" notu. Satırlar yalnız `\n`, `\r\n` ve `\r` ile ayrılır; JSON metninde geçerli olan U+2028, U+2029 ve U+0085 satır sonu sayılmaz. Baştaki tek BOM atılır. Yalnız boşluk ve sekme içeren satır boş satırdır.

Python okuyucusu ve panel bu kuralları aynı biçimde uygular. Ortak vakalar [parity_cases.js](../tests/visual/parity_cases.js) dosyasındadır: Python tarafını `test_parity.py` çalıştırır; tarayıcı tarafı için [parity.html](../tests/visual/parity.html) yerel bir sunucu üzerinden açılır ve başlıkta `PARITY PASS n/n` görülür. Repoda JavaScript test çalıştırıcısı olmadığından tarayıcı tarafı el denetimidir. JSON ayrıştırıcının kendi hata metni iki ortamda farklı olabilir; satır numarası ve "geçersiz JSON" öneki aynıdır. Panel dosyayı katı UTF-8 ile çözer ve her seçimden sonra dosya alanını sıfırlar; aynı dosya düzenlenip yeniden seçildiğinde yeniden okunur. Olay türü listesi ve payload alanları bu aşamada denetlenmez. Dosya adında `TEST_ONLY` veya `INCOMPLETE` geçiyorsa görünüm TEST ONLY olarak etiketlenir.

## Çalıştırma

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pytest tests/visual
.venv\Scripts\python.exe -m viewer tests/visual/data/valid_small.TEST_ONLY.jsonl
# Tarayıcı eşlik denetimi: http://127.0.0.1:8766/tests/visual/parity.html
.venv\Scripts\python.exe -m http.server 8766 --bind 127.0.0.1
```

Geliştirmede `panel/index.html` dosyası tarayıcıda açılır ve "Replay dosyası" alanından yerel bir dosya seçilir. Sayfa yerel betik ve stil dışında kaynak yüklemez; Content-Security-Policy ağ bağlantılarını ve form gönderimini engeller.

## Tek dosyalık paket

```powershell
.venv\Scripts\python.exe tools/package_panel.py
.venv\Scripts\python.exe tools/package_panel.py --out out/panel/replay_viewer.html
```

[tools/package_panel.py](../tools/package_panel.py), `panel/` içindeki stil ve betikleri değiştirmeden `index.html` içine alır ve sonucu varsayılan olarak `out/panel/replay_viewer.html` dosyasına yazar. `out/` Git dışındadır. Paket sunucu, internet ya da ek dosya gerektirmez; diskten çift tıklanarak açılır. Pakette daha sıkı bir politika kullanılır (`default-src 'none'`, yalnız satır içi betik ve stil): dış betik, stil, görsel, yazı tipi ve ağ bağlantısı yüklenemez.

Araç şu durumlarda hata verir ve dosya yazmaz: panel dışından ya da internetten kaynak istenmesi, CSS'te `url()` veya `@import` bulunması, satır içi içeriğin kendi etiketini erken kapatabilmesi, CSP etiketinin olmaması. Bu araçla üretilmemiş bir dosyanın üzerine yazmaz. Kaynaklar okunurken satır sonları LF'ye çevrilir; Windows (CRLF) ve Linux checkout'u aynı kaynaklardan bayt düzeyinde aynı paketi verir. Kaynakların SHA-256 özeti paketin başındaki yorumdadır. Paketi elle düzenleme, panel kaynaklarını değiştirip yeniden üret.
