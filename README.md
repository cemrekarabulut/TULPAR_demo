# TULPAR Demo · Üç Kriz, Tek Sistem

COMP 4910 için çevrimdışı, sentetik 19 platformlu bir gösterim. Motor 30 dakikalık devriyeyi ve son 5 saniyelik kanıt penceresini tek süreçte işler. Aynı `replay.jsonl` dosyası SIMDIS ve bağımsız HTML panelde açılır.

## Başlangıç

Windows'ta Python 3.12 kullanın. İlk kurulumda Git, Visual Studio C++ araçları ve CMake gerekir. Sunumdan önce [kurulum, prova ve yedek planını](DEMO_RUNBOOK.md) izleyin. Komutları depo kökünden PowerShell'de çalıştırın.

```powershell
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py -c "import oqs; print(oqs.oqs_version())"
& $py tools/make_keys.py
& $py tools/run_twice.py
& $py -m viewer.t13 out/a/replay.jsonl data/scenario.json
& $py tools/package_panel.py
```

`out/panel/replay_viewer.html` dosyasını açıp `out/a/replay.jsonl` seçin. A ve B alanlarına ilgili klasörlerden `manifest.json` veya `decision_digest.txt` yükleyin. Eşik provası için `& $py tools/run_threshold.py` çalıştırıp `out/threshold/replay.jsonl` açın.

SDK kuruluysa ilk açılışta aşağıdaki komutu kullanın. Sonraki açılışlarda `-Build` gerekmez.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\open_simdis.ps1 -Build
```

## Modüller ve çalışma dalları

Tüm paketlerin sahibi Çağlar. Dört özellik dalı ve ortak altyapı `chore/integrate-all` geçmişinde birleşti. Sözleşme ve demo teslimi `feat/contract-v0.3` üzerinde devam etti. Yedek dal `chore/demo-backup-20261221`.

| Paket | Sahip | Sorumluluk |
| --- | --- | --- |
| WP01 | Çağlar | `engine/security/`, politika, saldırgan kayıtları ve yerel kararlar |
| WP02 | Çağlar | `engine/sim/`, `engine/__main__.py`, senaryo, bağlantı takvimi, LSC ve replay |
| WP03 | Çağlar | `engine/mission/`, görevler, komut kartları ve gözlem üreteci |
| WP04 | Çağlar | Ortak tipler, şemalar, ML-DSA-87, kanıt deposu, uzlaştırma ve audit |
| WP05 | Çağlar | `viewer/`, `panel/`, `simdis/`, çevrimdışı paket ve Windows başlatıcısı |

Motor Python'dur. Ağ erişilebilirliği sabit takvim ve BFS ile belirlenir. C++ yalnızca SIMDIS oynatıcısında kullanılır. Görev, güvenlik ve emniyet sonuçları motor tarafından üretilir. ns-3, canlı ağ ve gerçek araç kontrolü kapsam dışıdır.

## Depo rehberi

- [Kabul sonuçları ve gösterim sırası](DEMO_RUNBOOK.md)
- [Geliştirme ve testler](docs/development.md) · [Sözleşme v0.3](docs/contract.md)
- [SIMDIS ve panel](viewer/README.md)
- [Katkı rehberi](CONTRIBUTING.md) · [Çalışma kuralları](AGENTS.md) · [PR şablonu](.github/pull_request_template.md)

`python scripts/check_docs.py` belge bağlantılarını denetler. `keys/`, `out/`, `build/` ve SDK paketleri Git dışında kalır.
