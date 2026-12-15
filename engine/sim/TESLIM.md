# WP02 teslim notu: Simulation & Communication (Çağlar)

Kaynak: TULPAR 3 günlük demo planı (14.12.2026) ve ortak sözleşme v0.1 (taslak). Branch: `feature/simulation-engine`; `main` ile birleştirilmedi.

**Durum:** Simülasyon tarafı çalışıyor. Gerçek entegrasyon yapılmadı, çünkü crypto, evidence, security, mission ve audit paketleri henüz yok. Final entegrasyona hazır sayılmaz.

## Çalıştırma

```powershell
python -m pytest tests/sim
python -m engine run --out out/a
python -m engine run --out out/wp02-dev --allow-incomplete
python -m engine run --data tests/sim/mini --out out/mini --allow-incomplete
```

1. Paket testleri.
2. Gerçek koşu. Bir modül veya girdi eksikse hiç başlamaz, eksikleri listeler (çıkış kodu 2).
3. 19 platformluk geliştirme koşusu. Eksik aşama taklit edilmez, atlanır. Çıktı `replay.INCOMPLETE.jsonl` adını ve `INCOMPLETE / TEST ONLY` durumunu taşır.
4. Üç düğümlü mini koşu (bir dakika).

### Çıktı klasörü

Motor yalnız kendisinin yazdığını doğrulayabildiği dosyaları siler. Başarılı koşu, ürettiği dosyaların SHA-256 özetlerini `.tulpar-output.json` dosyasına kaydeder. Sonraki koşu bir dosyayı ancak adı **ve** özeti bu kayıtla eşleşirse siler. CLI ile doğrudan `run()` aynı kuralı kullanır.

Her koşu, replay ve audit dosyalarını çıktı klasörü içinde kendine ait geçici bir alt klasörde hazırlar. Motor dosyalar hazır olduğunda her birini hedefe ekler ve sahiplik kaydını en son yayımlar. Başka bir programın ana klasöre bıraktığı dosyaları sahiplik listesine eklemez.

| Durum | Davranış |
|---|---|
| Aynı klasöre yeniden koşu | Doğrulanan eski çıktılar silinir, yenileri yazılır |
| Koşu başlayamaz (geçersiz girdi, eksik modül) | Doğrulanan eski çıktılar silinir, diğer dosyalara dokunulmaz |
| Motorun çıktı adlarından birini taşıyan, doğrulanamayan dosya | Koşu başlamaz; dosya adı yazılır, çıkış kodu 2. Elle düzenlenmiş eski çıktı da böyledir |
| Koşu veya audit yarıda hata verir | Yalnız bu koşunun dosyaları silinir |
| Yayımlanacak dosyanın adı koşu sırasında başka bir dosyayla çakışır | Mevcut dosya korunur. Motor yalnız bu koşuda yayımladığı, kimliği ve içeriği değişmemiş dosyaları geri alır. CLI çıkış kodu 2 olur |

`out/dev` içindeki eski replay'in sahiplik kaydı yoktur. Yukarıdaki geliştirme komutu bu dosyayı korumak için ayrı bir klasör kullanır. Süreç zorla durdurulursa geçici bir `.tulpar-run-*` klasörü veya sahiplik kaydı olmayan çıktılar kalabilir.

## Test sonucu (15.12.2026)

Python 3.12.14 ve 3.13.11 üzerinde pytest 9.1.1 ile ayrı ayrı yapılan koşuların her birinde 144 test geçti. Başarısız veya atlanan test yok.

