# Ortak sözleşme v0.3

v0.2, WP02 runner'ının ve WP01 güvenlik paketinin kullandığı arayüzü yazılı hâle getirmişti. v0.3, v0.2'nin açık kararlarını kapatır ve bütün olay yüklerini dondurur ([Kararlar](#kararlar-v03)). Kod karşılığı [`engine/types.py`](../engine/types.py), [`engine/contracts.py`](../engine/contracts.py) ve [`schemas/`](../schemas/), testi [`tests/integration/test_shared_contract.py`](../tests/integration/test_shared_contract.py).

Değişiklik kuralı: üretici, tüketici, şema ve testler aynı değişiklikte birlikte güncellenir. Demo artık tek sahiplidir (Çağlar); sözleşme ve şema değişikliği onun onayını ister. İlk yazarlar Git geçmişinde kayıtlıdır.

## Pencere akışı

Her pencere kapanışında runner aşamaları sırayla bütün gözlemciler için çalıştırır:

1. **Freeze:** `verify_command`, `verify_record`, `ingest` / `reconcile`, `snapshot`
2. **Observation:** geç kanıt varsa `reassess`, sonra `assess_observation`
3. **Security:** `assess_security`
4. **Apply:** `evaluate_mission`, LSC kararı, `apply_lsc_result`

Run sonunda bir kez `write_audit` çağrılır. Pencere 5000 ms'dir; sınırdaki an sonraki pencereye aittir.

## İşlevler

Her paket işlevlerini paket düzeyinde sunar (ör. `from engine.crypto import verify_record`).

| Paket | İşlev | Sonuç alanları ve okuyan |
| --- | --- | --- |
| `engine.crypto` | `load_key_context(keys_dir)` | anahtar bağlamı; yalnız diğer crypto çağrılarına verilir. Hazırlık eksikse `SetupError` |
| | `verify_record(record, key_context)` | `VerificationResult`: `valid`, `events` (runner); `record_id` (WP01). `events` yalnız geçersiz kayıtta `RecordRejected` içerir |
| | `verify_command(card, key_context)` | `VerificationResult`: `valid`, `events` (runner); `command_id`, `signers` (WP03 için). `events` tam olarak bir `CommandVerified` veya `CommandRejected` içerir |
| `engine.evidence` | `ingest(observer, pairs)` | `EvidenceDelta`: `affected_windows`, `events` (runner) |
| | `snapshot(observer, window)` | `EvidenceSnapshot`: `digest`, `records` (runner); `observer`, `window`, `records` (WP01) |
| | `reconcile(observer, peer, peer_digest, pairs)` | `EvidenceDelta`: `affected_windows`, `events` (runner). `DigestMismatch` ve `PullDone` olaylarının `subject` alanı `peer`'dir (v0.3) |
| `engine.security` | `assess_observation(snapshot, prior_state, policy)` | `state`, `events` (runner) |
| | `assess_security(snapshot, observation, prior_state, policy)` | `state`, `events` (runner) |
| | `reassess(snapshot, affected_windows, prior_history, policy)` | `observation_state`, `security_state`, `events` (runner) |
| `engine.mission` | `evaluate_mission(context, commands, prior_task_state)` | `state`, `lsc_requests`, `events` (runner) |
| | `apply_lsc_result(task_state, lsc_result)` | `state`, boş `lsc_requests`, `events` (runner) |
| `engine.audit` | `write_audit(events, input_files, metadata, out_dir)` | `AuditResult`. Runner yalnız `manifest.json` ve `decision_digest.txt`'yi yayımlar |

- `pairs`, `(kayıt gövdesi, VerificationResult)` çiftleridir. `snapshot().records` aynı çiftleri, gövde içeriği değişmeden döndürür.
- `affected_windows`, eklenen kayıtların kendi zamanından (`t`) hesaplanan pencerelerdir, varış zamanından değil; aynı kaydın ikinci kopyası pencere üretmez.
- Kayıt dağıtımı (v0.3): kayıt önce `recipients` alanındaki hedeflere push edilir; yolu olmayan hedef için gönderende bekler. Bir bağlantı yeniden kurulduğunda iki eş, depolarındaki **bütün** kayıtları birbirine sunar (`reconcile`); kanıt kümesi birleşmeyle büyür. Hiç kopmayan eşler uzlaştırma yapmaz.
- `commands`, `(DeliveredCommand, VerificationResult)` çiftleridir; görev modülüne yalnız geçerli komutlar gelir. `context` runner'daki `MissionContext`'tir.
- LSC isteği: `{request_id, platform_id, waypoint: {x_cm, y_cm, z_cm}, speed_cmps}`; sayılar tamsayı. `platform_id` gözlemcinin kendisidir. Reddedilen isteği runner yinelemez; görev modülü sonraki pencerede yeniden ister.
- İlk pencerede `prior_state` ve `prior_task_state` `None`'dır; `prior_history` boş bir demettir.
- Karar özetine `run_id`, dosya yolları ve imza baytları girmez. `out_dir` run'ın geçici klasörüdür; yolu manifest'e yazılmaz.
- Bir paket gerçek run'a hazır değilse (ör. anahtar klasörü yok) `engine.contracts.SetupError` fırlatır. Runner bunu `load_key_context` sırasında eksik modül gibi ele alır: `--allow-incomplete` ile paketi atlayıp eksiklere yazar, aksi halde run'ı başlatmaz. Run sırasında çıkan `SetupError` (ör. girdisi değişmiş kayıt), girdi okuma hatası (`OSError`) ve yüklenemeyen bağımlılık (ör. derlenmemiş liboqs, `ImportError`) run'ı durdurur; CLI bunları `HATA:` satırı ve çıkış kodu 2 ile gösterir.
- Kanıt deposu süreç içinde tutulur. Runner her run'ın başında `engine.evidence.reset()` çağırır; çağrılmasaydı depo, bir gözlemcinin görünüm penceresi geriye gittiği anda `EvidenceStoreError` verirdi.

## Olaylar

Modüller `{type, observer?, subject?, payload?}` taslağı döndürür; `seq` ve `t` değerlerini yalnız runner'ın yazıcısı verir. Her paket yalnız kendi olay türlerini yazar. `evidence` üreticisi WP04'ün iki paketini kapsar: runner, `engine.crypto`'nun ret ve komut doğrulama olaylarını da bu adla yazar.

| Üretici | Olay türleri |
| --- | --- |
| sim (Çağlar) | `PlatformSample`, `LinkChange`, `SatcomState`, `CommandIssued`, `CommandDelivered`, `LscDecision`, `RunEnd` |
| evidence (Özgür: crypto ve evidence) | `RecordAccepted`, `RecordRejected`, `DigestMismatch`, `PullDone`, `CommandVerified`, `CommandRejected` |
| security (Berra) | `LlrUpdate`, `ClaimClass`, `ChannelState`, `TrustState`, `HistoryCorrection` |
| mission (Cemre) | `CommandApplied`, `TaskStatus` |

Replay satırı `{seq, t, type, observer, subject, payload}` biçimindedir ([şema](../schemas/replay_event.schema.json)). v0.3'te her türün asgari payload alanları dondurulmuştur (`REQUIRED_PAYLOAD`); fazla alan serbesttir. Alanlar 19 platformluk gerçek koşudaki yüklerden alınmıştır:

| Tür | Dondurulmuş payload alanları |
| --- | --- |
| `RecordAccepted` | `record_id`, `obs_id`, `window`, `via` (`push` veya `pull`); `subject` kaydın kaynağı |
| `RecordRejected` | `record_id`, `obs_id`, `reason` (ör. `bad-signature`) |
| `DigestMismatch` | `local_digest`, `peer_digest`; `subject` eş |
| `PullDone` | `offered`, `added`, `affected_windows`; `subject` eş |
| `CommandVerified` | `command_id`, `signers` |
| `CommandRejected` | `command_id`, `reason`, `signers` |
| `LlrUpdate` | `window`, `old`, `new`, `llr`, `class`, `thresholds`, `positive`, `negative`, `n_positive`, `n_negative`, `m_positive`, `m_negative`, `contributions` |
| `ClaimClass` | `window`, `old`, `new`, `llr`, `thresholds`, `reason` |
| `ChannelState` | `window`, `channel`, `old`, `new`, `reason`, `evidence` |
| `TrustState` | `window`, `old`, `new`, `reason`, `proof` |
| `HistoryCorrection` | `window`, `affected_window`, `kind` (`claim`, `channel` veya `trust`), `old`, `new`, `reason`; güven düzeltmesinde `proof` |
| `CommandApplied` | `command_id`, `recipient`, `window`, `stage`, `action`, `delivered_ms` |
| `TaskStatus` | `task_id`, `recipient`, `window`, `previous`, `status`, `reason`, `command_id`; isteğe bağlı `lsc_reasons` |
| `RunEnd` | `run_id`, `scenario_id`, `status`, `missing`, `windows`, `undelivered_commands`, `undelivered_records` |

Durum adları sabittir (`PAYLOAD_VALUES`): güven `Trusted`, `Watch`, `Restricted`, `Quarantined`; kanal `Normal`, `Flagged`, `Limited`; iddia sınıfı `Reported`, `Corroborated`, `Confirmed`, `Refuted`, `Contested`, `Retracted`, `Unknown`. Sim türlerinin alanları v0.1'deki gibidir.

### Görüntüleyicinin okuduğu iç alanlar

v0.3 karar 9 kapsamında `LlrUpdate` ve `ClaimClass` sayısal `llr` ile `thresholds.{corroborated,confirmed,refuted}` taşır. `contributions[]` öğesindeki `root` ve `records` metin dizileri, `llr` tamsayı, `modality` metin veya null olur. `HistoryCorrection.kind=claim` için `old` ve `new` bir iddia yoksa null, varsa en az `llr`, `class` ve `contributions` içeren özetlerdir. Kanal düzeltmesinde `channel` bulunur. Panel geç kanıtı olayın `t` anında gösterir. Önceki ana dönünce eski kayıt görünür. Şema, Python denetimi ve [iç alan testleri](../tests/integration/test_payload_details.py) aynı biçimi kullanır.

`RunEnd.run_id` her iki görüntüleyicide kaynak kimliktir. A/B rozeti audit dosyalarının değerlerini karşılaştırır. Salt metin özetinde RunId ve durum bulunmadığı için panel onu ayrıca belirtir. SIMDIS için ara dosya ve görüntü komutları [WP05 rehberinde](../viewer/README.md) tanımlanır.

## Girdiler

| Dosya | Sahip | Şema |
| --- | --- | --- |
| `data/scenario.json` | WP02 | WP02 yükleyicisi; `time.window_ms` 5000 olmalı |
| `data/observations.json` | WP03 (`tools/gen_observations.py` üretir) | [kayıt şeması](../schemas/record.schema.json) |
| `data/adversary.json` | WP01 | [kayıt şeması](../schemas/record.schema.json) |
| `data/operator_cards.json` | WP03 | [komut kartı şeması](../schemas/operator_card.schema.json) |
| `data/policy.json` | WP01 | nesne; içeriği WP01 doğrular. `windowMs` 5000 olmalı |

Girdi dosyaları kaynak olayları taşır, beklenen sonuçları taşımaz. Fazladan alanlar sahibinin modülüne olduğu gibi geçer. Kayıttaki `profile` ve `modality`, `policy.json` içindeki o gözlemcinin profiliyle aynı olmalı ya da hiç yazılmamalıdır; WP01 uyuşmayan kaydı reddeder ve run durur. `observations.json` bu alanları yazmaz. JSON, JSONL, JS, HTML ve CSS dosyaları her işletim sisteminde LF ile açılır (`.gitattributes`); manifest'teki girdi SHA-256 değerleri Windows ve Linux'ta aynıdır.

## İmzalama (v0.2)

- Girdi dosyalarında imza yoktur. `python tools/make_keys.py` her platform ve her operatör (`OP-1`, `OP-2`; `engine.types.OPERATORS`) için yeni bir ML-DSA-87 anahtar çifti üretir; her kaydı kaynağı (`observer`) adına, her komut kartını kartta beyan edilen operatörler adına imzalar. `keys/` klasörüne yalnız açık anahtarlar ve imzalar yazılır; gizli anahtarlar diske yazılmaz. İki dosya aynı anahtar üretimine bağlıdır; karışırsa `load_key_context` `SetupError` verir.
- Run sırasında `verify_record` ve `verify_command` imzayı kaydın veya kartın içerik kimliğiyle bulur ve gerçekten doğrular. Runner'a imza adımı eklenmez. İmza baytları replay'e ve karar özetine girmez.
- Kayıt kimliği, kanonik JSON'un (sıralı anahtar, boşluksuz, UTF-8, ondalık sayı yok) etki alanı ayrımlı SHA-256 özetinin ilk 128 bitidir. Aynı `obsId`'yi taşıyan iki farklı kayıt (F3) ayrı kimlik alır.
- Saldırgan kaydı `signedBy` ile başka bir kimliğin anahtarıyla imzalanır ama kaynağı adına eklenir. Doğrulama `signedBy` alanını okumaz; imza gerçekten düşer (`bad-signature`).
- Her komutu iki farklı operatör imzalamalıdır (plan T08). `signers` zorunludur ve yalnız operatörlerden oluşur. Tek imzalı kart (`insufficient-signers`), aynı operatörün iki kez yazıldığı kart (`duplicate-signer`), imzadan sonra içeriği değişmiş kart (`bad-signature`) ve platform ya da listede olmayan imzacı (`unknown-signer`) reddedilir. Komut imzaları `commandId` ile bulunur. Görev modülüne yalnız bu denetimden geçmiş kartlar gelir.
- İmzalanan kayıt veya kart değişince `python tools/make_keys.py` yeniden çalıştırılır. İmzası bulunamayan kayıt ya da imza tablosunda olmayan `commandId` run'ı `KeyContextError` (`SetupError`) ile durdurur; imzalandıktan sonra değişen kart ise reddedilir.

## Kararlar (v0.3)

v0.2'nin açık kararları ve WP03 teslim notundaki varsayımlar, demo sahibinin onayıyla (21.12.2026) şöyle kapatıldı:

1. **Durum adları.** Kanalın ilk durumu `Normal` kalır; RSD'deki `OK`'nin karşılığıdır. Demoda `Probation` yoktur. Platform güveni `Trusted`, `Watch`, `Restricted`, `Quarantined`; demoda yalnız `Trusted` → `Quarantined` (F3) üretilir. Sözleşme dışı bir durum adı `ContractError` verir.
2. **`commonCause` kaynağı.** Ortak kökleri `policy.json` içindeki `commonCauses` belirler (B-45). Kayıttaki `commonCause` yazılmayabilir ya da `null` olabilir; yazılırsa politikadaki etiketle aynı olmalıdır, WP01 uyuşmayanı reddeder. `FEED-7`, RSD-OBS-03d'nin dışında kalan bir demo uzantısıdır.
3. **`recipients`.** İlk dağıtımın (push) hedefidir, kalıcı erişim kapsamı değildir. Birleşmede eşler bütün kayıtlarını paylaşır (RSD-EVD). Sonuç: C grubu F3 çiftini 17:00 birleşmesinde pull ile alır ve UAV-11'i 90. pencereden (07:30) geriye dönük olarak `Quarantined` yazar (`HistoryCorrection`, `kind: trust`, 17:05).
4. **Komut süreleri (WP03 varsayımlarından).** Süre kartın `t` anında başlar; Freeze anı süre sonuna eşitse komut uygulanmaz. RESUME'un süresi kabul penceresidir; geçerli RESUME hedef HOLD'u kaldırır. Planda süresi verilmeyen tek imzalı DP2, DP1 gibi 600 s alır. Ayrıntı verilmeyen profiller, arka plan gözlemleri ve 400 cm/s dönüş hızı sentetik demo seçimleridir.
5. **Ulaşmayan kayıtlar.** `RunEnd.payload.undelivered_records`, koşu sonuna kadar push ya da pull ile hedefinin bir Freeze'ine girmeyen her `(kayıt, hedef)` çiftini `{obs_id, sender, t, recipient}` olarak sıralı listeler. İmzası düşen kayıt ulaşmış sayılır. Liste boş değilse CLI uyarı verir.
6. **F3 kimlikleri.** İddia `C3`, kayıt `OBS-UAV-11-090`; iki kayıt da aynı `obsId` ile saklanır (`tests/evidence/test_evidence_store.py`).
7. **Uzlaştırmada eş kimliği.** `reconcile(observer, peer, peer_digest, pairs)`; `DigestMismatch` ve `PullDone` olaylarının `subject` alanı eştir ve boş olamaz.
8. **C2 gözlemcileri.** 13:00'teki ilk C2 gözlemi EO (UAV-1), IR (UAV-7) ve radardan (USV-3) gelir; üç bağımsız kök ve üç modalite (plan s. 5).
9. **Olay yükleri.** Bütün türlerin yükü [Olaylar](#olaylar) bölümündeki gibi dondurulmuştur.
10. **Satır sonları.** Veri, şema, replay ve panel dosyaları LF ile açılır.

Runner bu kuralları uygular: `load_modules`, `load_key_context` sırasındaki `SetupError`'ı eksik modül sayar; CLI, run sırasındaki `SetupError`'ı, girdi okuma hatalarını ve yüklenemeyen bağımlılığı `HATA:` satırı ve çıkış kodu 2 ile gösterir (`tests/integration/test_shared_contract.py`, `tests/sim/test_sim_runner.py`).

[Repo ana sayfası](../README.md) · [Geliştirme yapısı](development.md)
