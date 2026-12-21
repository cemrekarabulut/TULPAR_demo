# WP04 teslim notu: Crypto, Evidence & Integration (Özgür)

Dal `feature/evidence-crypto`, tabanı `main` (`33d5d54`: ortak sözleşme ve WP05). Sözleşme sürümü 0.2 ([docs/contract.md](../../docs/contract.md)).

**Durum:** `engine.crypto`, `engine.evidence`, `engine.audit`, `tools/make_keys.py` ve `tools/run_twice.py` çalışıyor. Beş paket birleşik kopyada gerçek kodla birlikte çalıştı: run COMPLETE bitti, planın 4–6. sayfalarındaki 18 sahnenin hepsi beklenen sonucu verdi, T01 geçti, eşik değişimi (canlı an) sonucu değiştirdi ve WP05 görüntüleyicisi replay'i açtı. Bunun için WP03'ün gözlem dosyasındaki `profile` ve `modality` alanlarının WP01 politikasıyla uyuşması gerekiyor (aşağıda).

## Çalıştırma

```bash
python -m pip install -r requirements.txt
python tools/make_keys.py              # keys/: açık anahtarlar ve girdilerin imzaları
python -m pytest tests/crypto tests/evidence tests/integration
python -m engine run --out out/a       # bütün paketler birleşince
python tools/run_twice.py              # T01; iki run da COMPLETE olmalı
```

Girdi dosyaları değişince `make_keys` yeniden çalıştırılır. Aynı süreçte ikinci run'dan önce `engine.evidence.reset()` çağrılmalıdır; çağrılmazsa depo hata verir. CLI her run'ı yeni süreçte açtığı için etkilenmez.

## Dosyalar

| Yol | İşlev |
| --- | --- |
| `engine/crypto/` | Kanonik JSON ve kayıt kimliği, anahtar klasörü, ML-DSA-87 doğrulaması, imzalama (yalnız araç ve testler) |
| `engine/evidence/` | Gözlemci başına yerel kanıt deposu, görünüm ve uzlaştırma |
| `engine/audit/` | Manifest ve karar özeti |
| `tools/make_keys.py`, `tools/run_twice.py` | Anahtar üretimi ve imzalama; iki run karşılaştırması (T01) |
| `fixtures/wp04.py`, `fixtures/liboqs.py` | Testler için gerçek anahtarlı sentetik kayıt ve kartlar; liboqs yoksa testleri gerekçesiyle atlama |
| `tests/crypto/`, `tests/evidence/`, `tests/integration/test_audit.py`, `tests/integration/test_wp04_pipeline.py` | Paket ve entegrasyon testleri |
| `tests/integration/test_plan_scenes.py` | X04: gerçek modüllerle tam run ve planın 18 sahnesi; bütün paketler ve girdiler yoksa atlanır |

## Tasarım kararları