| Test | Kapsam | Nasıl doğrulandı |
|---|---|---|
| T02 | 4999 / 5000 / 5001 ms | Gerçek saat ve kuyruk |
| T06 | K2, alıcı kapsamı, iki Freeze arasında açılıp kapanan bağlantılar, aynı pencerede birden çok birleşme, ilk ve son pencerede teslim, gönderen koptuktan sonra kaydın başka bir eşten alınması | Gerçek ağ modeli ve **sahte** kanıt deposu |
| Çıktı güvenliği | Audit sırasında eklenen dosyalar, geç çakışma, hata sonrası geri alma ve sonradan değiştirilen dosyaların korunması | Geçici klasörde gerçek dosya işlemleri ve **sahte** audit paketi |
| T11 | 25:02.499 gider, 25:02.500 bekler, 26:02.500'de çıkar; DP3 B grubunun yedi üyesine ulaşır ve 26:05'te görev modülüne iletilir | Ağ gerçek; görev modülü **sahte**. Komutun uygulanması doğrulanmadı |
| T12 | DP4: 27:05–27:35 ret ve yerinde bekleme, 27:40 kabul ve dönüşe geçiş; diğer ret nedenleri | LSC ve hareket gerçek. Dönüş isteğini **sahte** görev modülü DP4 gelince üretiyor; ABORT'un görev etkisi doğrulanmadı |
| T13 (writer kısmı) | 19 × 1801 = 34.219 konum, `seq`, 30:05 sonu | Gerçek replay, modülsüz koşu |

İki Python sürümünde `PYTHONHASHSEED` değerleri 1, 987 ve 42 ile ayrı süreçlerde mini ve 19 platformluk geliştirme koşuları çalıştırıldı. Her senaryonun replay dosyaları kendi içinde bayt düzeyinde aynı çıktı. 19 platformluk replay önceki `out/dev` çıktısıyla da eşleşti (34.219 konum, 361 pencere, son olay 30:05). T01 için gerçek modüllerle karar özeti karşılaştırması gerekiyor.

## Diğer paketlerden beklenenler

Her paket, sözleşmedeki işlevleri paket düzeyinde sunmalı (ör. `from engine.crypto import verify_record`). Runner'ın okuduğu sonuç alanları [ports.py](ports.py) başında.

| Kişi | Gerekenler |
|---|---|
| Özgür | `engine.crypto`, `engine.evidence`, `engine.audit`. Sözleşmede olmayan `load_key_context(keys_dir)` de gerekiyor. `ingest` ve `reconcile`, `(kayıt, VerificationResult)` çiftleri alır |
| Berra | `engine.security`. `adversary.json`: `[{obsId, t, observer, recipients?, ...}]`; `policy.json`: nesne |
| Cemre | `engine.mission`. `observations.json` yukarıdaki biçimde; `operator_cards.json`: `[{commandId, t, recipients, ...}]`. LSC isteği: `{request_id, platform_id, waypoint: {x_cm, y_cm, z_cm}, speed_cmps}`; koordinatlar ve hız tamsayı, kimlikler metin. Dönüş hedefi `context.home_cm`. Ret sonrası istek sonraki pencerede yinelenmeli |
| Berkan | Konum yükü: `kind, group, x_cm, y_cm, z_cm, lat_deg, lon_deg, course_deg`. Yasak bölgenin yeri, yarıçapı ve süresi ret anındaki `LscDecision.payload.zones` içinde. Run kimliği yalnız `RunEnd` olayında |

`recipients` boş olmayan bir listedir; öğeleri platform kimliği, grup adı veya `"ALL"` olabilir (ör. `["B"]`, `["ALL"]`). Komutlarda zorunlu, kayıtlarda verilmezse herkes. Fazladan alanlar sahibinin modülüne olduğu gibi geçer.

### Özgür için: gerçek `engine.evidence` ile doğrulanacaklar

Bunlar yalnız sahte depoyla denendi.

1. `snapshot().records`, verilen kaydı içeriği değişmeden döndürmeli. Runner kapsamı bundan bulur; girdide olmayan kayıt koşuyu açık hatayla durdurur.
2. `reconcile`, `eligible_records`'taki her kaydı işlemeli; `peer_digest` kendi özetiyle eşit olsa da. Bekleyen kayıt gönderenin deposunda, dolayısıyla özetinde bulunmayabilir.
3. Özette olup `eligible_records`'ta olmayan kayıt kapsam dışıdır, hata sayılmamalı.
4. Geç kayıt `affected_windows`'a eski penceresiyle girmeli. Aynı kaydın ikinci kopyası, başka eşten gelse de, pencere üretmemeli.
5. Aynı Freeze'de önce `ingest`, sonra `reconcile` çağrılır. RSD-EVD-05b uygulanırsa yeni push, aynı kaynağın pull ile gelen eski kaydını reddettirebilir.
6. Ret olayını `verify_record` üretiyorsa `reconcile` aynı olayı yeniden üretmemeli.
7. İlk Freeze öncesinde bağlantı yeniden kurulursa runner, başlangıç durumunu okumak için `snapshot(peer, 0)` çağırır. Bu okuma pencere kapanışında alınacak görünümü sabitlememeli.

