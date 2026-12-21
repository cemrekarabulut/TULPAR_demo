"""T13 denetimi ve ReplayView zaman indeksi testleri (WP05).

Sentetik testler küçük, nötr TEST ONLY senaryo ve replay'le çalışır (TEST-A, TEST-B). Gerçek
replay testi yalnız ortam değişkenleri verilirse çalışır, aksi halde atlanır:
    TULPAR_REPLAY=<replay.jsonl> TULPAR_SCENARIO=<scenario.json> python -m pytest tests/visual/test_t13.py
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from viewer import load_replay
from viewer.t13 import check_t13, main

SCENARIO = {
    "scenario_id": "TEST-ONLY-MINI",
    "time": {"window_ms": 1000, "end_ms": 3000, "sample_period_ms": 1000, "last_sample_ms": 2000},
    "platforms": [{"id": "TEST-A"}, {"id": "TEST-B"}],
}


def sample(pid: str) -> dict:
    return {"kind": "TEST", "group": "T", "x_cm": 0, "y_cm": 0, "z_cm": 0,
            "lat_deg": 0.0, "lon_deg": 0.0, "course_deg": 0}


def build(drop=None, extra=(), end_t=3000, windows=3, end_type="RunEnd") -> list[dict]:
    drafts = []
    for t in (0, 1000, 2000):
        for pid in ("TEST-A", "TEST-B"):
            if drop != (pid, t):
                drafts.append((t, "PlatformSample", None, pid, sample(pid)))
    drafts += list(extra)
    drafts.sort(key=lambda d: d[0])
    drafts.append((end_t, end_type, None, None, {
        "run_id": "TEST-ONLY-RUN", "scenario_id": "TEST-ONLY-MINI", "status": "INCOMPLETE / TEST ONLY",
        "missing": [], "windows": windows, "undelivered_commands": [], "undelivered_records": []}))
    return [{"seq": i, "t": t, "type": typ, "observer": obs, "subject": sub, "payload": pay}
            for i, (t, typ, obs, sub, pay) in enumerate(drafts)]


def view_of(tmp_path: Path, events: list[dict], name: str = "replay.jsonl"):
    path = tmp_path / name
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    return load_replay(path)


# ReplayView: RunId, TEST ONLY ve zaman indeksi

def test_run_id_and_status_come_from_run_end(tmp_path):
    view = view_of(tmp_path, build())
    assert view.run_id == "TEST-ONLY-RUN" and view.run_end["scenario_id"] == "TEST-ONLY-MINI"
    assert view.test_only  # dosya adı düz, durum INCOMPLETE / TEST ONLY


def test_replay_without_run_end_has_no_run_id(tmp_path):
    view = view_of(tmp_path, build()[:-1])
    assert view.run_id is None and view.run_end is None and not view.test_only


def test_time_index(tmp_path):
    view = view_of(tmp_path, build())
    assert view.index_at(-1) == 0
    assert view.index_at(0) == 2 and view.index_at(999) == 2 and view.index_at(1000) == 4
    assert view.index_at(10**9) == len(view.events)
    window = view.events_between(1000, 2000)
    assert [e["t"] for e in window] == [1000, 1000]


# T13

def test_complete_mini_replay_passes(tmp_path):
    assert check_t13(view_of(tmp_path, build()), SCENARIO) == []


@pytest.mark.parametrize("events, expected", [
    (build(drop=("TEST-B", 1000)), "konum örneği 5, beklenen 2 × 3 = 6"),
    (build(drop=("TEST-B", 1000)), "eşleşmeyen platform: TEST-B"),
    (build(extra=[(1000, "PlatformSample", None, "TEST-C", sample("TEST-C"))]), "senaryoda olmayan platform örneği: TEST-C"),
    (build(extra=[(1000, "SampleEvent", None, None, {})]), "sözleşmede olmayan olay türü: SampleEvent"),
    (build(extra=[(1000, "LinkChange", None, "x", {"a": "TEST-A"})]), "dondurulmuş payload alanı eksik: seq"),
    (build(end_t=2500), "RunEnd t 2500, beklenen 3000"),
    (build(windows=4), "RunEnd windows 4, beklenen 3"),
    (build()[:-1], "tam bir RunEnd en sonda olmalı (0 bulundu)"),
])
def test_t13_reports_problems(tmp_path, events, expected):
    problems = check_t13(view_of(tmp_path, events), SCENARIO)
    assert any(expected in p for p in problems), problems


def test_last_sample_must_be_in_last_window(tmp_path):
    scenario = json.loads(json.dumps(SCENARIO))
    scenario["time"]["end_ms"] = 4000  # son pencere [3000, 4000); son örnek 2000 dışarıda
    problems = check_t13(view_of(tmp_path, build(end_t=4000, windows=4)), scenario)
    assert any("son pencerede değil" in p for p in problems), problems


def test_cli_pass_and_fail(tmp_path, capsys):
    scenario = tmp_path / "scenario.json"
    scenario.write_text(json.dumps(SCENARIO), encoding="utf-8")
    good = tmp_path / "good.jsonl"
    good.write_text("".join(json.dumps(e) + "\n" for e in build()), encoding="utf-8")
    assert main([str(good), str(scenario)]) == 0 and "T13 PASS" in capsys.readouterr().out
    bad = tmp_path / "bad.jsonl"
    bad.write_text("".join(json.dumps(e) + "\n" for e in build(windows=9)), encoding="utf-8")
    assert main([str(bad), str(scenario)]) == 1 and "T13 FAIL" in capsys.readouterr().out
    assert main([]) == 2


# Gerçek motor replay'i (isteğe bağlı)

REAL_REPLAY = os.environ.get("TULPAR_REPLAY")
REAL_SCENARIO = os.environ.get("TULPAR_SCENARIO")


@pytest.mark.skipif(not (REAL_REPLAY and REAL_SCENARIO), reason="TULPAR_REPLAY ve TULPAR_SCENARIO verilmedi")
def test_t13_on_real_engine_replay():
    view = load_replay(REAL_REPLAY)
    scenario = json.loads(Path(REAL_SCENARIO).read_text(encoding="utf-8"))
    assert check_t13(view, scenario) == []
    assert view.run_id is not None