- **İmza:** liboqs-python 0.17.0 ile ML-DSA-87 (FIPS 204). Bağlam dizgileri `TULPAR-DEMO record v1` ve `TULPAR-DEMO command v1`; kayıt imzası komut imzası yerine geçemez. İmzalama rastgeleleştirilmiştir, aynı içerik her seferinde başka imza alır.
- **İmzanın yeri:** Runner'da imza adımı olmadığı için imzaları `make_keys` run'dan önce atar; run sırasında her imza gerçekten doğrulanır. Ağ modeli mesaj boyutunu kullanmadığı için imzanın mesajın içinde taşınmaması sonucu değiştirmez. Gizli anahtarlar diske yazılmaz. Açık anahtar ve imza dosyaları aynı anahtar üretimine bağlıdır; karışırsa run başlamaz.
- **Operatörler (T08):** Her komutu iki farklı operatör imzalamalıdır; yalnız `OP-1` ve `OP-2` imzalayabilir (`engine.types.OPERATORS`, WP03'ün listesiyle aynı). Tek imza, aynı operatörün iki imzası ve imzadan sonra değiştirilmiş içerik reddedilir. Komut imzaları `commandId` ile bulunur.
- **liboqs yoksa:** liboqs-python'un `SystemExit`'i `ImportError`'a çevrilir; runner eksik bağımlılığı açıkça bildirir, testler gerekçesiyle atlanır.
- **Kayıt kimliği:** Kanonik JSON'un etki alanı ayrımlı SHA-256 özetinin ilk 128 biti. İmzayı içermez; anahtarlar yenilense de kimlik ve karar özeti aynı kalır.
- **Doğrulama önbelleği:** Anahtar bağlamına aittir; aynı içerik bir run'da bir kez doğrulanır.
- **Kanıt deposu:** Yalnız büyür; geçersiz kayıt girmez; ikinci kopya pencere üretmez; görünüm salt okunurdur, girdiyle eşittir ve özeti geliş sırasından bağımsızdır. `reset()` olmadan yeni run'a geçilirse hata verir.
- **Karar özeti:** Evidence, security ve mission olayları ile `LscDecision`; her olaydan `t`, `type`, `observer`, `subject`, `payload`. `seq`, `run_id`, dosya yolları ve imza baytları dışarıdadır.

## Test sonuçları (21.12.2026)

Linux, Python 3.12, pytest 9.1.1, liboqs 0.17.0.

| Kapsam | Komut | Sonuç |
| --- | --- | --- |
| Bu dal | `python -m pytest tests` | 162 geçti, 31 atlandı (WP05'in testleri dahil; WP01, WP02, WP03 dalda yok) |
| main + WP01 + WP02 + WP03 + WP04 birleşik, WP02 ekiyle, `keys/` yok | `python -m pytest tests` | 422 geçti. Hatalar: `test_out_must_be_a_folder` (WP02, Linux), `test_record_sensor_fields_match_policy` (WP03 verisinde 82 uyumsuzluk) ve aynı veri yüzünden `test_plan_scenes.py`'nin 11 testi. Ek olmadan 6 WP02 testi daha `KeyContextError` alıyor |
| Aynısı, WP03 gözlemlerinden `profile`/`modality` çıkarılmış yerel kopyayla | `python -m pytest tests` | 432 geçti; plan sahnelerinin 11 testi geçti. Kalan: WP02'nin Linux testi ve WP03'ün iki üreteç testi (yerel kopya üreteçle eşleşmediği için) |
| Gerçek tam run, aynı yerel kopyayla | `python tools/make_keys.py`, `python tools/run_twice.py`; RunId `TULPAR-DEMO-19` | İki run COMPLETE; karar özeti `f1ea171d…` iki run'da aynı, replay bayt düzeyinde aynı: T01 geçti. Sahte tek imzalı HOLD (DP2) her alıcıda reddedildi; DP1, DP3, DP4 iki operatörle doğrulandı |
| Canlı an (plan s. 7) | `policy.json` içinde Refuted eşiği −9000 | C1, 19 gözlemcide Refuted'dan Reported'a döndü (L = −8832); karar özeti değişti |
| WP05 görüntüleyicisi | `python -m viewer out/t01/a/replay.jsonl`, `python tools/package_panel.py` | Replay açıldı, TEST ONLY değil; tek dosyalık panel üretildi |

| Kabul | Nerede | Not |
| --- | --- | --- |
| T08 | `tests/crypto`, gerçek run | İki farklı operatör geçer; tek imza, aynı operatörün iki imzası ve değiştirilmiş içerik reddedilir. Gerçek run'da DP2 her alıcıda reddedildi |
| T07 (depo) | `tests/evidence`, pipeline | Geç kayıt pull ile eski penceresiyle girer, eski kayıtlar korunur. `HistoryCorrection` WP01'in |
| T05 (destek) | `tests/crypto`, pipeline | Sahte imza gerçek doğrulamada her alıcıda düşer; F3 çifti ikisi de geçerli kalır |
| T01 | pipeline, `tools/run_twice.py` | İki COMPLETE run, aynı özet ve aynı replay (WP03 verisi yerelde düzeltilerek). Yeni anahtarlarla da aynı özet |
| X01, X04 | `tests/integration` | Sözleşme testi; `test_plan_scenes.py` gerçek modüllerle tam run'ı plana karşı denetler; `run_twice` eksik modüllü run'ı kabul etmez |

## Diğer paketlerden beklenenler

| Kişi | Gereken |
| --- | --- |
| Çağlar | `engine/sim/ports.py` içindeki `load_modules`, `SetupError`'ı eksik modül gibi karşılamalı (9 satırlık ek; `test_runner_treats_setup_error_as_missing_module` denetler). `engine/__main__.py` run sırasında çıkan `SetupError`'ı `HATA:` olarak göstermeli. İsteğe bağlı: `run()` başında `engine.evidence.reset()`. Ayrıca `test_out_must_be_a_folder` Linux'ta `NotADirectoryError` alıyor |
| Cemre | Gözlemlerdeki `profile` ve `modality`, `policy.json` içindeki o gözlemcinin profiliyle aynı olmalı ya da yazılmamalı. Şu an 82 uyumsuzluk var (ör. IR sensörlü UAV-3 için `EO`, `RADAR`/`Radar` farkı); WP01 bunları reddettiği için gerçek run durur. `test_record_sensor_fields_match_policy` listeyi verir. Kartlardaki `signers` alanı ve operatör listesi sözleşmeyle uyumlu |
| Berra | T05'in gerçek run'da görünmesi için `adversary.json`'a `signedBy` alanlı bir sahte kayıt (isteğe bağlı) |

## Bilinen eksikler

- `DigestMismatch` olayında eş kimliği yok; runner `reconcile`'a vermiyor.
- Evidence olaylarının yük alanları şemada henüz dondurulmadı.
- Windows'ta liboqs kurulumu denenmedi (Git, CMake ve C derleyicisi gerekir).
