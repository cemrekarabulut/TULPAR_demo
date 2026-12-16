from copy import deepcopy
from types import SimpleNamespace

import pytest

from engine.security import assess_observation, assess_security, reassess
from conftest import assess, reports, snapshot


def history_for(rows, end, policy, observer="UAV-3"):
    history = []
    for window in range(end):
        history.append(assess(snapshot(window, rows, observer), policy, history[-1] if history else None))
    return history


def test_t07_k2_old_and_new_cut_and_no_future_leakage(policy, c2):
    fourth = reports(900_000, "C2", USV_6="D")
    history = history_for(c2, 204, policy)
    before = deepcopy(history)
    view = snapshot(204, c2 + fourth + reports(1020000, "next", UAV_1="D"))
    fix = reassess(view, (180, 180), tuple(history), policy)
    assert history == before
    assert history[180].observation.state.claims["C2"].llr == 8832
    assert fix.observation_state.claims["C2"].llr == 11776
    assert fix.observation_state.window == fix.security_state.window == 203
    assert "next" not in fix.observation_state.claims
    assert [e["payload"]["affected_window"] for e in fix.events] == list(range(180, 204))
    for event in fix.events:
        p = event["payload"]
        assert (event["type"], event["observer"], event["subject"]) == (
            "HistoryCorrection", "UAV-3", "C2")
        assert (p["old"]["llr"], p["new"]["llr"]) == (8832, 11776)
        assert p["old"]["class"] == p["new"]["class"] == "Confirmed"
        assert p["window"] == 204
    now = assess_observation(view, fix.observation_state, policy)
    assert "next" in now.state.claims
    assert assess_security(view, now, fix.security_state, policy).state.window == 204
    assert all(e["subject"] != "C2" for e in now.events)


def test_second_pull_uses_previous_correction_no_duplicate_actions(policy):
    a = reports(0, "x", UAV_1="D")
    b = reports(5000, "x", UAV_3="D")
    c = reports(5000, "x", USV_1="D")
    history = history_for(a, 2, policy)
    view = snapshot(2, a + b)
    first = reassess(view, [1], history, policy)
    obs = assess_observation(view, first.observation_state, policy)
    sec = assess_security(view, obs, first.security_state, policy)
    history.extend([SimpleNamespace(window=2, correction=first),
                    SimpleNamespace(window=2, correction=None, observation=obs, security=sec)])
    again = reassess(snapshot(3, a + b), [1], history, policy)
    assert again.events == ()
    second = reassess(snapshot(3, a + b + c), [1], history, policy)
    assert [e["payload"]["old"]["llr"] for e in second.events] == [5888, 5888]
    assert all(e["payload"]["new"]["llr"] == 8832 for e in second.events)
    assert history[1].observation.state.claims["x"].llr == 2944


def test_recomputed_channel_matches_full_restart(policy, c0, c1):
    rows = [dict(r, t=0) for r in c0] + [dict(r, t=5000) for r in c1]
    history = history_for(rows[3:], 3, policy)
    actual = reassess(snapshot(3, rows), [1, 0], history, policy)
    reference = history_for(rows, 3, policy)
    assert actual.security_state == reference[-1].security.state
    assert actual.observation_state.claims == reference[-1].observation.state.claims
    assert any(e["payload"]["kind"] == "channel" and e["payload"]["new"] == "Limited"
               for e in actual.events)
    assert all(e["type"] == "HistoryCorrection" for e in actual.events)


@pytest.mark.parametrize("affected", [[], [-1], [1], [False]])
def test_invalid_affected_windows(policy, affected):
    with pytest.raises(ValueError):
        reassess(snapshot(1, []), affected, [], policy)


def test_missing_checkpoint_and_wrong_observer(policy):
    with pytest.raises(ValueError):
        reassess(snapshot(2, []), [1], [], policy)
    with pytest.raises(ValueError):
        reassess(snapshot(2, []), [0], history_for([], 2, policy, "USV-2"), policy)
