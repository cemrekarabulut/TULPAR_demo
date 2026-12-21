# WP01 · Güvenlik ve karar motoru

`feature/security-engine` dalı, `origin/main` üzerindeki `0fae0b6` sürümünden açıldı.
16 Aralık 2026 itibarıyla depoda onaylanmış ortak Python tipleri ve şemaları yok.
Bu paket ortak sözleşme v0.1 taslağını ve WP02 `033f1ee` çağrılarını kullanıyor.
Kapsam üç günlük çevrimdışı Python demosu. Ana dalın geliştirme rehberindeki
C++ ve ns-3 entegrasyonu ayrı bir çalışma.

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

## Testler

Depo kökünde Python 3.12 ve pytest yeterlidir.

```powershell
python -m pytest -q tests/security
python -m pytest -q
python scripts/check_docs.py
```

Python 3.12.16 ve pytest 9.0.3 ile 60 paket testi geçti. Python 3.11.9 ile
de 60 test geçti. Belge denetimi beş dosyada başarılı oldu.

WP02 henüz ana dalda yokken aşağıdaki komutlar ayrı bir klasörde simülasyon
sürümünü açar. Komutlar WP02 dosyalarını çalışma dalına eklemez. Birleşik bir
depoda doğrudan `python -m pytest -q tests/security/wp02_contract.py` yeterlidir.

```powershell
git fetch origin feature/simulation-engine
New-Item -ItemType Directory -Force out/.wp02
git archive --format=zip --output=out/wp02.zip 033f1ee engine tests/sim data/scenario.json
python -m zipfile -e out/wp02.zip out/.wp02
$env:PYTHONPATH = (Resolve-Path out/.wp02).Path + ';' + $env:PYTHONPATH
python -m pytest -q -o tmp_path_retention_policy=failed tests/security/wp02_contract.py tests/security/test_fusion.py tests/security/test_findings.py tests/security/test_reassessment.py out/.wp02/tests/sim
```

Son birleşik koşuda **207 test geçti**, başarısız veya atlanan test kalmadı.
Dağılım 60 WP01, 3 uyum ve 144 WP02 testidir. Üç platformlu testte 25. saniyede
bağlantı kesikken gönderilen iki çelişkili kayıt 45. saniyede yalnız hedef
gözlemcinin 5–7. pencerelerini düzeltti. Her düzeltmede iki kayıt referansı
korundu. Yinelenen bir güven durumu olayı oluşmadı.

| Kabul | Gözlenen sonuç |
|---|---|
| T03 | İki FEED-7 bildirimi bir kök ve +2944 katkı verdi. |
| T04 | C0 sonrası Flagged olan UAV-4 EO kanalı C1 ile Limited oldu. Platform Trusted kaldı. C1 toplamı −8832 ve sınıfı Refuted oldu. |
| T05 | İki doğrulanmış çelişkili değer A ve B grubundaki 13 alıcıda karantina üretti. Geçersiz imza sonucu tek başına F3 oluşturmadı. |
| T07 | C grubunda 15.05'te +11776 görüldü. A ve B'de 17.05'te 180–203 arası pencereler için +8832 → +11776 düzeltmesi üretildi. İlk değerlendirme korundu. |
| T15 | Politika kopyasında yalnız `thresholds.refuted` değeri −9000 yapıldığında C1 aynı LLR ile Reported oldu. |
| X03 | Aynı iddia için farklı yerel kanıtlar farklı sonuç verdi. Aynı girdilerin sırası değişince sonuç değişmedi. |

Uyum testinde gerçek WP02 saati, ağ, teslim, runner, replay yazıcısı ve WP01
kullanıldı. İki 19 platformlu koşunun replay dosyaları bayt düzeyinde eşleşti.
Her koşuda 361 pencere ve 34.219 konum örneği vardı. Gözlemler, doğrulama
yanıtları ve kanıt deposu test amaçlıdır. Çıktı `INCOMPLETE / TEST ONLY` taşır.
Gerçek ML-DSA-87, depo, görev, audit, T01 karar özeti ve son gösterim henüz doğrulanmadı.

## Entegrasyonda teyit edilecek kararlar

1. Demo planı s. 4–5 ve 10, K1 için UAV-4 EO-A ve FEED-7 tanımlar.
   Diğer profil ve derleme sınıfları RSD v2.0 adayının Tablo 1.2 değerlerinden
   gelir. B-45 uyarınca ortak neden politika içinden çözülür. C1 için kısa ve
   uzun iddia adları yapılandırıldı. Gözlem üreticisiyle adlar ve profiller
   eşleştirilmeli. Profil dizisi sırasıyla sensör, derleme sınıfı ve modalitedir.
2. B-51–55 ve RSD §4.5 doğrultusunda tamsayı katkı, iptal, sınır ve sınıf
   önceliği uygulanır. Görev modülü tükenme bilgisi sağlamadan `Unknown` kararı
   varsayılmaz. Tükenme girdisi sınıflandırıcı düzeyinde test edildi.
3. F1 karşılaştırması aynı olay penceresindeki bağımsız kökleri kullanır.
   Kısıtlama sonraki pencerede başlar. Üç ardışık uyumlu pencerede bir adım
   geri dönülür. Kısıtlama sırasında yalnız iyileşme için kullanılan kayıtlar,
   kanal normale döndüğünde de LLR hesabının dışında kalır. Geç kanıt bu süreyi
   değiştirirse etkilenen pencereler yeniden hesaplanır. F2 ve ona bağlı platform
   geçişleri WP01 kapsamı dışındadır.
4. Demo F3 yuvası aynı kaynak, pencere, `obsId` ve iddiadır. İki farklı doğrulanmış
   değer gerekir. Örnek için seçilen `C3` ve `OBS-UAV-11-090` kimlikleri şema
   onayı bekliyor. Depo bu çifti yalnız `obsId` üzerinden tekilleştirmemeli.
   İmzalama ve geçersiz kayıtların ret olayları kripto ve kanıt katmanına aittir.
