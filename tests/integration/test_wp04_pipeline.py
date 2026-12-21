"""WP04 + WP02 entegrasyonu: gerçek runner, gerçek ML-DSA-87, gerçek kanıt deposu ve audit.

WP02 (engine.sim) dalda yoksa atlanır. Security ve mission bu testte bağlanmaz;
run bu yüzden INCOMPLETE olur. Ölçülen şey kripto, depo, uzlaştırma ve audit'in
runner içinde doğru çalışmasıdır, tam demo değil.
"""
from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path

import pytest

pytest.importorskip("engine.sim.runner", reason="WP02 bu dalda yok")
from fixtures.liboqs import require_liboqs  # noqa: E402

require_liboqs()


from engine import audit, crypto, evidence  # noqa: E402
from engine.audit import decision_digest  # noqa: E402
from engine.contracts import validate_replay_event  # noqa: E402
from engine.crypto import record_id  # noqa: E402
from engine.crypto.signing import prepare_keys  # noqa: E402
from engine.sim.inputs import load_inputs  # noqa: E402
from engine.sim.outputs import INCOMPLETE  # noqa: E402
from engine.sim.ports import Modules  # noqa: E402
from engine.sim.runner import run  # noqa: E402
from fixtures.wp04 import card, record  # noqa: E402

MINI = Path(__file__).resolve().parents[2] / "tests" / "sim" / "mini" / "scenario.json"
OBSERVATIONS = [
    record("OBS-A1", 5_500, "UAV-1"),            # bağlantı açıkken, herkese
    record("OBS-A2", 25_000, "UAV-1"),           # 20-40 s kesintisinde: USV-3'e pull ile geç ulaşır
]
ADVERSARY = [
    record("OBS-F3", 30_000, "USV-1", "D", recipients=["A"]),   # çelişkili çift: ikisi de geçerli
    record("OBS-F3", 30_000, "USV-1", "N", recipients=["A"]),
    record("OBS-X", 31_000, "USV-3", signedBy="USV-1"),        # USV-3 adına sahte imza
]
CARDS = [card("CMD-1", 10_000, ["UAV-1"], signers=["OP-1", "OP-2"]),
         card("CMD-2", 12_000, ["USV-3"], signers=["OP-1", "OP-1"]),   # aynı operatör iki kez
         card("CMD-3", 14_000, ["USV-1"], signers=["OP-2"])]           # tek imzalı sahte komut


@pytest.fixture
def data(tmp_path):
    if not MINI.is_file():
        pytest.skip("WP02 mini senaryosu yok")
    folder = tmp_path / "data"
    folder.mkdir()
    shutil.copyfile(MINI, folder / "scenario.json")
    for name, items in (("observations.json", OBSERVATIONS), ("adversary.json", ADVERSARY),
                        ("operator_cards.json", CARDS)):
        (folder / name).write_text(json.dumps(items), encoding="utf-8")
    return folder


def _run(data, keys, out):
    evidence.reset()  # aynı süreçte yeni run
    modules = Modules(crypto=crypto, evidence=evidence, audit=audit,
                      key_context=crypto.load_key_context(keys))
    result = run(load_inputs(data, allow_missing=True), modules, out)
    events = [json.loads(line) for line in result.replay_path.read_text(encoding="utf-8").splitlines()]
    return result, events


def test_real_crypto_and_evidence_inside_the_runner(data, tmp_path):
    prepare_keys(data, tmp_path / "keys")
    result, events = _run(data, tmp_path / "keys", tmp_path / "out")
    assert result.status == INCOMPLETE  # security ve mission bağlı değil
    for event in events:
        validate_replay_event(event)

    accepted = Counter((e["observer"], e["payload"]["obs_id"]) for e in events if e["type"] == "RecordAccepted")
    rejected = [(e["observer"], e["payload"]["reason"]) for e in events if e["type"] == "RecordRejected"]
    assert accepted[("USV-3", "OBS-A2")] == 1                       # geç gelen kayıt pull ile girdi
    late = [e for e in events if e["type"] == "RecordAccepted" and e["observer"] == "USV-3"
            and e["payload"]["obs_id"] == "OBS-A2"]
    assert late[0]["payload"]["via"] == "pull" and late[0]["payload"]["window"] == 5 and late[0]["t"] > 40_000
    assert accepted[("UAV-1", "OBS-F3")] == 2                       # F3 çifti ikisi de saklandı
    assert ("USV-3", "OBS-X") not in accepted
    # "ALL" alıcısı adına imza atılan USV-3'ü de kapsar; sahte imza her alıcıda reddedilir.
    assert sorted(rejected) == [("UAV-1", "bad-signature"), ("USV-1", "bad-signature"),
                                ("USV-3", "bad-signature")]
    assert any(e["type"] == "PullDone" for e in events)

    verdicts = {(e["observer"], e["type"], e["payload"].get("reason")) for e in events
                if e["type"] in ("CommandVerified", "CommandRejected")}
    assert verdicts == {("UAV-1", "CommandVerified", None), ("USV-3", "CommandRejected", "duplicate-signer"),
                        ("USV-1", "CommandRejected", "insufficient-signers")}

    out = tmp_path / "out"
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == INCOMPLETE and manifest["events"]["total"] == len(events)
    digest = (out / "decision_digest.txt").read_text(encoding="utf-8").strip()
    assert digest == decision_digest(events)[0] == result.audit.decision_digest


def test_two_runs_and_new_keys_give_the_same_decision_digest(data, tmp_path):
    """T01 (süreç içi): imzalar her anahtar üretiminde değişir, karar özeti değişmez."""
    prepare_keys(data, tmp_path / "keys-1")
    prepare_keys(data, tmp_path / "keys-2")
    first, events_1 = _run(data, tmp_path / "keys-1", tmp_path / "a")
    second, events_2 = _run(data, tmp_path / "keys-1", tmp_path / "b")
    third, _ = _run(data, tmp_path / "keys-2", tmp_path / "c")
    assert first.audit.decision_digest == second.audit.decision_digest == third.audit.decision_digest
    assert events_1 == events_2
    ids = {e["payload"]["record_id"] for e in events_1 if e["type"] == "RecordAccepted"}
    assert record_id(OBSERVATIONS[0]) in ids
