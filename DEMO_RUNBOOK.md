# TULPAR · Çevrimdışı gösterim rehberi

**Sunumda açılacak iki dosya** — `out/panel/replay_viewer.html` ve `out/a/replay.jsonl`. Windows'ta [SIMDIS oynatıcı](viewer/README.md) aynı replay'i açar. Beklenen referans RunId `TULPAR-DEMO-19`. C1 eşik denemesi ayrı bir kimlikle çalışır.

## Hazır bilgisayarda

PowerShell'i depo kökünde açın. Her bağımsız komuttan sonra hata varsa durun. Mevcut koşuyu göstermek için anahtar üretmek veya motoru yeniden başlatmak gerekmez.

```powershell
$py = ".\.venv\Scripts\python.exe"
$env:PYTHONUTF8 = "1"
& $py -m viewer.t13 out/a/replay.jsonl data/scenario.json
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\open_simdis.ps1 -At 340
```

Son komut SIMDIS kapanana kadar bekler. Canlı koşuyu ikinci PowerShell'de hazırlayın. HTML dosyasını çift tıklayıp önce A'nın replay'ini seçin. Sonra A ve B alanlarına ayrı klasörlerden `manifest.json` yükleyin. Üst şeritte kimlik, COMPLETE ve **Koşu A = Koşu B** görünmeli. `decision_digest.txt` seçeneği yalnızca iki metin özetinin eşitliğini gösterir. Replay değişince karşılaştırma sıfırlanır.

## Temiz Windows kurulumu

1. İnternet varken 64 bit Python 3.12, Git ve Visual Studio C++ masaüstü araçlarını kurun. MSVC, Windows SDK, CMake ve Ninja bileşenlerini seçin. Bu makinede Visual Studio 18 Community ve MSVC 19.51 kullanıldı.
2. Yeni bir klasöre yedek dalı alın. Mevcut çalışma kopyasında ilk iki komutu atlayın. `py` başlatıcısı yoksa 3.12 yorumlayıcısının tam yolunu kullanın.
3. Komutları depo kökünde çalıştırın. Yalnız bu PowerShell sürecinin PATH değeri değişir.

```powershell
git clone --branch chore/demo-backup-20261221 --single-branch https://github.com/cemrekarabulut/TULPAR_demo.git TULPAR-show
Set-Location TULPAR-show
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
$env:PYTHONUTF8 = "1"
$vs = "$env:ProgramFiles\Microsoft Visual Studio\18\Community"
$env:PATH = "$vs\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin;$env:PATH"
git --version
cmake --version
& $py -m pip install -r requirements.txt
& $py -c "import oqs; print(oqs.oqs_version(), 'ML-DSA-87' in oqs.get_enabled_sig_mechanisms())"
Test-Path "$HOME\_oqs\bin\oqs.dll"
& $py -m pip download --only-binary=:all: -r requirements.txt --dest out/wheels
```

`liboqs-python==0.17.0` ilk içe aktarmada yerel liboqs bulamazsa kaynağı GitHub'dan indirip derler. Bunu sunum bilgisayarında, sunum kullanıcısıyla ve internet açıkken tamamlayın. `0.17.0 True` beklenir. Bu bilgisayarda DLL önceden derlenmişti. Yeni Python ortamı bu DLL ile denendi. Farklı bir kurulum kökü kullanıyorsanız `OQS_INSTALL_PATH` değişkenini `bin` klasörünün üst dizinine ayarlayın.

**İnternetsiz hazırlık.** Python kuruluysa ve DLL zaten hazırsa yedi wheel dosyasından yeni sanal ortam kurabilirsiniz. `out/wheels` Git'e dahil değildir. Ayrı bir ortamda aşağıdaki kurulumun paket dizinine bağlanmadan çalıştığı doğrulandı.

```powershell
& $py -m pip install --no-index --find-links out/wheels -r requirements.txt
& $py -c "import oqs; print(oqs.oqs_version())"
```

