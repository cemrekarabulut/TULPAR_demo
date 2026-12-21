"""Komut satırı: python -m engine run --out out/a"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from engine.contracts import SetupError
from engine.sim.inputs import load_inputs
from engine.sim.outputs import COMPLETE, OutputConflictError, clear_outputs
from engine.sim.ports import MissingModuleError, load_modules
from engine.sim.runner import RunResult, run
from engine.sim.scenario import InputError


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python -m engine")
    commands = parser.add_subparsers(dest="command", required=True)
    cmd = commands.add_parser("run", help="senaryoyu çalıştır ve replay üret")
    cmd.add_argument("--out", type=Path, required=True, help="çıktı klasörü")
    cmd.add_argument("--data", type=Path, default=Path("data"), help="girdi klasörü")
    cmd.add_argument("--keys", type=Path, default=Path("keys"), help="demo anahtar klasörü")
    cmd.add_argument("--run-id", help="varsayılan: senaryo kimliği")
    cmd.add_argument("--allow-incomplete", action="store_true",
                     help="eksik modül/girdiyle geliştirme koşusu; çıktı INCOMPLETE olarak işaretlenir")
    args = parser.parse_args(argv)
    try:
        result = _run(args)
    except (InputError, MissingModuleError, OutputConflictError, SetupError) as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 2
    except ImportError as exc:  # ör. liboqs kurulmamış veya derlenmemiş
        print(f"HATA: bağımlılık yüklenemedi: {exc}", file=sys.stderr)
        return 2
    print(f"{result.status}: {result.event_count} olay -> {result.replay_path} (run_id={result.run_id})")
    if result.undelivered_records:
        print(f"UYARI: {len(result.undelivered_records)} kayıt koşu sonuna kadar hedefine ulaşmadı "
              "(RunEnd.undelivered_records)", file=sys.stderr)
    if result.status != COMPLETE:
        print("Bu çıktı final sunumda kullanılamaz. Eksikler:", file=sys.stderr)
        for item in result.missing:
            print(f"  - {item}", file=sys.stderr)
    return 0


def _run(args: argparse.Namespace) -> RunResult:
    try:
        inputs = load_inputs(args.data, allow_missing=args.allow_incomplete)
        modules = load_modules(args.keys, allow_missing=args.allow_incomplete)
    except BaseException:  # koşu hiç başlamadı; başlasaydı run() temizlerdi
        for name in clear_outputs(args.out):
            print(f"UYARI: {args.out / name} bu koşunun çıktısı değil, dokunulmadı", file=sys.stderr)
        raise
    return run(inputs, modules, args.out, args.run_id)


if __name__ == "__main__":
    sys.exit(main())
