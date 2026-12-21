# Geliştirme yapısı

Çağlar, WP01–WP05 ve sözleşme bakımından sorumludur. Üretici, tüketici, JSON şeması ve testleri aynı değişiklikte güncelleyin. Karar değişikliklerini [sözleşmede](contract.md) kayıt altına alın.

## Çalışan sistem

| Yol | Görev |
| --- | --- |
| `engine/types.py`, `engine/contracts.py`, `schemas/` | Olay tipleri, zorunlu alanlar, iç yükler ve değer kümeleri |
| [WP02](../engine/sim/TESLIM.md) | Saat, giriş, BFS erişimi, SATCOM, LSC, runner ve tek replay yazıcısı |
| [WP04](../engine/crypto/TESLIM.md) | ML-DSA-87, kanıt deposu, eşler arası uzlaştırma ve audit |
| [WP01](../engine/security/TESLIM.md) | Kök katkıları, LLR, sınıf, kanal, güven ve geçmiş düzeltmesi |
| [WP03](../engine/mission/TESLIM.md) | Komut süresi, görev geçişleri, LSC istekleri, gözlem üreteci |
| [WP05](../viewer/README.md) | JSONL okuyucu, T13, tek HTML, yerel ASI ve SIMDIS oynatıcısı |
| `data/` | Tek takvim ve sentetik kaynak kayıtları. Beklenen kararlar testlerde kalır |
| `fixtures/`, `tests/` | Test girdileri, birim ve gerçek entegrasyon kontrolleri |

Python 3.12, tek süreç ve tek iş parçacığı kullanılır. Her 5 saniyelik yarı açık pencereden sonra bütün gözlemcilerde sırasıyla Freeze, Observation, Security ve Apply tamamlanır. Bağlantı takvimi erişimi belirler. İlk dağıtım hedefleri `recipients` ile sınırlıdır. Bağlantı yeniden kurulduğunda eşler sakladıkları bütün kayıtları paylaşır.

Gözlemleri `python -m tools.gen_observations` ile üretin. Profil ve modalite politikadan gelir. Kayıt veya kart değişince `python tools/make_keys.py` ile imzaları yenileyin. Çalışma dizini depo kökü olmalı. `engine/` içinden betik çalıştırmak Python'un `types` modülünü gölgeleyebilir.

## Kontrol sırası

1. [Sunum rehberindeki](../DEMO_RUNBOOK.md) kurulumu yapın. `python tools/run_twice.py` ve `python tools/run_threshold.py` ile referansı ve varyantı üretin.
2. `TULPAR_REPLAY=out/a/replay.jsonl` ve `TULPAR_SCENARIO=data/scenario.json` ortam değişkenleriyle `python -m pytest -rs` çalıştırın. İki yol olmadan T13'ün dış replay testi atlanır.
3. `python -m viewer.t13 out/a/replay.jsonl data/scenario.json` ile olay dizisini denetleyin. `tests/integration/test_plan_scenes.py` kendi anahtarlarını geçici dizinde üretir ve gerçek modülleri yükler.
4. `python tools/package_panel.py` ile paketi yeniden üretin. Windows'ta SDK derlemesinden sonra `node tests/visual/offline.cjs` ile T14 ve X05'i çalıştırın. Node ve Playwright yalnız tarayıcı testi içindir.
5. `python scripts/check_docs.py` ve `git diff --check` çalıştırın. SDK, özel anahtar, koşu çıktısı veya derleme dosyası eklemeyin.

`--allow-incomplete` yalnız geliştirme içindir. Eksik aşama atlanır. Eksik koşunun dosya adı `replay.INCOMPLETE.jsonl` olur ve bu koşu kabul kanıtı sayılmaz. `tests/security/wp02_contract.py` içindeki dar kapsamlı test karşılıkları da gerçek koşuya girmez.

[Repo ana sayfası](../README.md) · [Katkı rehberi](../CONTRIBUTING.md)
