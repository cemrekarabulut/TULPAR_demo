# WP01 · Güvenlik ve karar motoru

Sorumlu Çağlar. WP02, WP03 ve WP04 ile [sözleşme v0.3](../../docs/contract.md) üzerinden bütünleşmiştir.

## Dosyalar ve sorumluluklar

| Yol | İşlev |
|---|---|
| `engine/security/__init__.py`, `assessment.py` | Dış arayüz, gözlemciye özgü durum ve olay taslakları |
| `engine/security/policy.py`, `fusion.py` | Politika doğrulama, katkı, kök seçimi ve sınıflandırma |
| `engine/security/findings.py`, `states.py` | F1, F3, kanal geçişleri ve platform güveni |
| `engine/security/reassessment.py` | Geçmiş kararların yeniden değerlendirilmesi |
| `data/policy.json`, `data/adversary.json` | Yapılandırma, F3 çifti ve UAV-3 adına sahte imzalı bir kayıt (WP04'te reddedilir, WP01'e ulaşmaz) |
| `tests/security/conftest.py`, `test_fusion.py`, `test_findings.py`, `test_reassessment.py` | Yerel kayıt örnekleri ve birim testleri |
| `tests/security/wp02_contract.py` | WP02 ile ayrıca çalıştırılan uyum testleri |
| `engine/security/TESLIM.md` | Bu teslim notu |

## Kullanım

`engine.security` üç işlev sunar. Her gözlemcinin ilk durumları `None` olmalıdır.
Sonraki adımda aynı gözlemcinin son durumlarını kullanın.

```python
from engine.security import assess_observation, assess_security, reassess

if affected_windows:
    correction = reassess(snapshot, affected_windows, history, policy)
    observation_state = correction.observation_state
    security_state = correction.security_state

observation = assess_observation(snapshot, observation_state, policy)
security = assess_security(snapshot, observation, security_state, policy)
```

- `snapshot.observer`, `snapshot.window`, `snapshot.digest` ve `snapshot.records` WP02'nin
  dondurulmuş yerel görünümünden gelir. Pencere numaraları sıfırdan başlar.
  Her kayıt bir `(body, verification)` çiftidir. Yalnız `verification.valid is True`
  olanlar değerlendirilir. Kanıt referansı `verification.record_id`, alan yoksa
  `body["obsId"]` olur. İmza ve kayıt kimliğini güvenlik modülü üretmez.
- Gövde `obsId`, milisaniye cinsinden `t`, kaynak `observer`, `claim` ve `value` içerir.
  `profile`, `modality` ve dolu `commonCause` verilirse politikayla uyuşmalıdır.
  `channelId` belirtilmezse modalite kullanılır. Alıcı kapsamını simülasyon yönetir.
- `observation.state.claims[claim]` LLR, sınıf, ayrı toplamlar, kök ve modalite sayıları
  ile katkı referanslarını taşır. `security.state.trust[source]` ve
  `security.state.channels[source, channel].status` ayrı tutulur.
  Kişinin kendi platformu için güven kararı verilmez.
- `result.events` sıralı taslaklardır. `LlrUpdate`, `ClaimClass`, `ChannelState`,
  `TrustState` ve `HistoryCorrection` üzerindeki `observer` yerel gözlemciyi belirtir.
  Zaman ve sıra numarasını WP02 yazar. Geçmiş düzeltmesinde `payload.window`
  düzeltme anını, `affected_window` eski pencereyi, `old` ve `new` iki değerlendirmeyi gösterir.
  Kanal düzeltmeleri `previous_evidence` ve `evidence` alanlarında eski ve yeni
  geçişlerin dayanaklarını taşır. Geç gelen F3 için `proof.records` iki kaydı da gösterir.
- `reassess` geçmişte en erken etkilenen pencereden mevcut pencerenin hemen
  öncesine kadar yeniden hesaplar. WP02 `HistoryEntry` dizisine önceki düzeltmeleri
  de ekler. Aynı kanıtla ikinci hesapta yeni fark üretilmez. Depoya yazma,
  eski kararı silme veya görev etkisini tekrar uygulama yoktur.

## Entegrasyon ve testler

```powershell
python -m pytest tests/security tests/integration/test_plan_scenes.py
python tools/run_twice.py
python tools/run_threshold.py
```

- C1 için `FEED-7` ortak köktür. Sensörler ve isteğe bağlı `commonCause` politikadan çözülür. Birleşik koşuda katkı +2944 ve toplam −8832 olur. `thresholds.refuted` değişince sınıfın değiştiğini T15 denetler.
- F1 bağımsız kökleri karşılaştırır. Kısıtlama sonraki pencerede başlar. Üç ardışık uyumlu pencerede bir adım geri dönülür. F2 bu demonun dışında kalır.
- F3 çifti aynı kaynak, pencere, `C3` ve `OBS-UAV-11-090` kimliklerini taşır. WP04 iki ayrı doğrulanmış içeriği saklar. C grubundaki diğer gözlemciler kanıtı birleşmede alır. `OBS-0027` sahte imzası 19 alıcıda reddedilir.
- `tests/security/wp02_contract.py` eski bağımsız geliştirme testidir. Gerçek koşunun sonuçları [kabul tablosunda](../../DEMO_RUNBOOK.md) yer alır.