### Özgür için: `write_audit(events, input_files, metadata, out_dir)`

Runner bunu replay yazıldıktan sonra bir kez çağırır.

- `events`: replay'deki bütün olaylar, `seq` sırasıyla sözlük olarak. `RunEnd` dahildir.
- `input_files`: okunan girdi dosyalarının yolları.
- `metadata`: `run_id`, `scenario_id`, `status`, `missing`.
- Runner, `out_dir` olarak bu koşunun geçici klasörünü verir. Replay burada hazırdır. Audit aynı klasöre `manifest.json` ve `decision_digest.txt` yazar. Manifest girdi özetlerini, motor commit'ini ve olay sayılarını içerir (plan s. 4). Geçici klasör yolu kalıcı çıktılara yazılmamalıdır. `AuditResult` içindeki dosya yolları da koşudan sonra geçersizdir; dosyalar `--out` klasörüne taşınır.
- Karar özeti imza baytlarını içermemeli (plan s. 2). `run_id` ve çıktı yolu da dışarıda kalmalı, yoksa farklı kimlikli iki koşu eşleşmez.
- Hata verirse runner replay'i ve yazılmış manifest/özet dosyalarını siler, koşu başarısız olur.
- Yalnız `engine/sim/outputs.py` içindeki `AUDIT_NAMES` listesinde bulunan audit dosyaları yayımlanır. Diğer dosyalar geçici klasörle birlikte silinir.

## Davranış kararları

- Aşama sırası RSD-EVD-05d: freeze, observation, security, apply. Her aşama bütün gözlemciler için biter, sonra diğeri başlar.
- Yol yokken gönderilen kayıt, ulaşılamayan her alıcı için gönderenin teslim kuyruğunda bekler (plan s. 3). Yol açıldığı anda son donmuş görünüm ve o ana kadar bekleyen kayıtlar yola çıkar. Ağ gecikmesi eklendikten sonra varışı izleyen ilk Freeze'de `reconcile` çağrılır. Tam sınırda varan kayıt sonraki pencereye kalır. Komut ise HQ'da veya gateway'de bekler.
- Birleşmede yollanan görünüm, eşin son Freeze'den sonra aldığı kayıtları içermez. Bu yüzden çift, yoldaki mesajlar vardıktan sonraki ilk Freeze'de bir kez daha karşılaştırılır. Yalnız eksik kayıt varsa ikinci bir pull yapılır.
- Mini senaryoda 41–44. saniyeler arasındaki kısa bağlantıdan geçen kayıt 45. saniyede, 61. saniyede yeniden kurulan bağlantıdan geçen kayıt 65. saniyede değerlendirilir. İki örnekte de aktarım gecikmesi 40 ms'dir.
- Kaydı bekletmek onu kanıt saymak değildir. Gönderen, `recipients` içinde değilse kendi kaydını `ingest` etmez.
- Kayıt yalnız girdideki alıcılarına gider; bu hem push hem pull için geçerlidir. Runner kapsamı kaydın içeriğinden bulur, çünkü çelişkili iki kayıt (F3) aynı `obsId`'yi taşıyabilir.
- Bekleyen kaydın imzası geçersizse ret olayı, kayıt alıcıya ulaştığında yazılır.
- Komutun süresinin geçip geçmediğine runner karar vermez; varış zamanını görev modülüne iletir.
- Kabul edilen LSC hedefi aracı yönlendirir; ret aracı bulunduğu yerde bekletir (plan s. 6, T12).
- Plan s. 2 tamsayı aritmetiği ister; birim olarak santimetre bizim seçimimizdir. Enlem, boylam ve rota açısı yalnız gösterim için ondalıklıdır.

