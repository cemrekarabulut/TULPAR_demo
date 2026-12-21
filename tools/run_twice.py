"""T01: aynı girdi ve anahtarlarla iki gerçek run, karar özetleri aynı olmalı.

python tools/run_twice.py [--data data] [--keys keys] [--out out]

Her run ayrı bir süreçte `python -m engine run` ile çalışır. İki run da
COMPLETE olmalı ve decision_digest.txt dosyaları eşleşmelidir; replay
dosyalarının bayt düzeyinde eşleşip eşleşmediği ayrıca yazılır.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_once(out: Path, data: Path, keys: Path) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "engine", "run", "--data", str(data), "--keys", str(keys),
               "--out", str(out)]
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python tools/run_twice.py")
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--keys", type=Path, default=Path("keys"))
    parser.add_argument("--out", type=Path, default=Path("out"))
    args = parser.parse_args(argv)

    results = {}
    for label in ("a", "b"):
        out = args.out / label
        done = run_once(out, args.data, args.keys)
        print(f"[{label}] {done.stdout.strip() or done.stderr.strip()}")
        if done.returncode != 0:
            print(f"BAŞARISIZ: run {label} çıkış kodu {done.returncode}\n{done.stderr}", file=sys.stderr)
            return 1
        manifest = json.loads((ROOT / out / "manifest.json").read_text(encoding="utf-8"))
        digest = (ROOT / out / "decision_digest.txt").read_text(encoding="utf-8").strip()
        replay = hashlib.sha256((ROOT / out / "replay.jsonl").read_bytes()).hexdigest() \
            if (ROOT / out / "replay.jsonl").is_file() else None
        results[label] = (manifest["status"], digest, replay)

    (status_a, digest_a, replay_a), (status_b, digest_b, replay_b) = results["a"], results["b"]
    print(f"karar özeti a: {digest_a}\nkarar özeti b: {digest_b}")
    print(f"replay bayt düzeyinde aynı: {'evet' if replay_a and replay_a == replay_b else 'hayır'}")
    if status_a != "COMPLETE" or status_b != "COMPLETE":
        print(f"BAŞARISIZ: run'lar tamamlanmış değil ({status_a}, {status_b}); "
              "eksik modül veya girdiyle T01 kanıtlanamaz", file=sys.stderr)
        return 1
    if digest_a != digest_b:
        print("BAŞARISIZ: karar özetleri farklı", file=sys.stderr)
        return 1
    print("T01 GEÇTİ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
