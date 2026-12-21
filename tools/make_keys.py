"""Demo anahtarlarını üretir ve girdileri imzalar: python tools/make_keys.py

Her platform (data/scenario.json) ve komut kartlarında beyan edilen her operatör
için yeni bir ML-DSA-87 anahtar çifti üretir. Kayıtları ve komut kartlarını
imzalar; keys/ klasörüne yalnız açık anahtarları, imzaları ve bir özet yazar.
Gizli anahtarlar diske yazılmaz. Girdi dosyaları değişince yeniden çalıştırılır.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.crypto.signing import SigningError, prepare_keys  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python tools/make_keys.py", description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path("data"), help="girdi klasörü")
    parser.add_argument("--keys", type=Path, default=Path("keys"), help="anahtar klasörü (Git dışında)")
    args = parser.parse_args(argv)
    try:
        summary = prepare_keys(args.data, args.keys)
    except (SigningError, OSError, ValueError) as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 2
    print(f"{len(summary['identities'])} kimlik, {summary['records']} kayıt ve "
          f"{summary['commands']} komut imzalandı -> {args.keys} (liboqs {summary['liboqs']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
