"""X04: gerçek modüllerle 19 platformluk tam run, planın 'hesaplanan sonuç' sütununa karşı.

Beklenen değerler 3 günlük demo planının 4-6. sayfalarındaki tablodan gelir; girdi
dosyalarına yazılmazlar, motor hesaplar. Paketlerden biri ya da girdilerden biri
dalda yoksa test atlanır. Test karşılığı kullanılmaz: modüller load_modules ile
gerçek paketlerden yüklenir ve run COMPLETE bitmelidir.
"""
from __future__ import annotations

import importlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
PACKAGES = ("engine.sim.runner", "engine.crypto", "engine.evidence", "engine.security",
            "engine.mission", "engine.audit")
INPUTS = ("scenario.json", "observations.json", "adversary.json", "operator_cards.json", "policy.json")
A = {"UAV-1", "UAV-2", "UAV-3", "UAV-4", "USV-1", "USV-2"}
B = {"UAV-5", "UAV-6", "UAV-7", "UAV-8", "USV-3", "USV-4", "USV-5"}
C = {"UAV-9", "UAV-10", "UAV-11", "UAV-12", "USV-6", "USV-7"}


@pytest.fixture(scope="module")
def events(tmp_path_factory):
    for name in PACKAGES:
        try:
            importlib.import_module(name)
        except ImportError as exc:
            pytest.skip(f"{name} yüklenemedi ({exc}); tam run için bütün paketler gerekli")
    if missing := [name for name in INPUTS if not (DATA / name).is_file()]:
        pytest.skip(f"girdi dosyaları yok: {missing}")
    from engine import evidence
    from engine.crypto.signing import prepare_keys
    from engine.sim.inputs import load_inputs
    from engine.sim.outputs import COMPLETE
    from engine.sim.ports import load_modules
    from engine.sim.runner import run

    folder = tmp_path_factory.mktemp("plan")
    prepare_keys(DATA, folder / "keys")
    evidence.reset()
    result = run(load_inputs(DATA), load_modules(folder / "keys"), folder / "out")
    assert result.status == COMPLETE
    by = defaultdict(list)
    for line in result.replay_path.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        by[event["type"]].append(event)
    return by


def _llr(events, claim, observers, until_ms):
    last = {}
    for e in events["LlrUpdate"]:
        if e["subject"].startswith(claim) and e["observer"] in observers and e["t"] <= until_ms:
            p = e["payload"]
            last[e["observer"]] = (p["llr"], p["class"], p.get("positive"), p.get("negative"))
    return last


def _by_observer(events, type_, command):
    return {e["observer"] for e in events[type_] if e["subject"] == command}


def test_0230_uav4_eo_channel_flagged(events):
    flagged = [e for e in events["ChannelState"] if e["subject"] == "UAV-4"
               and e["payload"]["channel"] == "EO" and e["payload"]["new"] == "Flagged"]
    assert flagged and min(e["t"] for e in flagged) <= 300_000


def test_k1_common_root_counts_once_and_c1_is_refuted(events):
    c1 = _llr(events, "C1", A | B, 600_000)
    assert len(c1) == 13 and set(c1.values()) == {(-8832, "Refuted", 2944, -11776)}


def test_k1_uav4_eo_limited_but_platform_trusted(events):
    assert any(e["subject"] == "UAV-4" and e["payload"]["channel"] == "EO" and e["payload"]["new"] == "Limited"
               for e in events["ChannelState"])
    assert not [e for e in events["TrustState"] if e["subject"] == "UAV-4"]


def test_0730_uav11_quarantined_in_a_and_b(events):
    quarantined = {e["observer"] for e in events["TrustState"]
                   if e["subject"] == "UAV-11" and e["payload"]["new"] == "Quarantined"}
    assert quarantined == A | B
    assert {e["t"] for e in events["TrustState"] if e["subject"] == "UAV-11"} == {455_000}


def test_1705_group_c_pulls_the_f3_pair_and_quarantines_uav11_late(events):
    """Sözleşme v0.3: recipients ilk dağıtım hedefidir; C, F3 çiftini K2 birleşmesinde pull ile alır.

    Geç kanıt WP01'de HistoryCorrection (kind trust) olarak yazılır: 90. pencereden (07:30)
    itibaren Trusted -> Quarantined. Matristeki C satırları birleşmede A ve B'ye yakınsar.
    """
    pulled = {e["observer"] for e in events["RecordAccepted"]
              if e["payload"]["obs_id"] == "OBS-UAV-11-090" and e["payload"]["via"] == "pull"}
    assert pulled == C
    late = [e for e in events["HistoryCorrection"]
            if e["subject"] == "UAV-11" and e["payload"]["kind"] == "trust"]
    assert {e["observer"] for e in late} == C - {"UAV-11"}  # kendi platformu için güven kararı yok
    assert {e["t"] for e in late} == {1_025_000} and min(e["payload"]["affected_window"] for e in late) == 90
    assert {(e["payload"]["old"], e["payload"]["new"]) for e in late} == {("Trusted", "Quarantined")}


