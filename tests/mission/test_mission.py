"""WP03 behavior with test-only verification and safety responses."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from engine.mission import Task, TaskState, apply_lsc_result, evaluate_mission
from engine.mission.commands import GROUPS
from engine.mission.inputs import read_rows
from engine.types import VerificationResult

DATA = Path(__file__).resolve().parents[2] / "data"
CARDS = {card["commandId"]: card for card in read_rows(DATA / "operator_cards.json")}


def delivery(card_id, arrived=None, valid=True):
    card = CARDS[card_id]
    delivered = SimpleNamespace(card=card, delivered_ms=card["t"] + 270 if arrived is None else arrived,
                                gateway="test-gateway")
    return delivered, VerificationResult(valid, command_id=card_id,
                                         reason=None if valid else "test rejection")


def step(observer, now, prior=None, *commands, tasks=None):
    context = SimpleNamespace(observer=observer, window=now // 5000 - 1, now_ms=now,
                              home_cm=(100, 200, 0))
    if prior is None and tasks is not None:
        prior = TaskState(observer, tasks)
    return evaluate_mission(context, commands, prior)


def status(result):
    return {task.task_id: task.status for task in result.state.tasks}


def applied(result):
    return [event for event in result.events if event["type"] == "CommandApplied"]


def safety(request, window, accepted, reasons=()):
    return SimpleNamespace(request_id=request["request_id"], platform_id=request["platform_id"],
                           window=window, accepted=accepted, reasons=reasons)


def test_t09_seven_b_recipients_evaluated_independently():
    results = {}
    for observer in GROUPS["B"]:
        before = step(observer, 5000)
        assert status(before)[f"{observer}-patrol"] == "Running"
        hold = step(observer, 1_385_000, before.state, delivery("DP1"))
        assert [event["observer"] for event in applied(hold)] == [observer]
        assert applied(hold)[0]["payload"]["stage"] == "applied"
        results[observer] = step(observer, 1_410_000, hold.state)

    assert len({id(result.state) for result in results.values()}) == 7
    for observer, result in results.items():
        assert status(result)[f"{observer}-patrol"] == "Running"
    assert status(results["UAV-6"])["UAV-6-next-task"] == "Deferred"
    assert results["UAV-6"].events[0]["payload"]["command_id"] == "DP1"
    assert all(not result.events for observer, result in results.items() if observer != "UAV-6")


def test_t09_hold_at_exact_start_and_expiry_releases_deferred_task():
    tasks = (Task("next", 1_385_000),)
    hold = step("UAV-6", 1_385_000, None, delivery("DP1"), tasks=tasks)
    assert status(hold) == {"next": "Deferred"}
    just_before = step("UAV-6", 1_979_999, hold.state)
    assert status(just_before) == {"next": "Deferred"}
    expired = step("UAV-6", 1_980_000, just_before.state)
    assert status(expired) == {"next": "Running"}
    assert expired.events[0]["payload"]["reason"] == "hold_expired"


def test_t08_invalid_result_and_out_of_scope_delivery_do_not_change_tasks():
    for observer in GROUPS["A"]:
        before = step(observer, 5000)
        attempted = step(observer, 1_405_000, before.state, delivery("DP2", valid=False), delivery("DP1"))
        assert attempted.state == before.state
        assert attempted.events == ()


def test_t08_two_declared_signers_do_not_override_a_rejection():
    before = step("UAV-6", 5000)
    rejected = step("UAV-6", 1_385_000, before.state, delivery("DP1", valid=False))
    assert rejected.state == before.state and not rejected.events


def test_verification_result_must_match_the_delivered_card():
    command, _ = delivery("DP1")
    with pytest.raises(ValueError, match="verified command ID"):
        step("UAV-6", 1_385_000, None, (command, VerificationResult(True, command_id="DP3")))


@pytest.mark.parametrize("same_batch", [True, False])
def test_t10_same_command_has_one_effect_per_recipient(same_batch):
    copies = (delivery("DP1"), delivery("DP1")) if same_batch else (delivery("DP1"),)
    first = step("UAV-6", 1_385_000, None, *copies)
    assert len(applied(first)) == 1
    again = step("UAV-6", 1_390_000, first.state, delivery("DP1", arrived=1_385_270))
    assert again.state == first.state
    assert again.events == ()
    elsewhere = step("UAV-7", 1_390_000, None, delivery("DP1"))
    assert len(applied(elsewhere)) == 1


def test_dp3_resumes_at_first_eligible_freeze_after_delivery():
    before = step("UAV-6", 5000)
    hold = step("UAV-6", 1_385_000, before.state, delivery("DP1"))
    due = step("UAV-6", 1_410_000, hold.state)
    during_outage = step("UAV-6", 1_535_000, due.state)
    assert status(during_outage)["UAV-6-next-task"] == "Deferred"
    resume = step("UAV-6", 1_565_000, during_outage.state, delivery("DP3", arrived=1_562_770))
    assert status(resume)["UAV-6-next-task"] == "Running"
    assert [event["subject"] for event in applied(resume)] == ["DP3"]
    assert resume.events[-1]["payload"]["reason"] == "resume"
    assert status(step("UAV-6", 1_650_000, resume.state))["UAV-6-next-task"] == "Running"


def test_resume_does_not_release_a_different_hold():
    command, _ = delivery("DP1")
    command.card = {**command.card, "commandId": "other"}
    second = command, VerificationResult(True, command_id="other")
    holds = step("UAV-6", 1_385_000, None, delivery("DP1"), second)
    resumed = step("UAV-6", 1_565_000, holds.state, delivery("DP3", arrived=1_562_770))
    assert status(resumed)["UAV-6-next-task"] == "Deferred"
    assert [event["subject"] for event in applied(resumed)] == ["DP3"]


def test_resume_can_cancel_a_hold_that_has_not_yet_arrived():
    resumed = step("UAV-6", 1_565_000, None, delivery("DP3", arrived=1_562_770))
    late_hold = step("UAV-6", 1_570_000, resumed.state, delivery("DP1", arrived=1_567_000))
    assert status(late_hold)["UAV-6-next-task"] == "Running"
    assert late_hold.events == ()


def test_late_resume_is_ignored_at_expiry_boundary():
    hold = step("UAV-6", 1_385_000, None, delivery("DP1"))
    late = step("UAV-6", 1_650_000, hold.state, delivery("DP3", arrived=1_649_999))
    assert not applied(late)
    assert status(late)["UAV-6-next-task"] == "Deferred"


def test_exact_freeze_delivery_belongs_to_next_window():
    with pytest.raises(ValueError, match="Freeze"):
        step("UAV-6", 1_385_000, None, delivery("DP1", arrived=1_385_000))
    result = step("UAV-6", 1_390_000, None, delivery("DP1", arrived=1_385_000))
    assert len(applied(result)) == 1


def test_t12_abort_updates_task_before_safety_and_retries_only_at_next_freeze():
    before = step("USV-7", 5000)
    aborted = step("USV-7", 1_625_000, before.state, delivery("DP4"))
    assert status(aborted) == {"USV-7-patrol": "Aborted"}
    assert [event["subject"] for event in applied(aborted)] == ["DP4"]
    request, = aborted.lsc_requests
    assert request == {"request_id": "USV-7-return", "platform_id": "USV-7",
                       "waypoint": {"x_cm": 100, "y_cm": 200, "z_cm": 0}, "speed_cmps": 400}

    denied = apply_lsc_result(aborted.state, safety(request, 324, False, ("NO_GO_ZONE",)))
    assert denied.events[0]["payload"]["status"] == "WaitingForClearance"
    assert status(denied) == status(aborted) and not denied.lsc_requests
    assert not step("USV-7", 1_625_000, denied.state).lsc_requests

    for now in range(1_630_000, 1_660_000, 5000):
        retry = step("USV-7", now, denied.state)
        new_request, = retry.lsc_requests
        assert new_request == request
        denied = apply_lsc_result(retry.state, safety(new_request, now // 5000 - 1, False, ("NO_GO_ZONE",)))
        assert not denied.events

    retry = step("USV-7", 1_660_000, denied.state)
    assert apply_lsc_result(retry.state, safety(request, 324, True)).state == retry.state
    accepted_reply = safety(retry.lsc_requests[0], 331, True)
    accepted = apply_lsc_result(retry.state, accepted_reply)
    assert accepted.events[0]["payload"]["status"] == "Returning"
    assert status(accepted) == {"USV-7-patrol": "Aborted"}
    assert not apply_lsc_result(accepted.state, accepted_reply).events
    assert not step("USV-7", 1_665_000, accepted.state).lsc_requests


def test_state_cannot_be_shared_between_recipients():
    original = step("UAV-6", 5000)
    with pytest.raises(ValueError, match="recipient"):
        step("UAV-7", 10_000, original.state)
