# WP05 görüntüleyici: replay okuyucusu ve çevrimdışı panel

Bu paket tamamlanmış bir replay JSONL dosyasını çevrimdışı ve salt okunur gösterir. Karar, sınıf, güven, LLR veya görev durumu hesaplamaz; canlı bağlantı ya da kontrol işlevi içermez. Bütün kartlar aynı yüklenmiş dosyadan beslenir.

| Kart | Kaynak | Durum |
| --- | --- | --- |
| Üst şerit | `RunEnd` (run_id, scenario_id, status, windows, missing) | Var |
| Zaman kaydırıcısı ve yer imleri | Olay zamanları; pencere 5000 ms (`engine.types.WINDOW_MS`) | Var. Plan yer imleri (SIMDIS ile ortak): K1 05:40, K2 14:00 ve 17:05, K3 23:00, 25:30, 27:00. Manuel yer imleri sayfa açıkken tutulur |
| Topoloji | `PlatformSample`, `LinkChange`, `SatcomState` (dondurulmuş yükler) | Var. Bağlantı açıkken yeşil, kapalıyken kesik kırmızı; SATCOM soyut uç noktaya (SUP-EP) çizgi, kesintide gri. İmleçten önceki son örnek, ara değer yok. Grup renkleri geçici |
| Komut şeridi | `CommandIssued`, `CommandDelivered`, `SatcomState`, `RunEnd.undelivered_commands`; WP04'ün `CommandVerified` ve `CommandRejected` olayları | Var. Komut × alıcı tablosu ve SATCOM kesinti bandı. Teslim ve doğrulama dolu: "✓ OP-1+OP-2" ya da "✗ insufficient-signers" gibi ret nedeni. Uygulama sütunu `CommandApplied` yükü donunca dolacak |
| Olay günlüğü | Bütün olaylar | Var. Tür, gözlemci, metin ve imleç penceresi süzgeci; satıra tıklayınca ham JSON. `RecordAccepted` satırında kayıt özetinin ilk 8 karakteri ve "ML-DSA-87 doğrulandı" rozeti; `RecordRejected`, `CommandVerified`, `CommandRejected` için sonuç rozeti |
| 19×19 güven matrisi, LLR, durum halkaları | `TrustState`, `LlrUpdate`, `ClaimClass` | **Yok**: yükler ve durum adları sözleşmede dondurulmadı (v0.2 açık karar 1–2). Planın renkleri: Trusted yeşil, Watch sarı, Restricted turuncu, Quarantined kırmızı |
| "Koşu A = Koşu B" rozeti | Koşu klasörlerindeki `manifest.json` (`engine.audit`, `decision_digest.value`) | Var. Manifest(ler) alanından iki koşunun manifest'i seçilir; özetler aynı ve iki koşu da COMPLETE ise yeşil. RunId yüklü replay ile uyuşmazsa uyarı verir. Panel özeti yeniden hesaplamaz |
| SIMDIS gösterimi | SDK ve eski demo | **Yok**: SDK ve eski SIMDIS demosu repoda/erişimde yok |

Görsel kurallar TULPAR 3 günlük demo planından (14.12.2026, s. 6–7) alınmıştır: koyu tema, monospace yazı, elle çizilmiş SVG, grafik kütüphanesi yok. Kartlar yalnız sözleşmede dondurulmuş yük alanlarını ve WP04'ün sonuç olaylarındaki alanları okur. WP04 alanları (`record_id`, `reason`, `signers`) sözleşme v0.2'de `REQUIRED_PAYLOAD`'a henüz girmedi; `tests/visual/test_panel_static.py` bunları `engine/crypto` ve `engine/evidence` kodundaki olay taslaklarıyla karşılaştırır, üretici değişirse test düşer. Panel imzayı yeniden doğrulamaz, yalnız sonucu gösterir. Gözlemci seçimi yalnız o gözlemcinin olaylarını gösterir ve topolojide/komut şeridinde onu vurgular; bir gözlemcinin sonucu başka satırlara kopyalanmaz.

## Dosyalar

| Yol | İçerik |
| --- | --- |
| [replay_reader.py](replay_reader.py) | `load_replay(path) -> ReplayView`, `ReplayError`. Zarf denetimi; `index_at`, `events_between` zaman indeksi; `run_id`, `run_end`. Dosyaya yazmaz |
| [t13.py](t13.py) | T13 kabul denetimi: olay türleri ve dondurulmuş yükler, platform × örnek anı, son pencere, `RunEnd` |
| [../panel/index.html](../panel/index.html) | Yerel dosya seçme, olay listesi, tür ve metin süzgeci, hata kutusu, TEST ONLY etiketi |
| [../panel/replay.js](../panel/replay.js) | Python okuyucusuyla aynı kuralları uygulayan tarayıcı ayrıştırıcısı |
| [../panel/state.js](../panel/state.js) | Ortak görüntü durumu: replay, imleç, gözlemci, yer imleri |
| [../panel/event_log.js](../panel/event_log.js) | Dosya seçme, olay listesi, süzgeçler ve sayfalama; içerik yalnız metin olarak yazılır |
| [../panel/timeline.js](../panel/timeline.js), [topology.js](../panel/topology.js), [commands.js](../panel/commands.js) | Üst şerit ve zaman kaydırıcısı, topoloji, komut şeridi |
| [../panel/runs.js](../panel/runs.js) | Koşu A = Koşu B rozeti: manifest dosyalarının karar özetlerini karşılaştırır |
| [../tools/package_panel.py](../tools/package_panel.py) | Paneli tek dosyalık çevrimdışı HTML'e paketler |
| [../tests/visual/](../tests/visual/) | Okuyucu, panel, eşlik ve paket testleri, [TEST ONLY verileri](../tests/visual/data/README.md) |