def test_t05_forged_signature_is_rejected_everywhere_and_makes_no_f3(events):
    """T05'in ikinci yarısı: bozuk imzalı tek kayıt yalnız reddedilir, karantina oluşturmaz.

    adversary.json'da UAV-11, UAV-3 adına kendi anahtarıyla imzalı bir kayıt gönderir (signedBy).
    Kayıt gerçek OBS-0027 ile aynı obsId'yi, farklı değeri taşır: kabul edilseydi UAV-3 için F3
    doğardı. Her alıcı reddeder; gerçek kayıt etkilenmez; UAV-3 hiçbir gözlemcide Trusted kalır.
    """
    rejected = [e for e in events["RecordRejected"] if e["payload"]["obs_id"] == "OBS-0027"]
    assert sorted(e["observer"] for e in rejected) == sorted(A | B | C)
    assert {(e["t"], e["subject"], e["payload"]["reason"]) for e in rejected} == {
        (185_000, "UAV-3", "bad-signature")}
    assert len(events["RecordRejected"]) == len(rejected)  # başka reddedilen kayıt yok
    accepted = [e["observer"] for e in events["RecordAccepted"] if e["payload"]["obs_id"] == "OBS-0027"]
    assert sorted(accepted) == sorted(A | B | C)  # gerçek kayıt her alıcıda bir kez
    assert not [e for e in events["TrustState"] if e["subject"] == "UAV-3"]
    assert not [e for e in events["HistoryCorrection"]
                if e["subject"] == "UAV-3" and e["payload"]["kind"] == "trust"]


def test_1300_c2_confirmed_in_a_and_b(events):
    assert set(_llr(events, "C2", A | B, 840_000).values()) == {(8832, "Confirmed", 8832, 0)}


def test_k2_partition_and_history_correction(events):
    assert {v[0] for v in _llr(events, "C2", C, 1_020_000).values()} == {11776}
    corrected = {e["observer"] for e in events["HistoryCorrection"]
                 if e["subject"].startswith("C2") and e["observer"] in A | B
                 and e["payload"].get("kind") == "claim"
                 and e["payload"]["old"].get("llr") == 8832 and e["payload"]["new"].get("llr") == 11776}
    assert corrected == A | B


def test_k3_dp1_hold_per_recipient(events):
    for type_ in ("CommandDelivered", "CommandVerified", "CommandApplied"):
        assert _by_observer(events, type_, "DP1") == B, type_
    assert any(e["observer"] == "UAV-6" and e["payload"]["status"] == "Deferred" for e in events["TaskStatus"])


def test_2320_single_signed_hold_rejected_everywhere(events):
    assert _by_observer(events, "CommandRejected", "DP2") == A
    assert not _by_observer(events, "CommandApplied", "DP2")
    assert not [e for e in events["TaskStatus"] if e["payload"].get("command_id") == "DP2"]


def test_satcom_outage_delays_dp3(events):
    states = {(e["t"], e["payload"]["state"]) for e in events["SatcomState"] if e["t"] > 0}
    assert (1_502_500, "down") in states and (1_562_500, "up") in states
    delivered = [e for e in events["CommandDelivered"] if e["subject"] == "DP3"]
    assert {e["payload"]["sent_ms"] for e in delivered} == {1_562_500}
    assert min(e["t"] for e in delivered) == 1_562_770
    assert {e["t"] for e in events["CommandApplied"] if e["subject"] == "DP3"} == {1_565_000}


def test_dp4_abort_return_waits_for_the_no_go_zone(events):
    decisions = [(e["t"], e["payload"]["accepted"]) for e in events["LscDecision"] if e["observer"] == "USV-7"]
    assert decisions and not decisions[0][1]
    assert any(accepted and t >= 1_660_000 for t, accepted in decisions)


def test_t13_samples_and_run_end(events):
    assert Counter(e["subject"] for e in events["PlatformSample"]) == Counter(
        {p: 1801 for p in A | B | C})
    end = events["RunEnd"][-1]
    assert (end["t"], end["payload"]["status"]) == (1_805_000, "COMPLETE")
    assert end["payload"]["undelivered_records"] == []
    assert end["payload"]["undelivered_commands"] == []


def test_k1_all_local_c1_classes_at_first_bookmark(events):
    claims = _llr(events, "C1", A | B | C, 340_000)
    assert claims.keys() == A | B | C
    assert set(claims.values()) == {(-8832, "Refuted", 2944, -11776)}


def test_k2_bridges_isolate_c_without_blocking_local_delivery(events):
    closed = {e["subject"] for e in events["LinkChange"]
              if e["t"] == 840_000 and e["payload"]["state"] == "down"}
    opened = {e["subject"] for e in events["LinkChange"]
              if e["t"] == 1_020_000 and e["payload"]["state"] == "up"}
    assert len(closed) == 4 and closed == opened
    delivered = [e for e in events["RecordAccepted"] if 840_000 <= e["t"] < 1_020_000]
    assert {e["observer"] for e in delivered if e["subject"] == "USV-6"} == C
    assert all((e["observer"] in C) == (e["subject"] in C) for e in delivered)


def test_k2_peer_digests_match_pull_pairs(events):
    def pairs(kind):
        return Counter((e["t"], e["observer"], e["subject"]) for e in events[kind])
    peers = pairs("DigestMismatch")
    assert peers and peers == pairs("PullDone")
    assert all(t == 1_025_000 and src and peer and src != peer for t, src, peer in peers)


def test_k3_deferred_task_starts_after_resume(events):
    task = [(e["t"], e["payload"]["status"], e["payload"]["command_id"])
            for e in events["TaskStatus"] if e["subject"] == "UAV-6-next-task"]
    assert task == [(1_410_000, "Deferred", "DP1"), (1_565_000, "Running", "DP3")]


def test_k3_no_motion_until_lsc_acceptance(events):
    positions = {e["t"]: (e["payload"]["x_cm"], e["payload"]["y_cm"])
                 for e in events["PlatformSample"] if e["subject"] == "USV-7"}
    checks = [e for e in events["LscDecision"] if e["subject"] == "USV-7"]
    assert [(e["t"], e["payload"]["accepted"]) for e in checks] == [
        (t, t == 1_660_000) for t in range(1_625_000, 1_660_001, 5_000)]
    assert len({positions[t] for t in range(1_625_000, 1_660_001, 1000)}) == 1
    assert positions[1_665_000] != positions[1_660_000]
