import json
from copy import deepcopy

import pytest

from engine.security import assess_observation, assess_security
from engine.security.fusion import classify, reduce_root, reports_from
from engine.security.policy import Policy

from conftest import assess, reports, snapshot


def test_t03_shared_feed_counts_once_even_with_two_modalities(policy, c1):
    original = deepcopy(c1)
    pair = c1[:2]
    result = assess(snapshot(61, pair + pair[::-1]), policy)
    claim = result.observation.state.claims["C1-berth3-empty"]
    assert (claim.llr, claim.n_positive, claim.m_positive) == (2944, 1, 1)
    assert claim.contributions[0].root == ("cause", "FEED-7")
    assert c1 == original
    policy["commonCauses"]["C1-berth3-empty"]["USV-1"] = "FEED-7"
    other = dict(c1[2], value="D", commonCause="FEED-7")
    claim = assess(snapshot(61, pair + [other]), policy).observation.state.claims[other["claim"]]
    assert claim.llr == 2944 and claim.contributions[0].modality == "EO"


def test_t04_k1_local_channel_is_independent_of_trust(policy, c0, c1):
    earlier = assess(snapshot(30, c0), policy)
    assert earlier.security.state.channels["UAV-4", "EO"].status == "Flagged"
    result = assess(snapshot(61, c0 + c1), policy, earlier)
    claim = result.observation.state.claims["C1-berth3-empty"]
    assert (claim.positive, claim.negative, claim.llr) == (2944, -11776, -8832)
    assert (claim.m_negative, claim.n_negative, claim.classification) == (2, 4, "Refuted")
    assert result.security.state.channels["UAV-4", "EO"].status == "Limited"
    assert result.security.state.trust["UAV-4"] == "Trusted"
    change = next(e for e in result.security.events if e["subject"] == "UAV-4")
    assert change["payload"]["reason"] == "F1/G2"
    assert {c["claim"] for c in change["payload"]["evidence"]} == {"C0", "C1-berth3-empty"}
    assert all(e["observer"] == "UAV-3" and "seq" not in e and "t" not in e
               for e in result.security.events + result.observation.events)
    json.dumps(result.security.events + result.observation.events, allow_nan=False)
    # The limit starts on the NEXT cut. UAV-5 still supplies FEED-7.
    after = assess(snapshot(62, c0 + c1), policy, result)
    assert result.observation.state.claims["C0"].llr == -2944
    assert after.observation.state.claims["C0"].llr == -5888
    assert after.observation.state.claims["C1-berth3-empty"].llr == -8832


def test_t15_threshold_only_changes_the_decision(policy, c1):
    variant = deepcopy(policy)
    variant["thresholds"]["refuted"] = -9000
    view = snapshot(61, c1)
    baseline = assess(view, policy).observation
    changed = assess(view, variant).observation
    key = "C1-berth3-empty"
    assert baseline.state.claims[key].llr == changed.state.claims[key].llr == -8832
    assert baseline.state.claims[key].classification == "Refuted"
    assert changed.state.claims[key].classification == "Reported"
    assert changed.events[-1]["payload"]["thresholds"]["refuted"] == -9000
    assert policy["thresholds"]["refuted"] == -7000


def test_x03_locality_and_determinism(policy, c1):
    a = assess(snapshot(61, c1, "UAV-3"), policy)
    b = assess(snapshot(61, c1[:1], "UAV-9"), policy)
    assert b.observation.state.claims["C1-berth3-empty"].llr == 2944
    assert b.security.state.trust.get("UAV-9") is None
    assert not b.security.events
    reverse = assess(snapshot(61, c1[::-1], "UAV-3"), policy)
    assert a.observation == reverse.observation and a.security == reverse.security
    with pytest.raises(ValueError):
        assess(snapshot(62, c1, "UAV-9"), policy, a)


@pytest.mark.parametrize("outcome,weight", [("D", 2944), ("N", -2944), ("U", 0),
                                             ("T", 2944), ("O", -2944)])
