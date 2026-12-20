# Ortak sözleşme v0.1

Bu sürüm, WP02 runner'ının (`033f1ee`) ve WP01 güvenlik paketinin (`4b0755e`) zaten kullandığı arayüzü yazılı hâle getirir. Tek yeni kural `SetupError`'dır (aşağıda). Kod karşılığı [`engine/types.py`](../engine/types.py), [`engine/contracts.py`](../engine/contracts.py) ve [`schemas/`](../schemas/), testi [`tests/integration/test_shared_contract.py`](../tests/integration/test_shared_contract.py).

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
- Bir paket gerçek run'a hazır değilse (ör. anahtar klasörü yok) `engine.contracts.SetupError` fırlatır. Runner bunu eksik modül gibi ele alır: `--allow-incomplete` ile paketi atlayıp eksiklere yazar, aksi halde run'ı başlatmaz.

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

Girdi dosyaları kaynak olayları taşır, beklenen sonuçları taşımaz. Fazladan alanlar sahibinin modülüne olduğu gibi geçer.

## Açık kararlar (v0.2)

1. **İmzalama:** runner'da imza adımı yok (WP02 açık konu 5). Kayıt ve komutların nerede imzalanacağı Özgür ve Çağlar'ın kararıdır.
2. **Komut kartında imzacı alanları** ve iki farklı operatör imzası (T08): Cemre ve Özgür.
3. **Evidence, security ve mission olay yükleri:** sahipleri dondurur.
4. **`commonCause` kaynağı ve durum adları** (`Normal` / `OK`, `Probation`): Berra ve Cemre.
5. **`recipients` kalıcı erişim kapsamı mı?** WP02 varsayımı: evet.
6. **`DigestMismatch` olayında eş kimliği:** `reconcile` şu an eşin kimliğini almıyor.

Runner tarafında bekleyen: `engine/sim/ports.py` içindeki `load_modules`, `SetupError`'ı yukarıdaki kurala göre karşılamalı (WP02). `tests/integration/test_shared_contract.py` bunu denetler.

[Repo ana sayfası](../README.md) · [Geliştirme yapısı](development.md)
