# TULPAR Demo çalışma kuralları

- İlk olarak [repo ana sayfasını](README.md), [katkı rehberini](CONTRIBUTING.md) ve [geliştirme yapısını](docs/development.md) oku.
- WP01–WP05 tek sahipte (Çağlar). Aktif dalı doğrula. Paylaşılan sözleşmeleri sağlayıcı, tüketici, şema ve testlerle birlikte değiştir. Karar değişikliklerini sahibine sor.
- Ayrı kriz uygulamaları açmak yerine tek senaryo takvimini (`data/scenario.json`) kullan. Sentetik senaryo ve otomatik operatör girdileri sabittir. Sonuçları ilgili modüller hesaplar.
- Bağımsız geliştirmede kullanılan test karşılıkları test hedeflerinde kalır. Entegre koşu gerçek modüllerle çalışır ve görüntüleyici tamamlanmış replay’i salt okunur açar.
- İş alanının testini ve `python scripts/check_docs.py` kontrolünü çalıştır. Çalıştırılan komut, sonuç ve bekleyen doğrulamayı bildir.
- Dal ve commit biçimi için [katkı rehberini](CONTRIBUTING.md#commit-ve-pr-başlıkları) kullan. Atanan değişiklik yetkisi kapsamında ilerle ve harici GitHub işlemlerine ilişkin kullanıcı talebini izle.