Wheel dosyaları C kütüphanesini içermez. İnternetsiz makinede ilk kez import denemeden önce DLL'yi ve varsa çalışma zamanı bağımlılıklarını doğrulayın. Hazır HTML ve replay'in yalnızca görüntülenmesi Python, liboqs ve SDK gerektirmez.

### WSL ile motor kontrolü

Bu bilgisayarda `~/tulpar-venv` ve `~/_oqs` hazır. Linux'ta çalışan C derleyicisi yoksa kullanılan alternatif aşağıdadır. Komutları bir WSL kaynak kopyasında çalıştırın. Windows DLL'si Linux'ta kullanılmaz.

```bash
python3 -m venv ~/tulpar-venv
source ~/tulpar-venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install cmake ninja ziglang
mkdir -p ~/.local/zigtools
for pair in zigcc:cc ar:ar ranlib:ranlib; do
  printf '#!/bin/sh\nexec "%s" -m ziglang %s "$@"\n' "$(command -v python)" "${pair#*:}" > "$HOME/.local/zigtools/${pair%:*}"
  chmod +x "$HOME/.local/zigtools/${pair%:*}"
done
export PATH="$HOME/.local/zigtools:$PATH"
git clone --branch 0.17.0 --depth 1 https://github.com/open-quantum-safe/liboqs ~/oqs-src
cmake -S ~/oqs-src -B ~/oqs-src/build -G Ninja \
  -DCMAKE_C_COMPILER="$HOME/.local/zigtools/zigcc" -DCMAKE_AR="$HOME/.local/zigtools/ar" \
  -DCMAKE_RANLIB="$HOME/.local/zigtools/ranlib" -DBUILD_SHARED_LIBS=ON -DOQS_BUILD_ONLY_LIB=ON \
  -DOQS_USE_OPENSSL=OFF -DOQS_DIST_BUILD=ON -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$HOME/_oqs"
cmake --build ~/oqs-src/build --parallel 4
cmake --install ~/oqs-src/build
python -c "import oqs; print(oqs.oqs_version())"
```

## Referans koşu ve testler

```powershell
& $py -m tools.gen_observations
git diff --exit-code -- data
& $py tools/make_keys.py
& $py tools/run_twice.py
& $py -m viewer.t13 out/a/replay.jsonl data/scenario.json
& $py tools/package_panel.py
$env:TULPAR_REPLAY = "out/a/replay.jsonl"
$env:TULPAR_SCENARIO = "data/scenario.json"
& $py -m pytest -rs --basetemp (Join-Path $env:TEMP ("tulpar-" + [guid]::NewGuid()))
& $py scripts/check_docs.py
```

Üreteç 53 gözlemi tekrar yazar. Elle değiştirilmiş veri kullanmayın. İlk `git diff` boş kalmalı. `make_keys` 21 kimlik, 56 kayıt ve 4 komut hazırlar. İmzalanan girdiler değiştiğinde yeniden çalıştırın. Anahtarlar, derleme, koşu dosyaları ve görüntüler yereldir. Her tam koşuda replay, manifest ve karar özeti birlikte yenilenir. Çıktı çakışmasında kişisel dosyaları silmeyin, farklı bir `--out` dizini kullanın.

- Referans A ve B, 39.611'er olay, 361 pencere, 34.219 konum örneği, bayt düzeyinde aynı replay ve T01 GEÇTİ.
- Karar özeti `196a8157853671e43b3762c89149160b59a8cb18c06ccf6f6ac488666ea4a325`.
- Tekrar çalıştırmada WinError 5 görülürse yukarıdaki benzersiz `--basetemp` değerini kullanın. Testler için mevcut bir kişisel klasörü bu parametreye vermeyin. T13'ün dış dosya testi için iki ortam değişkeni de gereklidir.

## SIMDIS kurulumu ve önizleme

