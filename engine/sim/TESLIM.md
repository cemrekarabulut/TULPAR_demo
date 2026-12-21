# WP02 · Simülasyon ve iletişim

Sorumlu Çağlar. [Sözleşme v0.3](../../docs/contract.md) ile imza doğrulama, kanıt deposu, güvenlik, görev ve audit modülleri gerçek koşuda bağlıdır. `python tools/make_keys.py` sonrasında `python tools/run_twice.py` çalıştırın. Ayrıntılı [gösterim rehberi](../../DEMO_RUNBOOK.md).

## Çalıştırma

```powershell
python -m pytest tests/sim tests/integration
python -m engine run --out out/a
python -m viewer.t13 out/a/replay.jsonl data/scenario.json
```

Eksik modül veya girdi CLI'da `HATA` satırı ve 2 çıkış kodu üretir. `--allow-incomplete` yalnız geliştirmede eksik aşamaların atlanmasına izin verir.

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

## Entegrasyon

- `load_modules` anahtar bağlamındaki `SetupError` hatasını eksik modül olarak işler. `run()` her başlangıçta kanıt deposunu sıfırlar. Aynı süreç testi `tests/integration/test_same_process_runs.py` içindedir.
- Ağ takvimi ve BFS, grup içi yolları ve köprüleri belirler. SATCOM kesintisi yarı açık aralıktır. Komutlar uygun ağ geçidinde bekler.
- `reconcile` eş kimliğini taşır. Geç gelen kayıtlar ilk pencereleriyle yeniden değerlendirilir. `RunEnd` hem ulaşmayan kayıtları hem komutları içerir.
- `write_audit` geçici koşu dizinine manifest ve karar özetini yazar. Çıktıların yayınlanması `engine/sim/outputs.py` sorumluluğundadır.
- `tests/sim` sınır durumlarını yalıtır. `tests/integration/test_plan_scenes.py` gerçek koşuda köprüler, DP1–DP4, SATCOM, LSC retleri ve USV-7'nin konumunu sınar.

## Davranış kararları

- Aşama sırası RSD-EVD-05d: freeze, observation, security, apply. Her aşama bütün gözlemciler için biter, sonra diğeri başlar.
- Yol yokken gönderilen kayıt, ulaşılamayan her alıcı için gönderenin teslim kuyruğunda bekler (plan s. 3). Yol açıldığı anda son donmuş görünüm ve o ana kadar bekleyen kayıtlar yola çıkar. Ağ gecikmesi eklendikten sonra varışı izleyen ilk Freeze'de `reconcile` çağrılır. Tam sınırda varan kayıt sonraki pencereye kalır. Komut ise HQ'da veya gateway'de bekler.
- Birleşmede yollanan görünüm, eşin son Freeze'den sonra aldığı kayıtları içermez. Bu yüzden çift, yoldaki mesajlar vardıktan sonraki ilk Freeze'de bir kez daha karşılaştırılır. Yalnız eksik kayıt varsa ikinci bir pull yapılır.
- Mini senaryoda 41–44. saniyeler arasındaki kısa bağlantıdan geçen kayıt 45. saniyede, 61. saniyede yeniden kurulan bağlantıdan geçen kayıt 65. saniyede değerlendirilir. İki örnekte de aktarım gecikmesi 40 ms'dir.
- Kaydı bekletmek onu kanıt saymak değildir. Gönderen, `recipients` içinde değilse kendi kaydını `ingest` etmez.
- Push yalnız girdideki `recipients` hedeflerine gider; runner hedefleri kaydın içeriğinden bulur, çünkü çelişkili iki kayıt (F3) aynı `obsId`'yi taşıyabilir. Birleşmede eş deposundaki bütün kayıtları sunar (sözleşme v0.3, karar 3).
- Bekleyen kaydın imzası geçersizse ret olayı, kayıt alıcıya ulaştığında yazılır.
- Komutun süresinin geçip geçmediğine runner karar vermez; varış zamanını görev modülüne iletir.
- Kabul edilen LSC hedefi aracı yönlendirir; ret aracı bulunduğu yerde bekletir (plan s. 6, T12).
- Plan s. 2 tamsayı aritmetiği ister; birim olarak santimetre bizim seçimimizdir. Enlem, boylam ve rota açısı yalnız gösterim için ondalıklıdır.

## Senaryo sınırları

Koordinatlar, rota, hız, köprü uçları, 40 ms atlama gecikmesi ve yasak bölge sentetik senaryo girdileridir. RSD ile demo arasındaki kanal, güven, ortak kök ve dağıtım ayrıntıları [onaylı kararlarda](../../docs/contract.md#kararlar-v03) yer alır. C++ yalnız görüntüleyici için derlenir.