## Okuma kuralları

Alan adları ortak sözleşmeden (`engine.contracts.REPLAY_FIELDS`) gelir. Her satır tam olarak `seq, t, type, observer, subject, payload` alanlarını taşır. `seq` 0'dan başlar ve birer artar, `t` negatif olmayan tamsayıdır ve azalmaz, `observer` ve `subject` metin veya `null`, `payload` nesnedir. Boş, UTF-8 olmayan, bozuk JSON içeren veya sırasız bir dosya hiç açılmaz. Sorunlar satır numarasıyla gösterilir: en çok 20 sorun, fazlası varsa ardından "denetim durduruldu" notu. Satırlar yalnız `\n`, `\r\n` ve `\r` ile ayrılır; JSON metninde geçerli olan U+2028, U+2029 ve U+0085 satır sonu sayılmaz. Baştaki tek BOM atılır. Yalnız boşluk ve sekme içeren satır boş satırdır.

Python okuyucusu ve panel bu kuralları aynı biçimde uygular. Ortak vakalar [parity_cases.js](../tests/visual/parity_cases.js) dosyasındadır: Python tarafını `test_parity.py` çalıştırır; tarayıcı tarafı için [parity.html](../tests/visual/parity.html) yerel bir sunucu üzerinden açılır ve başlıkta `PARITY PASS n/n` görülür. Repoda JavaScript test çalıştırıcısı olmadığından tarayıcı tarafı el denetimidir. JSON ayrıştırıcının kendi hata metni iki ortamda farklı olabilir; satır numarası ve "geçersiz JSON" öneki aynıdır. Panel dosyayı katı UTF-8 ile çözer ve her seçimden sonra dosya alanını sıfırlar; aynı dosya düzenlenip yeniden seçildiğinde yeniden okunur. Okuyucu olay türü listesini ve payload alanlarını denetlemez; bunu T13 denetimi yapar. Dosya adında `TEST_ONLY` veya `INCOMPLETE` geçiyorsa ya da `RunEnd.status` `INCOMPLETE` veya `TEST ONLY` içeriyorsa görünüm TEST ONLY olarak etiketlenir.

## Çalıştırma

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pytest tests/visual
.venv\Scripts\python.exe -m viewer tests/visual/data/valid_small.TEST_ONLY.jsonl
# T13: gerçek replay ve senaryo dosyasıyla
.venv\Scripts\python.exe -m viewer.t13 <replay.jsonl> <scenario.json>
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

## Gerçek replay ile doğrulama (geliştirme)

WP01, WP02 ve WP03 dalları `main`'e girmeden tam bir koşu, dallar ayrı bir klasörde birleştirilerek üretilebilir; repo ve dallar değişmez. `main`'in kopyasına `engine/sim`, `engine/__main__.py`, `data/scenario.json` (WP02), `engine/security`, `data/policy.json`, `data/adversary.json` (WP01) ve `engine/mission`, `data/observations.json`, `data/operator_cards.json` (WP03) eklenir; ardından o klasörde `python tools/make_keys.py` ve `python tools/run_twice.py` çalıştırılır. `out/a` ve `out/b` içinde replay ile manifest oluşur: replay "Replay dosyası" alanından, iki manifest "Manifest(ler)" alanından seçilir. WP03 gözlemlerindeki `profile` ve `modality` alanları WP01 politikasıyla uyuşmadığı sürece koşu durur (WP04 teslim notu); denemede bu alanlar yalnız geçici kopyada silinir.

Yalnız WP02 ile eksik bir replay şöyle üretilir:

```powershell
git archive origin/feature/simulation-engine -o sim.tar
# sim.tar ayrı bir klasöre açılır; isteğe bağlı olarak data/ altına diğer dalların girdi dosyaları kopyalanır
python -m engine run --out <klasör> --allow-incomplete
.venv\Scripts\python.exe -m viewer.t13 <klasör>\replay.INCOMPLETE.jsonl <sim klasörü>\data\scenario.json
```

Çıktı `INCOMPLETE / TEST ONLY` durumundadır ve panelde TEST ONLY etiketiyle açılır; final koşu yerine geçmez. `tests/visual/test_t13.py` gerçek replay testini `TULPAR_REPLAY` ve `TULPAR_SCENARIO` ortam değişkenleri verildiğinde çalıştırır.