def test_signed_weights_and_cut(policy, outcome, weight):
    items = reports(4999, "a", UAV_1=outcome) + reports(5000, "b", UAV_3="D")
    result = assess(snapshot(0, items), policy)
    assert list(result.observation.state.claims) == ["a"]
    assert result.observation.state.claims["a"].llr == weight


def test_cancellation_at_equality_and_strongest_root_cap(policy):
    policy["weights"].update(D=1000, N=-1000)
    records = reports(1, "x", UAV_1="D", UAV_10="N")
    p = Policy.load(policy)
    root = reduce_root(list(reports_from(snapshot(0, records), p)), p)
    assert root.llr == 0 and root.modality is None and len(root.records) == 2
    claim = classify([root], None, p)
    assert claim.n_positive == claim.n_negative == claim.m_negative == claim.m_positive == 0
    policy["weights"].update(D=999, N=-3100)
    assert assess(snapshot(0, records), policy).observation.state.claims["x"].llr == -3000


@pytest.mark.parametrize("values,status", [
    (dict(UAV_1="D", UAV_3="D", USV_1="D"), "Confirmed"),
    (dict(UAV_1="D", UAV_2="D", UAV_3="N", USV_1="N"), "Contested"),
    (dict(UAV_1="D", UAV_2="D"), "Corroborated"),
    (dict(UAV_1="N", UAV_2="N", UAV_6="N"), "Reported"),
    (dict(UAV_1="N", USV_1="N", UAV_3="N"), "Refuted"),
])
def test_status_precedence_and_exhaustion(policy, values, status):
    rows = reports(1, "a", **values)
    obs = assess(snapshot(0, rows), policy).observation.state
    c = obs.claims["a"]
    assert c.classification == status
    end = classify(c.contributions, None, obs.policy, exhausted=True)
    assert end.classification == ("Unknown" if status == "Reported" else status)
    if status in ("Confirmed", "Corroborated"):
        assert classify([], c, obs.policy, exhausted=True).classification == "Retracted"


@pytest.mark.parametrize("section,key,bad", [
    ("weights", "N", 0), ("weights", "U", False), ("weights", "D", 2.4),
    ("thresholds", "confirmed", 5000), ("thresholds", "corroborated", 5000),
    ("thresholds", "refuted", 7000), ("channel", "cleanWindows", 0),
    ("platform", "F3", "Watch"), ("profiles", "UAV-1", ["EO-X", "E", "other"]),
    ("thresholds", "typo", 3),
])
def test_policy_rejects_invalid_rules(policy, section, key, bad):
    policy[section][key] = bad
    with pytest.raises(ValueError):
        assess_observation(snapshot(0, []), None, policy)


@pytest.mark.parametrize("key,value", [
    ("value", "X"), ("t", -1), ("claim", None), ("observer", "unlisted"),
    ("profile", "fake"), ("commonCause", "untrusted"), ("modality", "IR"),
])
def test_unknown_inputs_are_not_silent(policy, c1, key, value):
    c1[0][key] = value
    with pytest.raises(ValueError):
        assess(snapshot(61, c1), policy)


def test_security_rejects_inconsistent_checkpoint(policy, c1):
    view = snapshot(61, c1)
    obs = assess_observation(view, None, policy)
    with pytest.raises(ValueError):
        assess_security(snapshot(62, c1), obs, None, policy)
    with pytest.raises(ValueError):
        assess_security(view, obs, object(), policy)
    policy["thresholds"]["refuted"] = -9000
    with pytest.raises(ValueError):
        assess_security(view, obs, None, policy)


def test_digest_and_policy_are_bound_to_the_frozen_view(policy, c1):
    view = snapshot(61, c1)
    view.digest = "cut-a"
    obs = assess_observation(view, None, policy)
    view.digest = "cut-b"
    with pytest.raises(ValueError, match="evidence changed"):
        assess_security(view, obs, None, policy)
    view.digest = "cut-a"
    policy["commonCauses"]["C1-berth3-empty"]["UAV-4"] = "changed"
    with pytest.raises(ValueError, match="policy changed"):
        assess_security(view, obs, None, policy)