## RSD'nin cevapladığı açık kararlar

Kaynak: yerel TULPAR deposundaki `docs/rsd/TULPAR_RSD.md`. Ekip onayı yine gerekir.

| Konu | RSD |
|---|---|
| Araç güvenlik durumu | Trusted, Watch, Restricted, **Probation**, Quarantined. Planda Probation yok |
| Kanal durumu | **OK**, Flagged, Limited. Planda `Normal` yazıyor |
| commonCause | Yalnız sensör modeli ve yazılım sürümü etiketleri görev yapılandırmasından alınır (RSD-OBS-03d). `FEED-7` gibi ortak veri kaynaklarını bu madde kapsamaz; ekip kararı gerekir |
| Geç kanıt | En eski etkilenen pencereden başlanır; yalnız bugünkü durum uygulanır (RSD-EVD-05d, 05f) |
| Grup ve gateway | RSD-ORG-01a ve Tablo 1.4; `scenario.json` buna uyuyor |

## Açık konular

1. **Planda değeri olmayan varsayımlar:** koordinatlar, rotalar, hızlar, menzil, köprü uçları, hop gecikmesi (40 ms), yasak bölgenin yeri ve boyutu, `lsc_limits`. `scenario.json` notlarında da yazıyor.
2. **`recipients` kalıcı erişim kapsamı mı, ilk dağıtım hedefi mi?** Ortak sözleşme alanı kayıtlar için tanımlamıyor; `reconcile` satırında yalnız "izinli kayıtlar" geçiyor. RSD-EVD ise alıcı kapsamı olmayan, birleşimle büyüyen tek bir kanıt kümesi anlatıyor: orada birleşmeden sonra herkes her kaydı alır. **Demo varsayımı:** `recipients` kalıcı kapsamdır. Sonuçları:
   - Kapsamı dar kayıt kullanılınca platformların özetleri birleşmeden sonra da farklı kalır. `DigestMismatch` bu durumda hata değildir.
   - Özet, kapsam dışı kayıtların varlığını ele verebilir; runner özetin içine bakmaz.
   - F3'te UAV-11'in kayıtları yalnız A ve B'ye giderse C grubu karantina kanıtını hiç almaz.
   - Herkese ulaşması gereken kayıtta `recipients` verilmemeli ya da `["ALL"]` yazılmalı.
3. **Karara bağlandı (Çağlar, 15.12.2026):** `manifest.json` ve `decision_digest.txt` Özgür'ün `engine.audit` paketinde yazılır.
4. **Kanıt deposu ve gözlemler:** PDF Berra ve Berkan'a, sonraki plan Özgür ve Cemre'ye veriyor. Yukarıdaki tablo sonraki planı izler.
5. **Kayıtları kim imzalıyor?** Sözleşmede imzalama işlevi yok. Runner kaydı girdide nasıl bulursa öyle iletir; Özgür ile netleşmeli.
6. **Kanıt deposu durum tutuyor** ama sözleşmede sıfırlama yok. Aynı süreçte iki koşu kayıtları karıştırabilir; CLI her koşuda yeni süreç açtığı için etkilenmez.
7. F3 için iki çelişkili kaydı aynı gözlemciler almalı: `adversary.json` içinde ikisinin de `recipients` alanı A ve B'yi kapsamalı.
8. **Koşu bitene kadar ulaşmayan kayıt raporlanmıyor.** Yol hiç açılmazsa veya hesaplanan varış zamanı koşu sonuna denk gelir ya da onu aşarsa kayıt değerlendirmeye girmez. `RunEnd` yalnız ulaşmayan komutları listeler. Kayıtları eklemek replay şemasını değiştirir ve Berkan ile onay gerektirir.
9. **GitHub deposu bu planla uyuşmuyor.** `TULPAR_demo` `main` (0fae0b6) C++/CMake, ns-3 ve `m-sim/` yerleşimi ile `feat/sim-lsc-reference-run` dalını tarif ediyor; bu paket Python, `engine/sim/` ve `feature/simulation-engine` kullanıyor. `main` ile birleştirmeden önce ekipçe karar verilmeli.