SDK bu bilgisayarda `C:\Users\cagla\Desktop\SimdisSDK` altındadır. `install\bin`, `install\include`, `sdk\3rd\win64_vc-14.5` ve `data\SIMDIS_SDK-Data\models` gereklidir. Derleme yalnızca oynatıcı içindir. Farklı kurulumlarda `-SdkRoot` ve `-VisualStudio` verin.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\open_simdis.ps1 -Build -Capture out\preview -At 840
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\open_simdis.ps1 -Observer UAV-1 -At 340
```

İlk komut CMake ve Ninja ile `build/simdis/tulpar_simdis.exe` oluşturur. `out/preview/simdis-840.png` içinde RunId, 19 platform, dört kırmızı kesik köprü ve UAV-11'in kırmızı halkasını kontrol edin. İkinci komut oynatıcıyı etkileşimli açar. Rakamlar 1–6 yer imlerine gider ve duraklatır. Boşluk oynatır veya duraklatır. +/- hız, oklar beş saniyelik adım, Home başa dönüş, Esc çıkıştır. Gözlemci değiştirmek için `-Observer UAV-9` ile yeniden açın.

**Yedek plan.** SDK, OpenGL veya uzak masaüstü görüntüsü sorun çıkarırsa HTML panelin topoloji ve güven kartlarını kullanın. Aynı yer imleri ve LSC rotası paneldedir. İki ekran otomatik eşzamanlanmaz. Zamanı her iki ekranda ayrı seçin. Sunum makinesinde internet kapalı, gerçek ekran bağlıyken bu geçişi deneyin.

## Canlı eşik deneyi

```powershell
& $py tools/run_twice.py
if ($LASTEXITCODE -eq 0) { & $py tools/run_threshold.py }
```

[Deney betiği](tools/run_threshold.py) A manifestindeki girdi özetlerini karşılaştırır. Geçici bir girdi kopyasında yalnızca `policy.json` içindeki `thresholds.refuted` değerini −7000'den −9000'e değiştirir. Kayıt ve kart baytları aynı kaldığından imzalar yeniden kullanılır. Gerçek motoru farklı RunId ile çalıştırır, ardından 19 gözlemciyi, özet farkını ve asıl girdilerin değişmediğini kontrol eder. Geçici kopya kapanınca kaldırılır.

Panelde A'nın 05:40 yer iminde C1'i gösterin. Aynı panelin ikinci sekmesinde `out/threshold/replay.jsonl` dosyasını açıp yine 05:40'a gidin. LLR −8832 kalır, sınıf Refuted → Reported olur. Yeni RunId `TULPAR-DEMO-19-T15`, 39.629 olay ve karar özeti `6701f4374d85ed6ee85f2e37b807887c177f91396a4cd784dbce560631757909`. T15 tek başına ilk ölçümde 5,49 saniye sürdü. A/B 12,33 saniye, A/B ile T15 birlikte 17,93 saniye sürdü. Bu sürelere panelde dosya seçimi dahil değildir. Son bölümde zaman daralırsa gerçek A/B sonucunu önceden açın, yalnız T15'i canlı çalıştırın. Önceden hazırlanmış görüntü kullanırsanız bunu söyleyin.

## Üç dakikalık akış

| Sunum | İmleç | Gösterilecek kanıt |
| --- | --- | --- |
| 00:00–00:20 | 00:00 → 02:35 | Üç grup ve 19 platform. UAV-4 EO kanalı Flagged |
| 00:20–00:45 | 1 · 05:40 | C1, FEED-7 tek katkı +2944, dört negatif kök −11776, LLR −8832. Kanal Limited, platform Trusted |
| 00:45–01:00 | 07:35 | A ve B'deki 13 gözlemcide UAV-11 Quarantined. Hatalı imzalı OBS-0027'nin 19 reddi günlükte |
| 01:00–01:40 | 2 · 14:00 → 15:05 → 3 · 17:05 | C2'yi seçin. 15:05'te UAV-9 ve UAV-1 sonuçlarını karşılaştırın. UAV-1'e dönün. Birleşmede 8832 → 11776 ve C'de geç karantina |
| 01:40–02:05 | 4 · 23:00 → 23:05 → 23:30 | DP1 teslimi ve yedi HOLD uygulaması. DP2 tek imza nedeniyle altı ret. UAV-6 yeni görevi Deferred |
| 02:05–02:20 | 5 · 25:30 → 26:05 | SATCOM kesintisi, geciken DP3 ve RESUME |
| 02:20–02:40 | 6 · 27:00 → 27:05 → 27:40 → 27:45 | USV-7 rotası reddedilir, araç bekler. Bölge kalkınca dönüş kabul edilir ve hareket başlar |
| 02:40–03:00 | 30:05 ve iki C1 sekmesi | COMPLETE, A/B eşitliği, T15 özet farkı ve sınıf değişimi |

Girdi zamanı ile kararın görünmesi arasında Freeze sınırı vardır. Örneğin 23:00 komutu 23:05'te uygulanır. Sonuç alınmadan sonraki kartı göstermeyin. Üç tam 180 saniyelik prova ve aynı RunId ile yedek ekran kaydı sunumu yapacak kişiye aittir. Kaydı ayrıca USB'ye alın.

## Kabul sonuçları

21.12.2026 tarihinde Windows Python 3.12.14, Windows Python 3.13.11 ve WSL Python 3.14.4 üzerinde ayrı ayrı **490 geçti, 0 atlandı**. WSL denemesi Git arşivinden ayrılmış yeni bir dizinde yapıldı. Windows 3.12'de ayrıca [18 gerçek sahne](tests/integration/test_plan_scenes.py), 39 görev testi, aynı süreçte ardışık koşular ve çıktı klasörü sınaması ayrı çalıştırıldı. Aşağıdaki dosya yolları depo köküne göredir.

| Test | Dosya veya komut | Ölçülen sonuç |
| --- | --- | --- |
| T01 | `python tools/run_twice.py` | Geçti. İki COMPLETE, aynı karar özeti ve aynı replay baytları |
| T02 | `tests/sim/test_sim_parts.py -k t02` | Geçti. 4999 mevcut pencere, 5000 ve 5001 sonraki pencere |
| T03 | `tests/security/test_fusion.py -k t03` | Geçti. FEED-7 için tek +2944 |
| T04 | `tests/integration/test_plan_scenes.py -k k1` | Geçti. −8832, Refuted, UAV-4 EO Limited, platform Trusted |
| T05 | `tests/security/test_findings.py`, `tests/integration/test_plan_scenes.py` | Geçti. F3 iki ayrı içerik, 13 anlık ve 5 geç karantina. Sahte OBS-0027 için 19 ret, UAV-3 karantinası yok |
| T06 | `tests/sim/test_sim_parts.py -k t06`, sahne testleri | Geçti. Dört köprü koptu, C içindeki altı alıcı USV-6 kaydını aldı. Gruplar arası teslim yok |
| T07 | `tests/integration/test_plan_scenes.py -k k2` | Geçti. 156 eşli DigestMismatch ve 156 PullDone. A/B için 8832 → 11776, önceki olay korunuyor |
| T08 | `tests/crypto/test_crypto.py` | Geçti. İki operatör kabul. Tek, yinelenen ve değişmiş içerik ret |
| T09 | `tests/mission/test_mission.py -k t09`, sahne testleri | Geçti. B'de yedi ayrı sonuç, süren görev devam, yeni görev Deferred |
| T10 | `tests/mission/test_mission.py -k t10` | Geçti. Aynı komut ve alıcı tek etki |
| T11 | `tests/sim/test_sim_parts.py -k t11`, sahne testleri | Geçti. 25:02.499 serbest, 25:02.500 bekleme, 26:02.500 çıkış. İlk teslim 26:02.770 |
| T12 | `tests/sim/test_sim_parts.py -k t12`, sahne testleri | Geçti. Yedi ret, 27:40'ta kabul. Ret sırasında konum aynı, 27:45'te farklı |
| T13 | `python -m viewer.t13 out/a/replay.jsonl data/scenario.json` | PASS. 39.611 sıralı olay, 19 × 1801 örnek. Draft 2020-12 şema denetiminde 39.611 geçerli satır |
| T14 | `node tests/visual/offline.cjs`, `tests/visual/test_simdis.py` | PASS. SIMDIS PNG ve diskten yüklenen panel aynı RunId, altı ortak zaman, motor kapalı |
| T15 | `python tools/run_threshold.py` | Geçti. 19/19 Refuted → Reported. Özet değişti, girdi baytları aynı |
| X01 | `tests/integration/test_shared_contract.py`, `test_fixture_isolation.py`, JSON Schema | Geçti. Gözlem, saldırgan kaydı ve kart şemaları uyumlu. Üretim kaynaklarında test paketi içe aktarımı yok |
| X02 | `tests/mission/test_inputs.py -k x02` | Geçti. İki süreçte aynı dosya, yeniden üretim sonrası veri farkı yok |
| X03 | `tests/security/test_fusion.py -k x03`, tarayıcı testi | Geçti. UAV-1 ile UAV-9 halkaları ayrıştı, 17:05'te yakınsadı. Geri sarma eski sonucu gösterdi |
| X04 | `python -m pytest tests/integration/test_plan_scenes.py` | Geçti. Gerçek modüller ve imzalarla 18/18 sahne, COMPLETE |
| X05 | `python tools/package_panel.py`, `node tests/visual/offline.cjs` | PASS. Tek HTML, sıfır ağ isteği. Dört hatalı dosya reddedildi ve geçerli replay yeniden açıldı |

### Ek doğrulama araçları

T14 ve X05 tarayıcı otomasyonu Windows, derlenmiş SIMDIS, Chrome, Node.js ve Playwright kullanır. Bunlar HTML dosyasını sunmak için gerekmez. Hazırlıkta Node.js 24.12 ve Playwright 1.62.1 kullanıldı. Yerel Node paketleri erişilebilir değilse internet açıkken aşağıdaki gibi Git dışı bir dizine kurun.

```powershell
npm.cmd install --prefix out/browser-tools playwright@1.62.1
$env:NODE_PATH = (Resolve-Path out/browser-tools/node_modules).Path
node tests/visual/offline.cjs
```

Otomasyon gerçek oynatıcıyı 14:00'te açar. PNG ve oynatıcının RunId çıktısını kontrol eder. Tarayıcı ağı kapalı bir bağlamda diskten çalışır. Test işletim sisteminin ağ kartını kapatmaz. SIMDIS'te sekiz kare gözden geçirmek için aşağıdaki komutu kullanın.

```powershell
foreach ($t in 340,840,1025,1380,1530,1620,1625,1665) {
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\open_simdis.ps1 -Capture out\preview -At $t
}
```

Ek şema doğrulaması için ayrı geliştirme ortamında `jsonschema` kurulu olmalı. Aşağıdaki örnek tüm satırları denetler.

```powershell
python -c "import json,jsonschema; v=jsonschema.Draft202012Validator(json.load(open('schemas/replay_event.schema.json',encoding='utf-8'))); print(sum(1 for line in open('out/a/replay.jsonl',encoding='utf-8') if v.validate(json.loads(line)) is None))"
```

## Jüri için beş kısa yanıt

1. **Ağ nasıl modelleniyor?** Sabit bağlantı takvimi ve BFS erişimi kullanılıyor. ns-3, RF ve bant genişliği ölçümü bu gösterimin dışında.
2. **−8832 nereden geliyor?** FEED-7 ortak kaynak olduğu için bir kez +2944 ekleniyor. Dört bağımsız negatif kök toplam −11776 getiriyor.
3. **Kanal neden kısıtlıyken platform güvenilir?** F1 kanal kanıtını, F3 aynı gözlem için iki ayrı geçerli imzalı içeriği değerlendiriyor.
4. **Kopunca ne oluyor?** Her gözlemci kendi deposuyla ilerliyor. Birleşmede geç kanıt eski pencereye bağlanıyor ve ayrı bir düzeltme olayı ekleniyor.
5. **İmzalar değişirken sonuç neden aynı?** İmza doğrulaması gerçek. Karar özeti, rastgele imza baytlarından bağımsız olan sıralı karar olaylarını kullanıyor.
