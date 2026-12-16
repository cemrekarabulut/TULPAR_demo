from copy import deepcopy

import pytest

from conftest import assess, reports, snapshot


def test_initial_state_has_other_peers_and_no_self_entry(policy):
    result = assess(snapshot(0, [], "UAV-1"), policy).security
    assert len(result.state.channels) == len(result.state.trust) == 18
    assert set(result.state.trust.values()) == {"Trusted"}
    assert all(s != "UAV-1" and c.status == "Normal"
               for (s, _), c in result.state.channels.items())
    assert not result.events


def test_silence_between_nonconsecutive_calls_breaks_recovery(policy, c0):
    result = assess(snapshot(30, c0), policy)
    rows = list(c0)
    for w in (31, 32, 34):
        rows += reports(w * 5000, "clean", UAV_4="D", USV_1="D", USV_2="D")
        result = assess(snapshot(w, rows), policy, result)
    channel = result.security.state.channels["UAV-4", "EO"]
    assert channel.status == "Flagged" and channel.clean == 1


def test_t05_valid_conflict_is_local_sticky_and_excludes_origin(policy, contradictory):
    original = deepcopy(contradictory)
    first, second = contradictory
    assert first["obsId"] == second["obsId"] and first["value"] != second["value"]
    assert all(r["t"] == 450_000 and r["recipients"] == ["A", "B"] for r in contradictory)
    assert all(set(r) == {"obsId", "observer", "t", "recipients", "claim", "value",
                          "modality", "profile", "commonCause"} for r in contradictory)
    rows = reports(1, "past", UAV_11="D", USV_1="D")
    earlier = assess(snapshot(0, rows), policy)
    assert earlier.observation.state.claims["past"].classification == "Corroborated"
    seen = assess(snapshot(90, rows + contradictory), policy, earlier)
    assert seen.observation.state.claims["past"].llr == 2944
    assert first["claim"] not in seen.observation.state.claims
    assert seen.security.state.trust["UAV-11"] == "Quarantined"
    finding, = seen.security.findings
    assert finding["type"] == "F3" and finding["grade"] == "G3"
    assert len(finding["proof"]["records"]) == 2
    event, = seen.security.events
    assert event["type"] == "TrustState" and event["payload"]["old"] == "Trusted"
    assert event["subject"] == "UAV-11" and event["observer"] == "UAV-3"
    same = assess(snapshot(91, rows + contradictory), policy, seen)
    assert not same.security.events and same.security.state.trust["UAV-11"] == "Quarantined"
    other = assess(snapshot(90, [second], "USV-1"), policy)
    assert other.security.state.trust["UAV-11"] == "Trusted"
    assert "UAV-11" not in assess(snapshot(90, contradictory, "UAV-11"), policy).security.state.trust
    assert contradictory == original


@pytest.mark.parametrize("invalid", [(0,), (1,), (0, 1)])
def test_t05_invalid_signature_does_not_make_a_proof(policy, contradictory, invalid):
    result = assess(snapshot(90, contradictory, invalid=invalid), policy)
    assert not result.security.findings and not result.security.events
    assert result.security.state.trust["UAV-11"] == "Trusted"
    if len(invalid) == 2:
        assert result.observation.state.claims == {}


@pytest.mark.parametrize("change", [
    {"value": "D"}, {"t": 455_000}, {"obsId": "other"}, {"claim": "C4"},
    {"observer": "UAV-3"}, {"value": "D", "recipients": ["B"], "signature": "different"},
])
def test_retransmission_or_distinct_slot_is_not_a_proof(policy, contradictory, change):
    contradictory[1].update(change)
    result = assess(snapshot(91, contradictory, "USV-1"), policy)
    assert not result.security.events


def test_subject_root_and_ties_do_not_count_as_independent_opposition(policy):
    rows = reports(0, "C1", UAV_4="D", UAV_5="N", USV_1="N")
    result = assess(snapshot(0, rows), policy)
    assert not result.security.findings
    tied = reports(0, "x", UAV_4="D", USV_1="N", USV_2="N", UAV_1="D", UAV_2="D")
    result = assess(snapshot(0, tied), policy)
    assert all(f["subject"] != "UAV-4" for f in result.security.findings)


def test_f1_escalation_needs_distinct_claims_and_a_fresh_cut(policy, c0, c1):
    first = assess(snapshot(30, c0), policy)
    replay = assess(snapshot(31, c0), policy, first)
    assert not replay.security.findings and not replay.security.events
    repeated = c0 + reports(160_000, "C0", UAV_4="D", USV_1="N", USV_2="N")
    result = assess(snapshot(32, repeated), policy, replay)
    assert result.security.state.channels["UAV-4", "EO"].status == "Flagged"
    simultaneous = assess(snapshot(61, [dict(r, t=305_000) for r in c0] + c1), policy)
    assert simultaneous.security.state.channels["UAV-4", "EO"].status == "Flagged"


def test_limited_recovery_is_separate_and_silence_resets_clean_count(policy, c0, c1):
    result = assess(snapshot(30, c0), policy)
    rows = c0 + c1
    result = assess(snapshot(61, rows), policy, result)
    key = ("UAV-4", "EO")
    for w in range(62, 70):
        if w != 63:
            rows += reports(w * 5000, "clean", UAV_4="D", USV_1="D", USV_2="D")
        result = assess(snapshot(w, rows), policy, result)
        channel = result.security.state.channels[key]
        if w == 63:
            assert channel.clean == 0
        if w <= 66:
            assert result.observation.state.claims["clean"].llr == 5888
        assert channel.status == ("Limited" if w < 66 else "Flagged" if w < 69 else "Normal")
        assert result.security.state.trust["UAV-4"] == "Trusted"


def test_recovery_reports_never_reenter_fusion_after_limit_ends(policy, c0, c1):
    entry = assess(snapshot(30, c0), policy)
    rows = c0 + c1
    entry = assess(snapshot(61, rows), policy, entry)
    for window in range(62, 68):
        claim = "recovery" if window < 65 else "followup"
        rows += reports(window * 5000, claim, UAV_4="D", USV_1="D", USV_2="D")
        entry = assess(snapshot(window, rows), policy, entry)
        assert entry.observation.state.claims["recovery"].llr == 5888
    assert entry.security.state.channels["UAV-4", "EO"].status == "Normal"
    assert entry.observation.state.claims["followup"].llr == 8832
    quiet = assess(snapshot(68, rows), policy, entry)
    assert quiet.observation.state.claims["recovery"].llr == 5888
    fresh = rows + reports(345_000, "recovery", UAV_4="D")
    claim = assess(snapshot(69, fresh), policy, quiet).observation.state.claims["recovery"]
    assert claim.llr == 8832
    assert any(c.records == ("recovery-345000-UAV_4D",) for c in claim.contributions)
