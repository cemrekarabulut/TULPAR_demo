# TULPAR Demo

**Üç Kriz, Tek Sistem** · Akademik, çevrimdışı simülasyon demosu

TULPAR, tek bir sentetik referans koşuda çelişkili gözlemlerin değerlendirilmesini, bağlantı kesintisinde yerel kararların sürmesini ve operatör komutlarının emniyet koşullarıyla birlikte uygulanmasını gösterir. Hedef, 19 temsilî platformlu 30 dakikalık koşudan en çok üç dakikalık bir SIMDIS gösterimi hazırlamaktır.

## Başlangıç

Bu repo ekip geliştirmesi için başlangıç aşamasında. İlk teslimler modül kodları, ortak veri sözleşmeleri ve bağımsız testlerdir. Çalıştırma komutları, ilk bütünleşik uygulamayla birlikte doğrulanıp eklenecek.

```bash
git clone https://github.com/cemrekarabulut/TULPAR_demo.git
cd TULPAR_demo
git fetch origin
# Örnek: M-MIS çalışma dalı
git switch -c feat/mis-hotl-command-flow origin/main
```

Dal daha önce açılmışsa `git switch --track origin/<dal-adı>` ile ona geç. Yerelde zaten varsa `git switch <dal-adı>` kullan.

## Modüller ve çalışma dalları

| İş alanı | Ana teslim | Dal |
| --- | --- | --- |
| M-MIS / HOTL | Görev, operatör komutu, gözetim ve misafir katılımı sonuçları | `feat/mis-hotl-command-flow` |
| M-EVS / M-SEC | Kanıt deposu, uzlaştırma, füzyon ve yerel güvenlik değerlendirmesi | `feat/evs-sec-evidence-assessment` |
| M-SIM / M-LSC | Referans senaryo, ns-3, emniyet değerlendirmesi ve replay üretimi | `feat/sim-lsc-reference-run` |
| Common / M-CRY / M-DEL | Ortak arayüzler, kimlik doğrulama, teslim ve uygulama entegrasyonu | `feat/cry-del-transport-integration` |
| M-OBS / Viewer | Sentetik gözlem kaydı, SIMDIS oynatımı ve görselleştirme | `feat/obs-viewer-offline-replay` |

Üç krizin girdileri tek M-SIM senaryosunda planlanır. Otomatik operatör girdileri bu takvime bağlıdır. Doğrulama, teslim, yerel güvenlik, görev ve emniyet sonuçlarını ilgili modüller hesaplar. SIMDIS tamamlanan koşunun kayıtlarını salt okunur biçimde oynatır.

## Depo rehberi

| Bağlantı | İçerik |
| --- | --- |
| [Geliştirme yapısı](docs/development.md) | Planlanan dosya yerleşimi, modül sınırları ve entegrasyon sırası |
| [Katkı rehberi](CONTRIBUTING.md) | Dal, commit, push öncesi kontrol ve PR akışı |
| [Ajan başlangıç notu](AGENTS.md) | Kodlama ajanlarının repo içinde izleyeceği ortak kurallar |
| [Pull request şablonu](.github/pull_request_template.md) | Değişiklik, karar referansı ve test kanıtı |

Repo belgelerini ve iç dosya bağlantılarını yerelde kontrol etmek için `python scripts/check_docs.py` çalıştır. GitHub’daki [Repository checks](https://github.com/cemrekarabulut/TULPAR_demo/actions/workflows/repository-checks.yml) aynı belge kontrolünü uygular. C++ modül testleri ve 19 platformlu referans koşu ayrı kabul aşamalarıdır.
