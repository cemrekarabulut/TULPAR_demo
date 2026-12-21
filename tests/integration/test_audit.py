"""WP04 audit testleri: manifest, karar özeti ve bozuk olay dizisinin reddi (T01 parçası)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from engine.audit import DIGEST_NAME, MANIFEST_NAME, AuditError, decision_digest, write_audit
from engine.contracts import REQUIRED_PAYLOAD


def _events(*, samples=1, run_id="RUN-A", value="D"):
    events = []

    def add(t, type_, payload, observer=None, subject=None):
        events.append({"seq": len(events), "t": t, "type": type_, "observer": observer,
                       "subject": subject, "payload": payload})

    for n in range(samples):
        add(n * 1000, "PlatformSample", {k: 0 for k in REQUIRED_PAYLOAD["PlatformSample"]}, subject="UAV-1")
    add(5000, "RecordAccepted", {"record_id": "r1", "obs_id": "O1", "window": 0, "via": "push"},
        "USV-3", "UAV-1")
    add(5000, "ClaimClass", {"window": 1, "old": None, "new": "Reported", "llr": 0,
                             "thresholds": {"corroborated": 4000, "confirmed": 7000, "refuted": -7000},
                             "reason": "test", "claim": "C1", "value": value}, "USV-3", "C1")
    add(10_000, "RunEnd", {"run_id": run_id, "scenario_id": "S", "status": "COMPLETE", "missing": [],
                           "windows": 2, "undelivered_commands": [], "undelivered_records": []})
    return events


def _write(tmp_path, events, name="out"):
    out = tmp_path / name
    out.mkdir()
    data = tmp_path / "scenario.json"
    data.write_text("{}", encoding="utf-8")
    meta = {"run_id": events[-1]["payload"].get("run_id"), "scenario_id": "S", "status": "COMPLETE",
            "missing": []}
    return out, write_audit(tuple(events), (data,), meta, out)


def test_writes_manifest_and_digest(tmp_path):
    events = _events()
    out, result = _write(tmp_path, events)
    assert result.files == (MANIFEST_NAME, DIGEST_NAME) and result.event_count == len(events)
    assert sorted(p.name for p in out.iterdir()) == sorted(result.files)
    assert (out / DIGEST_NAME).read_text(encoding="utf-8") == result.decision_digest + "\n"
    manifest = json.loads((out / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert manifest["decision_digest"]["value"] == result.decision_digest
    assert manifest["decision_digest"]["events"] == 2
    assert manifest["events"]["by_type"] == {"ClaimClass": 1, "PlatformSample": 1, "RecordAccepted": 1,
                                             "RunEnd": 1}
    # --basetemp can point inside the repo. Only external input paths lose their directory.
    root = Path(__file__).resolve().parents[2]
    data = tmp_path.resolve() / "scenario.json"
    expected = data.relative_to(root).as_posix() if data.is_relative_to(root) else data.name
    assert manifest["inputs"][0]["name"] == expected
    assert len(manifest["inputs"][0]["sha256"]) == 64
    assert set(manifest["engine"]) == {"commit", "dirty"}
    assert str(tmp_path) not in (out / MANIFEST_NAME).read_text(encoding="utf-8")


def test_digest_ignores_seq_and_run_id_but_not_decisions():
    base, _ = decision_digest(_events())
    assert decision_digest(_events(samples=3, run_id="RUN-B"))[0] == base
    assert decision_digest(_events(value="N"))[0] != base


@pytest.mark.parametrize("breaks", [
    lambda e: e.pop(),                                   # RunEnd yok
    lambda e: e[1].update(seq=7),                        # seq atlıyor
    lambda e: e[2].update(t=1),                          # zaman geriye gidiyor
    lambda e: e[1].update(type="Unknown"),               # sözleşmede olmayan olay
])
def test_rejects_broken_event_sequences(tmp_path, breaks):
    events = _events()
    breaks(events)
    with pytest.raises(AuditError):
        _write(tmp_path, events)
    assert list((tmp_path / "out").iterdir()) == []


def test_does_not_overwrite_existing_outputs(tmp_path):
    out, _ = _write(tmp_path, _events())
    with pytest.raises(FileExistsError):
        write_audit(tuple(_events()), (), {"run_id": "x"}, out)


def test_manifest_without_git(tmp_path, monkeypatch):
    def no_git(*args, **kwargs):
        raise OSError("git yok")

    monkeypatch.setattr(subprocess, "run", no_git)
    out, _ = _write(tmp_path, _events())
    manifest = json.loads((out / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert manifest["engine"] == {"commit": None, "dirty": None}


def test_failure_while_rendering_writes_nothing(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(TypeError):
        write_audit(tuple(_events()), (), {"run_id": object()}, out)  # JSON'a çevrilemeyen meta veri
    assert list(out.iterdir()) == []
