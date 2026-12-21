"""Aynı süreçte iki gerçek run (sözleşme v0.2): runner kanıt deposunu her run başında boşaltır.

Gerçek modüllerle çalışır; paketlerden biri ya da liboqs yoksa atlanır. Boşaltma olmasaydı ikinci
run, bir gözlemcinin görünüm penceresi geriye gittiği anda EvidenceStoreError verirdi.
"""
from __future__ import annotations

import importlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
PACKAGES = ("engine.sim.runner", "engine.crypto", "engine.evidence", "engine.security",
            "engine.mission", "engine.audit")


def test_two_real_runs_in_one_process_do_not_share_evidence(tmp_path):
    for name in PACKAGES:
        try:
            importlib.import_module(name)
        except ImportError as exc:
            pytest.skip(f"{name} yüklenemedi ({exc}); tam run için bütün paketler gerekli")
    from engine.crypto.signing import prepare_keys
    from engine.sim.inputs import load_inputs
    from engine.sim.outputs import COMPLETE
    from engine.sim.ports import load_modules
    from engine.sim.runner import run

    prepare_keys(DATA, tmp_path / "keys")
    results = [run(load_inputs(DATA), load_modules(tmp_path / "keys"), tmp_path / name)
               for name in ("a", "b")]  # arada engine.evidence.reset() çağrılmıyor
    assert [result.status for result in results] == [COMPLETE, COMPLETE]
    assert results[0].audit.decision_digest == results[1].audit.decision_digest
    assert results[0].replay_path.read_bytes() == results[1].replay_path.read_bytes()
