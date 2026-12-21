# WP03 · Cemre Karabulut

Yerel dal `feature/mission-management`. Taban, ortak sözleşme v0.1'i `main` dalına alan `1537cb1` commit'idir. Görev davranışı WP03, ana plan ve üç günlük demo planına dayanır.

## Dosyalar

| Yol | İçerik |
| --- | --- |
| `engine/mission/__init__.py`, `engine/mission/mission_manager.py` | Görev durumu, alıcı bazlı komut uygulaması, LSC istekleri ve olay taslakları |
| `engine/mission/commands.py`, `engine/mission/inputs.py` | Kart ve gözlem girdi denetimleri |
| `data/operator_cards.json` | DP1–DP4 otomatik operatör kartları |
| `data/observations.json`, `tools/gen_observations.py` | 53 girdi kaydı ve deterministik üretim |
| `tests/mission/test_mission.py`, `tests/mission/test_inputs.py` | Görev ve veri kabul testleri |

## Çağrı ve olay arayüzü

- `evaluate_mission(context, verified_commands, prior_task_state)` bir alıcı için `MissionResult(state, lsc_requests, events)` döndürür. İlk çağrıda `prior_task_state=None` verilir. Modül referans görevlerini başlatır. Sonraki pencereler dönen durumu kullanır. `context.now_ms` Freeze sınırıdır. Tam sınırda ulaşan komutu runner sonraki pencereye ayırır.
- Komutlar ortak sözleşmedeki `(DeliveredCommand, VerificationResult)` çiftleriyle verilir. `verification.valid` dışarıdan gelen doğrulama sonucudur. Geçerli sonucun `command_id` değeri kartın kimliğiyle eşleşmelidir. Kartın `signers` alanı senaryodaki talebi temsil eder. İmza baytlarının hazırlanması ve doğrulanması kripto paketine aittir.
- ABORT, mevcut görevi sonlandırır ve ortak sözleşme biçiminde LSC isteği üretir. Hedef `context.home_cm` değeridir. `apply_lsc_result(task_state, lsc_result)` karşılık gelen `request_id`, `platform_id`, `window`, `accepted`, `reasons` alanlarını tüketir. Ret durumunda görev beklemeye geçer ve yeni istek sonraki pencerede üretilir. Konum ve hareket LSC ile runner’a aittir.
- Olay taslaklarında `observer` alıcıyı gösterir. `CommandApplied` için `subject` komut kimliğidir ve `payload` içindeki `command_id`, `recipient`, `window` ve `stage` komut şeridinde kullanılabilir. Aşama `applied` değerini taşır. `TaskStatus` için `subject` görev kimliğidir. `payload` görev kimliğini, alıcıyı, pencereyi, önceki ve yeni durumu ve gerekçeyi taşır. İlgili komut kimliği `command_id` alanındadır. Teslim ve doğrulama olaylarını sorumlu bileşenler üretir. Replay zamanını ve sıra numarasını writer verir.

## Test kanıtı

```powershell
python -m tools.gen_observations
python -m pytest -p no:cacheprovider -q -rs tests/mission tests/integration
python scripts/check_docs.py
```

İlk teslimde Python 3.13.5 ve pytest 9.2.0 ile 56 test geçmiş, taban commit'inde olmayan modüllere bağlı 17 ortak test atlanmıştı. Entegrasyon dalında (sözleşme v0.3) aynı komutlar Python 3.12.14 ve pytest 9.1.1 ile çalıştırıldı: `gen_observations` girdiyi değiştirmedi, 104 test geçti, atlanan yok; belge kontrolü geçti.

| Kabul | Doğrulanan kapsam |
| --- | --- |
| T08 desteği | Reddedilen komutun görev etkisi yok. Gerçek ML-DSA-87 iki imza doğrulaması gerçek koşuda: DP2 A grubunda `CommandRejected`, `CommandApplied` ve `TaskStatus` yok (`test_2320_single_signed_hold_rejected_everywhere`). |
| T09 | B grubundaki yedi alıcı ayrı değerlendiriliyor. Süren devriye devam ediyor. UAV-6’nın 23:30 başlangıcı erteleniyor, süresi içinde ulaşan RESUME ile başlıyor. |
| T10 | Tekrarlanan komut aynı alıcıda tek uygulama olayı ve tek etki üretiyor. |
| T12 desteği | ABORT, bekleme, tekrar ve dönüş durumları; gerçek koşuda USV-7'nin ilk LSC isteği reddedilir, yasak bölge sonrasında kabul edilir (`test_dp4_abort_return_waits_for_the_no_go_zone`). |
| X01 ve X02 desteği | Girdi biçimi, kimlikler, zaman, alıcı kapsamı ve iki ayrı süreçte bayt düzeyinde aynı gözlem çıktısı doğrulandı. Ortak şema onayı bekliyor. |

## Kararlar

Bu notta "ekipçe doğrulanacak" diye bırakılan varsayımlar sözleşme v0.3'te karara bağlandı ([docs/contract.md, Kararlar](../../docs/contract.md#kararlar-v03)):

- Komut süresi kartın `t` anında başlar; Freeze anı süre sonuna eşitse komut uygulanmaz. RESUME süresi kabul penceresidir ve geçerli RESUME hedef HOLD'u kaldırır. Tek imzalı DP2, DP1 gibi 600 s alır (karar 4).
- `commonCause` politikadan gelir; gözlemdeki alan isteğe bağlıdır. `FEED-7` RSD-OBS-03d dışında bir demo uzantısıdır (karar 2). Kart imzacıları v0.2'de, mission olay yükleri v0.3'te donduruldu (karar 9).
- 13:00'teki C2 IR gözlemi UAV-7'den gelir (karar 8). Ayrıntı verilmeyen profiller, arka plan gözlemleri ve 400 cm/s dönüş hızı sentetik demo seçimleridir.
- Tam koşu gerçek runner, kripto ve LSC ile doğrulandı: `tests/integration/test_plan_scenes.py`.
