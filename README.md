# TULPAR Demo

**Üç Kriz, Tek Sistem** · Akademik, çevrimdışı simülasyon demosu

TULPAR, tek bir sentetik referans koşuda çelişkili gözlemlerin değerlendirilmesini, bağlantı kesintisinde yerel kararların sürmesini ve operatör komutlarının emniyet koşullarıyla birlikte uygulanmasını gösterir. Hedef, 19 temsilî platformlu 30 dakikalık koşudan en çok üç dakikalık bir SIMDIS gösterimi hazırlamaktır.

## Başlangıç

Demo, Python 3.12 ile tek süreçte çalışır. Bağımlılıklar `liboqs-python` (ML-DSA-87 imzası) ve `pytest`'tir; ns-3 ve C++ motoru bu demoda yoktur. Paketler arası arayüz [ortak sözleşmede](docs/contract.md) tanımlıdır.

```bash
git clone https://github.com/cemrekarabulut/TULPAR_demo.git
cd TULPAR_demo
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
python -c "import oqs"             # liboqs yoksa bir kez indirip derler
python -m pytest tests/integration
# Örnek: WP03 çalışma dalı
git switch -c feature/mission-management origin/main
```

`liboqs-python`, liboqs C kütüphanesini bulamazsa ilk `import oqs` sırasında onu GitHub'dan indirip derler; bunun için Git, CMake ve bir C derleyicisi gerekir. İnternetsiz provadan önce bu adım bir kez internet varken yapılmalıdır. Komutlar repo kökünden `python -m` ile çalıştırılır: `engine/types.py`, `engine/` klasörü içinden çalıştırılan betiklerde Python'un `types` modülünü gölgeler.

Dal daha önce açılmışsa `git switch --track origin/<dal-adı>` ile ona geç. Yerelde zaten varsa `git switch <dal-adı>` kullan.

Bütün paketler birleştiğinde gerçek run şöyle çalışır:

```bash
python tools/make_keys.py          # keys/: açık anahtarlar ve girdilerin imzaları; girdi değişince yeniden
python -m engine run --out out/a
python tools/run_twice.py          # T01: iki run, karar özetleri aynı olmalı
```

## Modüller ve çalışma dalları

| Paket | Sahip | Kod ve veri | Dal |
| --- | --- | --- | --- |
| WP01 Security & Decision | Berra | `engine/security/`, `data/policy.json`, `data/adversary.json` | `feature/security-engine` |
| WP02 Simulation & Communication | Çağlar | `engine/sim/`, `engine/__main__.py`, `data/scenario.json` | `feature/simulation-engine` |
| WP03 Mission & Scenario Data | Cemre | `engine/mission/`, `data/operator_cards.json`, `data/observations.json`, `tools/gen_observations.py` | `feature/mission-management` |
| WP04 Crypto, Evidence & Integration | Özgür | `engine/types.py`, `engine/contracts.py`, `engine/crypto/`, `engine/evidence/`, `engine/audit/`, `schemas/`, `fixtures/` | `feature/evidence-crypto` |
| WP05 Visualization | Berkan | `viewer/`, `panel/`, `tools/package_panel.py` | |

Her paketin testleri `tests/<alan>/` altındadır. Bir dosyanın tek yazma sahibi vardır; başka paketin dosyasında hata görülürse sahibine bildirilir.

Üç krizin girdileri tek senaryo dosyasında (`data/scenario.json`) planlanır. Otomatik operatör girdileri bu takvime bağlıdır. Doğrulama, teslim, yerel güvenlik, görev ve emniyet sonuçlarını ilgili modüller hesaplar. SIMDIS tamamlanan koşunun kayıtlarını salt okunur biçimde oynatır.

## Depo rehberi

| Bağlantı | İçerik |
| --- | --- |
| [Geliştirme yapısı](docs/development.md) | Planlanan dosya yerleşimi, modül sınırları ve entegrasyon sırası |
| [Ortak sözleşme](docs/contract.md) | Paketler arası işlevler, olaylar, girdi şemaları ve açık kararlar |
| [Katkı rehberi](CONTRIBUTING.md) | Dal, commit, push öncesi kontrol ve PR akışı |
| [Ajan başlangıç notu](AGENTS.md) | Kodlama ajanlarının repo içinde izleyeceği ortak kurallar |
| [Pull request şablonu](.github/pull_request_template.md) | Değişiklik, karar referansı ve test kanıtı |

Repo belgelerini ve iç dosya bağlantılarını yerelde kontrol etmek için `python scripts/check_docs.py` çalıştır. GitHub’daki [Repository checks](https://github.com/cemrekarabulut/TULPAR_demo/actions/workflows/repository-checks.yml) aynı belge kontrolünü uygular. Paket testleri ve 19 platformlu referans run ayrı kabul aşamalarıdır.
