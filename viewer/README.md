# WP05 · SIMDIS ve çevrimdışı panel

İki görünüm aynı tamamlanmış `replay.jsonl` dosyasını okur. Motor kapalı kalabilir. Zaman imleçleri bağımsızdır. Her iki görünümde de 05:40, 14:00, 17:05, 23:00, 25:30 ve 27:00 yer imleri bulunur. Olay zamanı imlece eşit veya daha küçük olan son kayıt gösterilir.

## Tek dosya

```powershell
python tools/package_panel.py
python -m viewer.t13 out/a/replay.jsonl data/scenario.json
```

`out/panel/replay_viewer.html` dosyasını diskten açıp önce replay'i seçin. Her yeniden yüklemede eski özetler silinir. İki koşunun `decision_digest.txt` dosyalarını A ve B alanlarında ayrı ayrı seçin. Bu karşılaştırma yalnızca 64 haneli değerleri kapsar. `manifest.json` seçerseniz panel ayrıca durum ve RunId uyumunu kontrol eder. Dosyalardan yeniden özet üretilmez. Manifestleri iki alana ayrı ayrı veya A alanına birlikte yükleyebilirsiniz.

| Görünüm | Replay kaynağı |
| --- | --- |
| Saat ve kimlik | `RunEnd.run_id`, `status`, `windows`, olayların `t` değeri |
| Topoloji | 1 Hz `PlatformSample`, `LinkChange`, `SatcomState`, `LscDecision` rotası ve bölge aralığı |
| Yerel güven | Satır gözlemci, sütun özne. Köşegen self. Başlangıç Trusted. `TrustState` ve `HistoryCorrection` güven düzeltmeleri olay zamanında görünür |
| İddia ve LLR | `LlrUpdate`, `ClaimClass` ve iddia düzeltmeleri. Altın çizgiler kayıttaki eşiklerdir. Kesikli çizgiler ölçek işaretleridir |
| Kanal | `ChannelState` ve kanal düzeltmeleri. Kanal durumu platform güveninden ayrıdır |
| Komut | `CommandIssued`, `CommandDelivered`, `CommandVerified` veya `CommandRejected`, ardından varsa `CommandApplied`. Uygulama saatini görmek için hücrenin üstünde bekleyin |
| Günlük | Tür, gözlemci, metin ve pencere süzgeçleri. Tıklayınca ham JSON. Kabul ve ret satırlarında kayıt kimliğinin ilk sekiz karakteri, özet farkında eş özeti. Özet alanı olmayan satırda çizgi |

Gözlemci listesinden veya matris satırından seçim yapın. Günlükte tüm gözlemciler seçiliyken yerel kartlar varsayılan UAV-1'i gösterir. Hücrenin üstüne gelince kaynak ve zaman görünür. C2'de 14:00 ile 17:05 arasında ileri ve geri geçerek yerel sonucu ve kayıtlı düzeltmeyi karşılaştırın.

[JSONL okuyucu](replay_reader.py) ve [tarayıcı ayrıştırıcısı](../panel/replay.js) UTF-8, zarf, sıra ve zaman hatalarını bildiren aynı kuralları uygular. Bilinmeyen türlerin ham içeriği korunur. Tam sözleşme ve platform sayısı denetimi [T13](t13.py) içindedir. [Paketleyici](../tools/package_panel.py) harici kaynakları engeller ve satır içi betiklerle stilleri tek dosyaya alır.

## SIMDIS

[Başlatıcı](../scripts/open_simdis.ps1) → [ASI aktarımı](simdis.py) → [simVis oynatıcı](../simdis/tulpar_simdis.cpp). Windows'ta I-01 örneğindeki simVis pencere ve yerel düzlem yaklaşımı kullanılır. I-02 istek/yanıtı ve I-04 canlı akışı kullanılmaz. SDK modelleri kurulu dizinden yüklenir. Harita servisine gerek yoktur.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\open_simdis.ps1 -Build
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\open_simdis.ps1 -Observer UAV-9 -At 840
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\open_simdis.ps1 -Capture out\preview -At 1625
```

`-At` saniye alır. `-Capture` bir PNG kaydedip çıkar. 1–6 yer imi, boşluk oynat/durdur, +/- hız, sağ/sol ok beş saniye, Home başa dönüş, Esc çıkış. Gözlemciyi değiştirmek için yeniden açın. Kamera kuzey yukarı yerel düzleme sabittir. Modeller okunabilirlik için büyütülür. SUP-EP soyut bir uç noktadır. Halka gözlemciye göre renklidir, beyaz halka kendisini gösterir.

`-AsiOnly` yalnız ara dosyayı üretir. Standart ASI izlerinin yanında `#TulparRun`, `#TulparBookmark`, `#TulparPlatform`, `#TulparPoint`, `#TulparRing`, `#TulparLink`, `#TulparZone` ve `#TulparRoute` satırları bulunur. Bunlar oynatıcının dahili gösterim verileridir. Eski SDK örneği aynı kamera ve renkleri sağlamaz. SDK veya OpenGL sorunu varsa panelin topolojisini kullanın.

## Doğrulama

`python -m pytest tests/visual` okuyucuyu, zamanları, yerel güveni, paketlemeyi ve kartların okuduğu alanları sınar. [Gerçek tarayıcı testi](../tests/visual/offline.cjs) hazır paket, A/B, T15 ve derlenmiş SIMDIS ile çalışır. [Gösterim rehberi](../DEMO_RUNBOOK.md) ortamı ve sonuçları açıklar.
