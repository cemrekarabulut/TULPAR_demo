# Ortak sözleşme v0.2

Bu sürüm, WP02 runner'ının (`033f1ee`) ve WP01 güvenlik paketinin (`4b0755e`) zaten kullandığı arayüzü yazılı hâle getirir. Diğer paketlere getirdiği yeni kurallar `SetupError`, `engine.evidence.reset()` ve imzalama bölümündeki girdi alanlarıdır (`signedBy`, `signers`). Kod karşılığı [`engine/types.py`](../engine/types.py), [`engine/contracts.py`](../engine/contracts.py) ve [`schemas/`](../schemas/), testi [`tests/integration/test_shared_contract.py`](../tests/integration/test_shared_contract.py).

Değişiklik kuralı: üretici ve tüketici aynı PR'da birlikte günceller. Replay şemasındaki değişiklik Çağlar ve Berkan'ın onayını ister. Yazma sahibi Özgür'dür.

## Pencere akışı

Her pencere kapanışında runner aşamaları sırayla bütün gözlemciler için çalıştırır:

1. **Freeze:** `verify_command`, `verify_record`, `ingest` / `reconcile`, `snapshot`
2. **Observation:** geç kanıt varsa `reassess`, sonra `assess_observation`
3. **Security:** `assess_security`
4. **Apply:** `evaluate_mission`, LSC kararı, `apply_lsc_result`

Run sonunda bir kez `write_audit` çağrılır. Pencere 5000 ms'dir; sınırdaki an sonraki pencereye aittir.

## İşlevler

Her paket işlevlerini paket düzeyinde sunar (ör. `from engine.crypto import verify_record`).

| Paket (sahip) | İşlev | Sonuç alanları ve okuyan |
| --- | --- | --- |
| `engine.crypto` (Özgür) | `load_key_context(keys_dir)` | anahtar bağlamı; yalnız diğer crypto çağrılarına verilir. Hazırlık eksikse `SetupError` |
| | `verify_record(record, key_context)` | `VerificationResult`: `valid`, `events` (runner); `record_id` (WP01). `events` yalnız geçersiz kayıtta `RecordRejected` içerir |
| | `verify_command(card, key_context)` | `VerificationResult`: `valid`, `events` (runner); `command_id`, `signers` (WP03 için). `events` tam olarak bir `CommandVerified` veya `CommandRejected` içerir |
| `engine.evidence` (Özgür) | `ingest(observer, pairs)` | `EvidenceDelta`: `affected_windows`, `events` (runner) |
| | `snapshot(observer, window)` | `EvidenceSnapshot`: `digest`, `records` (runner); `observer`, `window`, `records` (WP01) |
| | `reconcile(observer, peer_digest, pairs)` | `EvidenceDelta`: `affected_windows`, `events` (runner) |
| `engine.security` (Berra) | `assess_observation(snapshot, prior_state, policy)` | `state`, `events` (runner) |
| | `assess_security(snapshot, observation, prior_state, policy)` | `state`, `events` (runner) |
| | `reassess(snapshot, affected_windows, prior_history, policy)` | `observation_state`, `security_state`, `events` (runner) |
| `engine.mission` (Cemre) | `evaluate_mission(context, commands, prior_task_state)` | `state`, `lsc_requests`, `events` (runner) |
| | `apply_lsc_result(task_state, lsc_result)` | `state`, boş `lsc_requests`, `events` (runner) |
| `engine.audit` (Özgür) | `write_audit(events, input_files, metadata, out_dir)` | `AuditResult`. Runner yalnız `manifest.json` ve `decision_digest.txt`'yi yayımlar |

- `pairs`, `(kayıt gövdesi, VerificationResult)` çiftleridir. `snapshot().records` aynı çiftleri, gövde içeriği değişmeden döndürür.
- `affected_windows`, eklenen kayıtların kendi zamanından (`t`) hesaplanan pencerelerdir, varış zamanından değil; aynı kaydın ikinci kopyası pencere üretmez.
- `commands`, `(DeliveredCommand, VerificationResult)` çiftleridir; görev modülüne yalnız geçerli komutlar gelir. `context` runner'daki `MissionContext`'tir.
- LSC isteği: `{request_id, platform_id, waypoint: {x_cm, y_cm, z_cm}, speed_cmps}`; sayılar tamsayı. `platform_id` gözlemcinin kendisidir. Reddedilen isteği runner yinelemez; görev modülü sonraki pencerede yeniden ister.
- İlk pencerede `prior_state` ve `prior_task_state` `None`'dır; `prior_history` boş bir demettir.
- Karar özetine `run_id`, dosya yolları ve imza baytları girmez. `out_dir` run'ın geçici klasörüdür; yolu manifest'e yazılmaz.
- Bir paket gerçek run'a hazır değilse (ör. anahtar klasörü yok) `engine.contracts.SetupError` fırlatır. Runner bunu `load_key_context` sırasında eksik modül gibi ele alır: `--allow-incomplete` ile paketi atlayıp eksiklere yazar, aksi halde run'ı başlatmaz. Run sırasında çıkan `SetupError` (ör. girdisi değişmiş kayıt) run'ı durdurur; CLI bunu da `HATA:` satırıyla göstermelidir.
- Kanıt deposu süreç içinde tutulur. Aynı süreçte yeni run'dan önce `engine.evidence.reset()` çağrılır; çağrılmazsa depo, bir gözlemcinin görünüm penceresi geriye gittiği anda `EvidenceStoreError` verir. CLI her run'ı yeni süreçte açtığı için etkilenmez.

