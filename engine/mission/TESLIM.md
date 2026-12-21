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

Python 3.13.5 ve pytest 9.2.0 ile 56 test geçti. Taban commit'inde henüz bulunmayan modüllere veya girdilere bağlı 17 ortak test atlandı. Depo belge kontrolü geçti. Python 3.12 üzerinde çalıştırma bekliyor.

| Kabul | Doğrulanan kapsam |
| --- | --- |
| T08 desteği | Test doğrulama sonucu reddedildiğinde görev etkisi yok. Gerçek iki imza doğrulaması bekliyor. |
| T09 | B grubundaki yedi alıcı ayrı değerlendiriliyor. Süren devriye devam ediyor. UAV-6’nın 23:30 başlangıcı erteleniyor, süresi içinde ulaşan RESUME ile başlıyor. |
| T10 | Tekrarlanan komut aynı alıcıda tek uygulama olayı ve tek etki üretiyor. |
| T12 desteği | Test LSC yanıtlarıyla ABORT, bekleme, tekrar ve dönüş durumları doğrulandı. Gerçek LSC kararı ve konum takibi bekliyor. |
| X01 ve X02 desteği | Girdi biçimi, kimlikler, zaman, alıcı kapsamı ve iki ayrı süreçte bayt düzeyinde aynı gözlem çıktısı doğrulandı. Ortak şema onayı bekliyor. |

## Ekipçe doğrulanacak noktalar

- Taslakta komut süresinin başlangıcı açık. Bu pakette süre komutun düzenlenme zamanından başlar. Freeze anı süre sonuna eşitse komut uygulanmaz. RESUME süresi kabul penceresidir. Geçerli RESUME hedef HOLD’u kaldırır. PDF’de süresi belirtilmeyen tek imzalı DP2 kartı, yapısal olarak geçerli bir doğrulama girdisi oluşturmak için DP1 ile aynı süreyi kullanır.
- Kart imzacı alanları, `commonCause` kaynağı ve mission olay yüklerinin kesin şeması v0.2 kararlarıdır. `FEED-7` ve kriz gözlemleri kaynak plandandır. Ayrıntı verilmeyen profiller, arka plan gözlemleri ve 400 cm/s dönüş hızı sentetik demo seçimleridir.
- Tam koşu, gerçek runner, kripto ve LSC bağlandıktan sonra doğrulanmalı.
