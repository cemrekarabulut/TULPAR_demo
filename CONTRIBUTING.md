# TULPAR’a katkı

## Çalışma dalı

[Paketler](README.md#modüller-ve-çalışma-dalları) tek sahipte. Demo değişiklikleri için bütünleşik sürümü taban al. Dal biçimi `<type>/<scope>-<work-item>`. Küçük ASCII harfler, rakamlar ve kısa çizgiler kullan.

Modül, ortak veri sözleşmesi veya entegrasyonun tek bir sorumluluğuna odaklan. Ortak bir arayüz değişirse üretici ve tüketici aynı PR’da alanı, sürümü ve test fixture’ını birlikte günceller. Bunun dışındaki projenin teknik kararları için ekibin paylaştığı uygulama rehberini kullan.

## Commit ve PR başlıkları

Biçim `<type>(<scope>): <summary>`. `scope` ilgili modülü veya altyapıyı belirtir. Özeti İngilizce, kısa ve emir kipinde yaz.

| Tür | Örnek |
| --- | --- |
| Özellik | `feat(m-mis): evaluate scoped operator commands` |
| Hata düzeltmesi | `fix(m-sim): preserve command expiry during retries` |
| Test | `test(m-sim): cover rejected return movement` |
| Bağımlılık | `build(deps): pin liboqs-python and pytest` |
| CI | `ci(actions): run repository documentation checks` |
| Belge | `docs(demo): document the offline replay procedure` |
| Yapılandırma | `chore(repo): initialize the demo repository` |

Değişiklik kapsamı birden fazla karar gerektiriyorsa commit gövdesinde gerçek karar ID’lerini ve ilgili testleri belirt. PR başlığı aynı biçimi izler.

## Push öncesi

```bash
git status --short --branch
git diff --check
git diff --cached --check
python scripts/check_docs.py
git log --reverse --format=%s origin/main..HEAD
```

Windows’ta Python komutu `py -3 scripts/check_docs.py` olarak da çalıştırılabilir. Paketinin testlerini ayrıca çalıştır (`python -m pytest tests/<alan>`). Ortak arayüz veya entegrasyon değişikliklerinde, eklenen gerçek entegrasyon testinin günlüğünü PR’a bağla. Geliştirme testiyle gerçek referans koşuyu PR’da ayrı belirt.

## İnceleme ve teslim

1. Yalnızca onaylanan dalı gönder. PR açma, birleştirme ve `main` değişiklikleri için ayrıca onay al.
2. [PR şablonuna](.github/pull_request_template.md) değişiklik kapsamı, kontrol komutu, gözlenen sonuç ve bekleyen doğrulamaları ekle.
3. Ortak arayüz değiştiyse ilgili sağlayıcı ve tüketiciyle fixture uyumunu kontrol et.
4. İşlem sonuçlarını üreten testler ile replay üzerinden yalnız görüntülenen kanıtları ayrı kaydet.

Repo içinde yalnız ekipçe paylaşılmasına izin verilen sentetik örnekleri tut. Özel anahtarları, kişisel belgeleri, SDK paketlerini ve büyük koşu çıktılarını sürüm kontrolü dışında tut.
