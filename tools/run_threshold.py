"""T15 rehearsal. Change a copy of policy.json, then inspect both real runs."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "out/a"
VARIANT = ROOT / "out/threshold"
DATA = ROOT / "data"


def read_run(folder: Path):
    with (folder / "replay.jsonl").open(encoding="utf-8") as replay:
        decisions = {}
        platforms = set()
        last = {}
        for line in replay:
            last = json.loads(line)
            if last["type"] == "PlatformSample":
                platforms.add(last["subject"])
            if last["type"] == "ClaimClass" and last["subject"] == "C1-berth3-empty":
                p = last["payload"]
                decisions[last["observer"]] = (p["llr"], p["new"], p["thresholds"]["refuted"])
    if last.get("type") != "RunEnd" or last["payload"]["status"] != "COMPLETE":
        raise ValueError(f"{folder}: COMPLETE koşu bekleniyor")
    if len(platforms) != 19 or decisions.keys() != platforms:
        raise ValueError(f"{folder}: C1 kararı eksik")
    digest = (folder / "decision_digest.txt").read_text(encoding="ascii").strip()
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if digest != manifest["decision_digest"]["value"] or len(digest) != 64:
        raise ValueError(f"{folder}: manifest ile karar özeti uyuşmuyor")
    return decisions, digest


def inputs():
    return {p.name: p.read_bytes() for p in DATA.glob("*.json")}


def main() -> int:
    before = inputs()
    recorded = json.loads((BASE / "manifest.json").read_text(encoding="utf-8"))["inputs"]
    if {Path(f["name"]).name: f["sha256"] for f in recorded} != {
            name: hashlib.sha256(raw).hexdigest() for name, raw in before.items()}:
        raise ValueError("Baseline girdiler farklı. Önce python tools/run_twice.py çalıştırın.")
    base, digest = read_run(BASE)
    policy = json.loads(before["policy.json"])
    policy["thresholds"]["refuted"] = -9000
    # Only observations and commands are signed. Their bytes and the baseline keys stay unchanged.
    with tempfile.TemporaryDirectory(dir=ROOT / "out", prefix="t15-") as folder:
        data = Path(folder)
        for name, raw in before.items():
            if name == "policy.json":
                raw = (json.dumps(policy, ensure_ascii=False, indent=2) + "\n").encode()
            (data / name).write_bytes(raw)
        subprocess.run([sys.executable, "-m", "engine", "run", "--data", str(data),
                        "--run-id", "TULPAR-DEMO-19-T15", "--out", str(VARIANT)], cwd=ROOT, check=True)
    other, changed = read_run(VARIANT)
    if inputs() != before:
        raise ValueError("Baseline girdiler değişti")
    if (base.keys() != other.keys() or set(base.values()) != {(-8832, "Refuted", -7000)}
            or set(other.values()) != {(-8832, "Reported", -9000)} or changed == digest):
        raise ValueError("T15 başarısız. Karar, eşik veya özet farkı beklenenden farklı.")
    print(f"T15 GEÇTİ · C1 {len(other)}/19 · LLR -8832 · Refuted → Reported")
    print(f"A   {digest}\nT15 {changed}\nBaseline girdiler aynı.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        sys.exit(2)
