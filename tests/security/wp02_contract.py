"""Run explicitly with the WP02 branch available. This is NOT a full demo run."""

import json
from dataclasses import replace
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from engine import security, sim
from engine.sim.inputs import Transmission, load_inputs
from engine.sim.ports import Modules, load_modules
from engine.sim.runner import INCOMPLETE, run

from conftest import DATA, reports


class TestInputs:
    """Test-only verification outcomes and append-only local snapshots.

    Keep both bodies of a conflicting pair even when they share an obsId.
    """

    __test__ = False

    def __init__(self):
        self.local = {}

    def verify_record(self, record, key_context):
        identity = record["obsId"] + "/" + record["value"]
        return SimpleNamespace(valid=True, record_id=identity, events=())

    def ingest(self, observer, batch):
        local = self.local.setdefault(observer, {})
        affected = set()
        for body, check in batch:
            if check.record_id not in local:
                local[check.record_id] = (body, check)
                affected.add(body["t"] // 5000)
        return SimpleNamespace(events=(), affected_windows=tuple(sorted(affected)))

    def reconcile(self, observer, peer, peer_digest, eligible):
        return self.ingest(observer, eligible)

    def snapshot(self, observer, window):
        local = self.local.get(observer, {})
        return SimpleNamespace(observer=observer, window=window, records=tuple(local.values()),
                               digest=tuple(sorted(local)))


def test_wp02_runner_with_wp01_and_fixture_evidence(tmp_path, c0, c1, c2, policy):
    data = tmp_path / "data"
    data.mkdir()
    copyfile(Path(sim.__file__).resolve().parents[2] / "data/scenario.json", data / "scenario.json")
    copyfile(DATA / "adversary.json", data / "adversary.json")
    rows = c0 + c1 + c2 + reports(900_000, "C2", USV_6="D")
    (data / "observations.json").write_text(json.dumps(rows), encoding="utf-8")
    (data / "operator_cards.json").write_text("[]", encoding="utf-8")

    def simulate(label):
        (data / "policy.json").write_text(json.dumps(policy), encoding="utf-8")
        inputs = load_inputs(data)
        fixtures = TestInputs()
        modules = Modules(crypto=fixtures, evidence=fixtures, security=security)
        with TemporaryDirectory(dir=tmp_path, prefix=label) as output:
            result = run(inputs, modules, Path(output))
            assert result.status == INCOMPLETE
            return result.replay_path.read_bytes()

    first = simulate("a")
    assert first == simulate("b")
    events = [json.loads(line) for line in first.splitlines()]
    assert sum(e["type"] == "PlatformSample" for e in events) == 19 * 1801
    assert events[-1]["payload"]["windows"] == 361

    def select(kind, subject):
        return [e for e in events if e["type"] == kind and e["subject"] == subject]

    key = "C1-berth3-empty"
    assert any(e["payload"]["llr"] == -8832 and e["payload"]["new"] == "Refuted"
               for e in select("ClaimClass", key))
    assert [e["payload"]["new"] for e in select("ChannelState", "UAV-4")
            if e["observer"] == "UAV-1"] == ["Flagged", "Limited"]
    assert not select("TrustState", "UAV-4")
    recipients = {p.platform_id for p in load_inputs(data).scenario.platforms if p.group in ("A", "B")}
    assert len(recipients) == 13
    assert {e["observer"] for e in select("TrustState", "UAV-11")
            if e["payload"]["new"] == "Quarantined" and e["t"] == 455_000} == recipients
    corrections = select("HistoryCorrection", "C2")
    assert {e["observer"] for e in corrections} == recipients
    assert all(e["t"] == 1_025_000 and e["payload"]["old"]["llr"] == 8832
               and e["payload"]["new"]["llr"] == 11776 for e in corrections)
    assert {e["payload"]["affected_window"] for e in corrections} == set(range(180, 204))
    assert any(e["observer"] == "UAV-9" and e["t"] == 905_000 and e["payload"]["llr"] == 11776
               for e in select("LlrUpdate", "C2"))

    policy["thresholds"]["refuted"] = -9000
    events = [json.loads(line) for line in simulate("variant").splitlines()]
    assert {e["payload"]["new"] for e in select("ClaimClass", key)} == {"Reported"}


def test_wp02_finds_public_functions(tmp_path):
    assert load_modules(tmp_path, allow_missing=True).security is security


def test_late_f3_proof_reaches_only_the_intended_observer(tmp_path, policy):
    """WP02's mini partition holds both source records until the 45 s cut."""
    mini = Path(sim.__file__).resolve().parents[2] / "tests/sim/mini"
    inputs = load_inputs(mini, allow_missing=True)
    slot = {"obsId": "mini-pair", "t": 25_000, "observer": "USV-3", "claim": "demo"}
    records = tuple(Transmission(slot["t"], slot["observer"], ("UAV-1",), dict(slot, value=v))
                    for v in ("D", "N"))
    fixtures = TestInputs()
    modules = Modules(crypto=fixtures, evidence=fixtures, security=security)
    result = run(replace(inputs, records=records, policy=policy), modules, tmp_path / "late")
    assert result.status == INCOMPLETE
    events = [json.loads(line) for line in result.replay_path.read_bytes().splitlines()]
    changes = [e for e in events if e["type"] == "HistoryCorrection"
               and e["payload"]["kind"] == "trust"]
    assert [e["payload"]["affected_window"] for e in changes] == [5, 6, 7]
    for e in changes:
        assert (e["observer"], e["subject"], e["t"]) == ("UAV-1", "USV-3", 45_000)
        assert e["payload"]["new"] == "Quarantined"
        assert dict(e["payload"]["proof"]["records"]) == {"D": "mini-pair/D", "N": "mini-pair/N"}
    assert not any(e["type"] == "TrustState" for e in events)
