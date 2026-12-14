# Geliştirme yapısı

Projede birimler modüle göre geliştirilir. Her ekip üyesi küçük, sürümlü test girdileriyle bağımsız başlayabilir. İlk bütünleşik koşu, ortak sözleşmelerin gerçek sağlayıcı ve tüketicilerle bağlandığı noktada yapılır.

## Planlanan dosya yerleşimi

| Yol | İçerik |
| --- | --- |
| `common/`, `schemas/` | Kimlikler, zaman, portlar, ortak veri ve replay sözleşmeleri |
| `m-mis/` | Görev durumları, HOTL komutları, misafir katılımı ve gözetim sonuçları |
| `m-evs/`, `m-sec/` | Kanıt değerlendirme ve uzlaştırma, yerel füzyon ve güvenlik durumu |
| `m-sim/`, `m-lsc/`, `scenarios/reference/` | ns-3, referans senaryo girdileri, emniyet denetimi ve gerçekleşen replay kaydı |
| `m-cry/`, `m-del/`, `app/` | Kriptografik doğrulama, teslim ve tek gerçek uygulama bileşimi |
| `m-obs/`, `viewer/` | Gözlem kaydı üretimi, SIMDIS okuyucu ve gösterim |
| `tests/` | Birim fixture’ları, sözleşme ve entegrasyon testleri, bağımsız kabul beklentileri |
| `out/` | Yerel derleme ve koşu çıktıları, Git dışında |

Kök `CMakeLists.txt` ve `CMakePresets.json`, paylaşılabilir modül hedefleriyle birlikte eklenir. Çekirdek C++ derlemesi ve gerçek ns-3/Botan bileşimi ayrı test profillerinde çalışır. SIMDIS SDK ile Windows kontrolü ayrı kanıt olarak saklanır. Ekip, kullandığı araç sürümlerini ilk çalışan modül veya bağlayıcıyla birlikte sabitler.

## İlk entegrasyon sırası

1. Ortak portu ve küçük bir olumlu/olumsuz fixture’ı sağlayıcı ile tüketici birlikte sabitler.
2. Her modül, ilgili portları test karşılıklarıyla besleyerek kendi birim testini çalıştırır.
3. M-OBS çıktısını M-EVS’ye, M-SEC yerel izin görünümünü M-MIS’e ve M-LSC cevabını yürütme akışına bağlayın.
4. Önce küçük gerçek ns-3 taşıma testi, ardından gerçek doğrulama ve teslim portları ile tek referans koşu çalıştırılır.
5. Tamamlanmış koşunun sürümlü replay ve manifesti viewer’da açılır. Bağımsız değerlendirme aynı koşuyu referans alır.

Bir test/PR kaydı karar ID’sini, fixture veya koşu kimliğini, test komutunu, sonucu ve kanıt yolunu taşır. Referans verisinde yalnız girdiler sabittir. Alıcının teslim, uygulama, görev ve emniyet sonuçları koşuda hesaplanır. Bağımsız beklenen sonuçlar modül ve viewer girdilerinden ayrı tutulur.

[Repo ana sayfası](../README.md) · [Katkı rehberi](../CONTRIBUTING.md)