## Olaylar

Modüller `{type, observer?, subject?, payload?}` taslağı döndürür; `seq` ve `t` değerlerini yalnız runner'ın yazıcısı verir. Her paket yalnız kendi olay türlerini yazar. `evidence` üreticisi WP04'ün iki paketini kapsar: runner, `engine.crypto`'nun ret ve komut doğrulama olaylarını da bu adla yazar.

| Üretici | Olay türleri |
| --- | --- |
| sim (Çağlar) | `PlatformSample`, `LinkChange`, `SatcomState`, `CommandIssued`, `CommandDelivered`, `LscDecision`, `RunEnd` |
| evidence (Özgür: crypto ve evidence) | `RecordAccepted`, `RecordRejected`, `DigestMismatch`, `PullDone`, `CommandVerified`, `CommandRejected` |
| security (Berra) | `LlrUpdate`, `ClaimClass`, `ChannelState`, `TrustState`, `HistoryCorrection` |
| mission (Cemre) | `CommandApplied`, `TaskStatus` |

Replay satırı `{seq, t, type, observer, subject, payload}` biçimindedir ([şema](../schemas/replay_event.schema.json)). v0.1'de yalnız sim olaylarının payload alanları dondurulmuştur; diğerlerini sahipleri dondurur.

## Girdiler

| Dosya | Sahip | Şema |
| --- | --- | --- |
| `data/scenario.json` | Çağlar | WP02 yükleyicisi; `time.window_ms` 5000 olmalı |
| `data/observations.json` | Cemre | [kayıt şeması](../schemas/record.schema.json) |
| `data/adversary.json` | Berra | [kayıt şeması](../schemas/record.schema.json) |
| `data/operator_cards.json` | Cemre | [komut kartı şeması](../schemas/operator_card.schema.json) |
| `data/policy.json` | Berra | nesne; içeriği WP01 doğrular. `windowMs` 5000 olmalı |

Girdi dosyaları kaynak olayları taşır, beklenen sonuçları taşımaz. Fazladan alanlar sahibinin modülüne olduğu gibi geçer. Kayıttaki `profile` ve `modality`, `policy.json` içindeki o gözlemcinin profiliyle aynı olmalı ya da hiç yazılmamalıdır; WP01 uyuşmayan kaydı reddeder ve run durur.

## İmzalama (v0.2)

- Girdi dosyalarında imza yoktur. `python tools/make_keys.py` her platform ve her operatör (`OP-1`, `OP-2`; `engine.types.OPERATORS`) için yeni bir ML-DSA-87 anahtar çifti üretir; her kaydı kaynağı (`observer`) adına, her komut kartını kartta beyan edilen operatörler adına imzalar. `keys/` klasörüne yalnız açık anahtarlar ve imzalar yazılır; gizli anahtarlar diske yazılmaz. İki dosya aynı anahtar üretimine bağlıdır; karışırsa `load_key_context` `SetupError` verir.
- Run sırasında `verify_record` ve `verify_command` imzayı kaydın veya kartın içerik kimliğiyle bulur ve gerçekten doğrular. Runner'a imza adımı eklenmez. İmza baytları replay'e ve karar özetine girmez.
- Kayıt kimliği, kanonik JSON'un (sıralı anahtar, boşluksuz, UTF-8, ondalık sayı yok) etki alanı ayrımlı SHA-256 özetinin ilk 128 bitidir. Aynı `obsId`'yi taşıyan iki farklı kayıt (F3) ayrı kimlik alır.
- Saldırgan kaydı `signedBy` ile başka bir kimliğin anahtarıyla imzalanır ama kaynağı adına eklenir. Doğrulama `signedBy` alanını okumaz; imza gerçekten düşer (`bad-signature`).
- Her komutu iki farklı operatör imzalamalıdır (plan T08). `signers` zorunludur ve yalnız operatörlerden oluşur. Tek imzalı kart (`insufficient-signers`), aynı operatörün iki kez yazıldığı kart (`duplicate-signer`), imzadan sonra içeriği değişmiş kart (`bad-signature`) ve platform ya da listede olmayan imzacı (`unknown-signer`) reddedilir. Komut imzaları `commandId` ile bulunur. Görev modülüne yalnız bu denetimden geçmiş kartlar gelir.
- Girdi dosyası değişince `python tools/make_keys.py` yeniden çalıştırılır. İmzası bulunamayan kayıt ya da imza tablosunda olmayan `commandId` run'ı `KeyContextError` (`SetupError`) ile durdurur; imzalandıktan sonra değişen kart ise reddedilir.

## Açık kararlar

1. **Evidence, security ve mission olay yükleri:** sahipleri dondurur.
2. **`commonCause` kaynağı ve durum adları** (`Normal` / `OK`, `Probation`): Berra ve Cemre.
3. **`recipients` kalıcı erişim kapsamı mı?** WP02 varsayımı: evet.
4. **`DigestMismatch` olayında eş kimliği:** `reconcile` şu an eşin kimliğini almıyor.

Runner tarafında bekleyen (WP02): `engine/sim/ports.py` içindeki `load_modules`, `SetupError`'ı yukarıdaki kurala göre karşılamalı (`tests/integration/test_shared_contract.py` denetler); `engine/__main__.py` run sırasında çıkan `SetupError`'ı da `HATA:` olarak göstermeli. İsteğe bağlı: `run()` başında `engine.evidence.reset()`.

[Repo ana sayfası](../README.md) · [Geliştirme yapısı](development.md)
