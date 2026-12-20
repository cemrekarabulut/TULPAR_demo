# Geliştirme yapısı

Projede birimler modüle göre geliştirilir. Her ekip üyesi küçük, sürümlü test girdileriyle bağımsız başlayabilir. İlk bütünleşik koşu, ortak sözleşmelerin gerçek sağlayıcı ve tüketicilerle bağlandığı noktada yapılır.

## Planlanan dosya yerleşimi

| Yol | İçerik |
| --- | --- |
| `engine/types.py`, `engine/contracts.py`, `schemas/` | Ortak kimlikler, olay zarfları, paket arayüzleri ve JSON şemaları ([ortak sözleşme](contract.md)) |
| `engine/sim/`, `engine/__main__.py` | Saat, senaryo, ağ ve SATCOM, LSC, runner ve tek replay yazıcısı |
| `engine/crypto/`, `engine/evidence/`, `engine/audit/` | ML-DSA-87 doğrulama, yerel kanıt deposu ve uzlaştırma, manifest ve karar özeti |
| `engine/security/` | Gözlem birleştirme, kanal ve platform güven durumu, geçmiş düzeltmesi |
| `engine/mission/` | Görev durumları, operatör komutları ve LSC istekleri |
| `viewer/`, `panel/` | SIMDIS oynatımı ve çevrimdışı HTML paneli; tamamlanmış replay'i salt okunur açar |
| `data/` | Sabit sentetik girdiler: senaryo, gözlemler, saldırgan kayıtları, operatör kartları, politika |
| `tools/` | Anahtar üretimi, gözlem üreteci, iki run karşılaştırması, panel paketleme |
| `tests/`, `fixtures/` | Paket, sözleşme ve entegrasyon testleri; yalnız testlerde kullanılan sentetik örnekler |
| `keys/`, `out/` | Yerel demo anahtarları ve run çıktıları, Git dışında |

Ortam Python 3.12'dir: tek süreç, tek thread, standart kütüphane, `liboqs-python` ve `pytest` ([requirements.txt](../requirements.txt)). SIMDIS SDK dosyaları repoya konmaz; SDK ile Windows kontrolü ayrı kanıt olarak saklanır.

## İlk entegrasyon sırası

1. Ortak sözleşme `main`'e girer; paket dalları güncel `main`'den açılır veya üzerine rebase edilir.
2. Her paket, ilgili arayüzleri test karşılıklarıyla besleyerek kendi testlerini çalıştırır. Test karşılıkları `tests/` altında kalır.
3. Runner önce gerçek crypto ve evidence paketlerine, ardından security ve mission paketlerine bağlanır.
4. `python -m engine run --out out/a` ve `--out out/b` aynı girdilerle çalıştırılır; iki karar özeti eşleşmelidir (T01).
5. Tamamlanmış run'ın replay'i ve manifesti viewer'da ve panelde açılır. Bağımsız değerlendirme aynı run'ı referans alır.

Bir test/PR kaydı karar ID’sini, fixture veya koşu kimliğini, test komutunu, sonucu ve kanıt yolunu taşır. Referans verisinde yalnız girdiler sabittir. Alıcının teslim, uygulama, görev ve emniyet sonuçları koşuda hesaplanır. Bağımsız beklenen sonuçlar modül ve viewer girdilerinden ayrı tutulur.

[Repo ana sayfası](../README.md) · [Katkı rehberi](../CONTRIBUTING.md)
