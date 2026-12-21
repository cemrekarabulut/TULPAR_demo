"""Manifest ve karar özeti (plan s. 4).

Karar özeti, kararların sabit bir izdüşümünün SHA-256 özetidir: evidence, security
ve mission olayları ile LscDecision; her olaydan `t`, `type`, `observer`, `subject`
ve `payload`. `seq` (konum örneklerinin sayısına bağlıdır), `run_id`, dosya yolları
ve imza baytları özete girmez. Aynı girdi ve anahtarlarla iki run aynı özeti verir (T01).
Replay dosyası okunmaz ve yeniden üretilmez; runner'ın verdiği olay dizisi denetlenir.
"""
from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

from engine.contracts import EVENT_PRODUCERS, validate_replay_event
from engine.types import CONTRACT_VERSION, AuditResult

MANIFEST_NAME = "manifest.json"
DIGEST_NAME = "decision_digest.txt"
DECISION_EVENTS = frozenset(
    EVENT_PRODUCERS["evidence"] | EVENT_PRODUCERS["security"] | EVENT_PRODUCERS["mission"]
    | {"LscDecision"})
EXCLUDED_PAYLOAD_KEYS = frozenset({"run_id"})
_ROOT = Path(__file__).resolve().parents[2]


class AuditError(ValueError):
    """Olay dizisi tamamlanmış bir run'a ait görünmüyor; audit yazılmadı."""


def decision_lines(events: Sequence[Mapping[str, Any]]) -> list[bytes]:
    lines = []
    for event in events:
        if event["type"] not in DECISION_EVENTS:
            continue
        payload = {k: v for k, v in event["payload"].items() if k not in EXCLUDED_PAYLOAD_KEYS}
        projection = {"t": event["t"], "type": event["type"], "observer": event["observer"],
                      "subject": event["subject"], "payload": payload}
        lines.append(json.dumps(projection, sort_keys=True, separators=(",", ":"),
                                ensure_ascii=False, allow_nan=False).encode("utf-8"))
    return lines


def decision_digest(events: Sequence[Mapping[str, Any]]) -> tuple[str, int]:
    lines = decision_lines(events)
    return hashlib.sha256(b"\n".join(lines)).hexdigest(), len(lines)


def write_audit(events: Sequence[Mapping[str, Any]], input_files: Sequence[Path],
                metadata: Mapping[str, Any], out_dir: Path) -> AuditResult:
    _check_events(events)
    digest, decisions = decision_digest(events)
    counts = Counter(event["type"] for event in events)
    manifest = {
        "format": "tulpar-demo-manifest/1",
        "contract_version": CONTRACT_VERSION,
        "run_id": metadata.get("run_id"),
        "scenario_id": metadata.get("scenario_id"),
        "status": metadata.get("status"),
        "missing": list(metadata.get("missing", ())),
        "engine": _engine_commit(),
        "inputs": [_describe(Path(p)) for p in sorted(input_files, key=lambda p: _name(Path(p)))],
        "events": {"total": len(events), "by_type": dict(sorted(counts.items())),
                   "last_t_ms": events[-1]["t"]},
        "decision_digest": {"algorithm": "sha256", "value": digest, "events": decisions,
                            "event_types": sorted(DECISION_EVENTS),
                            "excluded": ["seq", "payload.run_id", "file paths", "signature bytes"]},
        "environment": {"python": platform.python_version(), "liboqs": _liboqs_version()},
    }
    texts = {MANIFEST_NAME: json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
             DIGEST_NAME: digest + "\n"}  # yazmadan önce ikisi de hazır olmalı
    out_dir = Path(out_dir)
    for name, text in texts.items():
        with (out_dir / name).open("x", encoding="utf-8", newline="\n") as file:
            file.write(text)
    return AuditResult(digest, (MANIFEST_NAME, DIGEST_NAME), len(events))


def _check_events(events: Sequence[Mapping[str, Any]]) -> None:
    if not events or events[-1].get("type") != "RunEnd":
        raise AuditError("olay dizisi RunEnd ile bitmiyor")
    last_t = 0
    for n, event in enumerate(events):
        try:
            validate_replay_event(event)
        except ValueError as exc:
            raise AuditError(f"olay {n}: {exc}") from exc
        if event["seq"] != n or event["t"] < last_t:
            raise AuditError(f"olay {n}: seq veya t sırası bozuk")
        last_t = event["t"]


def _name(path: Path) -> str:
    """Girdi dosyasının repo köküne göre adı; repo dışındaysa yalnız dosya adı."""
    try:
        return path.resolve().relative_to(_ROOT).as_posix()
    except ValueError:
        return path.name


def _describe(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    return {"name": _name(path), "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


def _engine_commit() -> dict[str, Any]:
    def git(*args: str) -> str | None:
        try:
            done = subprocess.run(["git", "-C", str(_ROOT), *args], capture_output=True, text=True,
                                  timeout=10, check=True)
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout.strip()

    commit = git("rev-parse", "HEAD")
    status = git("status", "--porcelain") if commit else None
    return {"commit": commit, "dirty": None if status is None else bool(status)}


def _liboqs_version() -> str | None:
    oqs = sys.modules.get("oqs")
    return oqs.oqs_version() if oqs is not None else None
