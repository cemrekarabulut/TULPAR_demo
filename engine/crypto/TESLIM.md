# WP04 · Kripto, kanıt ve audit

Sorumlu Çağlar. [Sözleşme v0.3](../../docs/contract.md) ile gerçek koşu, kanıt deposu, imza doğrulama ve iki koşu karşılaştırması birlikte çalışır.

## Çalıştırma

```bash
python -m pip install -r requirements.txt
python tools/make_keys.py              # keys/: açık anahtarlar ve girdilerin imzaları
python -m pytest tests/crypto tests/evidence tests/integration
python -m engine run --out out/a
python tools/run_twice.py              # T01; iki run da COMPLETE olmalı
```

İmzalanacak içerik değişince `make_keys` çalıştırılır. `runner.run()` başlangıçta `engine.evidence.reset()` çağırır. Yalnızca politika eşiğini değiştiren T15 aynı imzaları kullanır.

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

## Entegrasyon

| Konu | Durum |
| --- | --- |
| `SetupError` ve run başında kanıt deposu | `load_modules` `SetupError`'ı eksik modül sayar; CLI `HATA:` satırı ve 2 çıkış koduyla durur; `run()` başında `engine.evidence.reset()` çağrılır; girdi okunurken çıkan `OSError` de `HATA:` olur |
| WP03 sensör alanları | Gözlemlerde `profile` ve `modality` yazılmaz; WP01 bunları `policy.json`'dan alır. Uyumsuzluk sayısı 0 |
| T05'in gerçek run'da görünmesi | `adversary.json`'da UAV-11, UAV-3 adına kendi anahtarıyla imzalı `OBS-0027` kaydını gönderir (`signedBy`). 19 alıcının hepsi `RecordRejected` (`bad-signature`) yazar, UAV-3 Trusted kalır (`test_t05_forged_signature_is_rejected_everywhere_and_makes_no_f3`) |

## Kanıt ve kurulum

- Sözleşme v0.3 uyarınca `reconcile` eşi alır ve `DigestMismatch`/`PullDone` öznesi eştir; evidence olaylarının yükleri dondurulmuştur.
- Windows liboqs, WSL, T01 ve T15 adımları [gösterim rehberinde](../../DEMO_RUNBOOK.md) bulunur.
