"""Recipient-local task logic for the offline demo, WP03 contract v0.1."""

from dataclasses import dataclass, replace
from typing import Mapping, Sequence

from engine.contracts import DeliveredCommandLike, LscRequest, LscResultLike, MissionContextLike
from engine.types import VerificationResult

from .commands import CommandCard, parse_card

DEMO_RETURN_SPEED_CMPS = 400


@dataclass(frozen=True)
class Task:
    task_id: str
    starts_ms: int
    status: str = "Scheduled"


@dataclass(frozen=True)
class _Hold:
    command_id: str
    expires_ms: int


@dataclass(frozen=True)
class _Return:
    command_id: str
    status: str = "PendingClearance"
    requested_window: int | None = None
    waiting_for_response: bool = False


@dataclass(frozen=True)
class TaskState:
    observer: str
    tasks: tuple[Task, ...]
    holds: tuple[_Hold, ...] = ()
    seen_commands: frozenset[str] = frozenset()
    released_holds: frozenset[str] = frozenset()
    return_state: _Return | None = None


@dataclass(frozen=True)
class MissionResult:
    state: TaskState
    lsc_requests: tuple[LscRequest, ...] = ()
    events: tuple[Mapping[str, object], ...] = ()


def reference_tasks(observer: str) -> tuple[Task, ...]:
    """Initial patrol and the additional UAV-6 start in the K3 reference demo."""
    patrol = Task(f"{observer}-patrol", 0)
    if observer == "UAV-6":
        return patrol, Task("UAV-6-next-task", 1_410_000)
    return (patrol,)


def _task_event(observer: str, task_id: str, window: int, previous: str | None,
                status: str, reason: str, command_id: str | None = None) -> dict:
    return {
        "type": "TaskStatus", "observer": observer, "subject": task_id,
        "payload": {
            "task_id": task_id, "recipient": observer, "window": window, "previous": previous,
            "status": status, "reason": reason, "command_id": command_id,
        },
    }


def _apply_card(state: TaskState, card: CommandCard) -> tuple[TaskState, bool]:
    command_id = card.command_id
    state = replace(state, seen_commands=state.seen_commands | {command_id})
    if state.return_state is not None:
        return state, False
    if card.action == "ABORT":
        return replace(state, return_state=_Return(command_id), holds=()), True
    if card.action == "HOLD":
        if command_id in state.released_holds:
            return state, False
        expires_ms = card.expires_ms
        if expires_ms is None:
            raise ValueError("HOLD requires an expiry")
        return replace(state, holds=(*state.holds, _Hold(command_id, expires_ms))), True

    target = card.hold_id
    if target is None:
        raise ValueError("RESUME requires a referenced HOLD")
    remaining = tuple(hold for hold in state.holds if hold.command_id != target)
    applied = len(remaining) != len(state.holds) or (
        target not in state.seen_commands and target not in state.released_holds
    )
    return replace(state, holds=remaining, released_holds=state.released_holds | {target}), applied


def _advance_tasks(state: TaskState, context: MissionContextLike, release: str,
                   release_id: str | None) -> tuple[TaskState, tuple[Mapping[str, object], ...]]:
    tasks, events = [], []
    for task in state.tasks:
        status, reason, command_id = task.status, "scheduled_start", None
        if state.return_state is not None and status in {"Scheduled", "Deferred", "Running"}:
            status, reason, command_id = "Aborted", "abort", state.return_state.command_id
        elif status in {"Scheduled", "Deferred"} and task.starts_ms <= context.now_ms:
            if state.holds:
                status, reason, command_id = "Deferred", "hold_active", state.holds[0].command_id
            else:
                status = "Running"
                if task.status == "Deferred":
                    reason, command_id = release, release_id
        if status != task.status:
            events.append(_task_event(context.observer, task.task_id, context.window, task.status,
                                      status, reason, command_id))
        tasks.append(replace(task, status=status) if status != task.status else task)
    return replace(state, tasks=tuple(tasks)), tuple(events)


def evaluate_mission(context: MissionContextLike,
                     verified_commands: Sequence[tuple[DeliveredCommandLike, VerificationResult]],
                     prior_task_state: TaskState | None) -> MissionResult:
    """Apply previously verified deliveries and advance one recipient's tasks."""
    state = prior_task_state
    if state is None:
        state = TaskState(context.observer, reference_tasks(context.observer))
    if state.observer != context.observer:
        raise ValueError("task state belongs to a different recipient")

    alive = tuple(hold for hold in state.holds if context.now_ms < hold.expires_ms)
    state = replace(state, holds=alive)
    release, release_id = "hold_expired", None
    events = []
    deliveries = [(delivery.delivered_ms, parse_card(delivery.card), verification.command_id)
                  for delivery, verification in verified_commands if verification.valid]
    for delivered_ms, card, verified_id in sorted(deliveries, key=lambda value: (
        value[0], value[1].issued_ms, value[1].command_id
    )):
        if card.command_id != verified_id:
            raise ValueError("verified command ID does not match its delivery")
        if not card.includes(context.observer) or card.command_id in state.seen_commands:
            continue
        if not card.issued_ms <= delivered_ms < context.now_ms:
            raise ValueError("command is outside the current Freeze")
        if card.expires_ms is not None and context.now_ms >= card.expires_ms:
            continue
        state, applied = _apply_card(state, card)
        if not applied:
            continue
        events.append({
            "type": "CommandApplied", "observer": context.observer, "subject": card.command_id,
            "payload": {
                "command_id": card.command_id, "recipient": context.observer, "window": context.window,
                "stage": "applied", "action": card.action, "delivered_ms": delivered_ms,
            },
        })
        if card.action == "RESUME":
            release, release_id = "resume", card.command_id
        if card.action == "ABORT":
            events.append(_task_event(context.observer, _return_id(context.observer),
                                      context.window, None, "PendingClearance", "abort", card.command_id))

    state, transitions = _advance_tasks(state, context, release, release_id)
    pending = state.return_state
    if pending is None or pending.status == "Returning" or pending.requested_window == context.window:
        return MissionResult(state, events=tuple(events) + transitions)
    request: LscRequest = {
        "request_id": _return_id(context.observer), "platform_id": context.observer,
        "waypoint": dict(zip(("x_cm", "y_cm", "z_cm"), context.home_cm, strict=True)),
        "speed_cmps": DEMO_RETURN_SPEED_CMPS,
    }
    state = replace(state, return_state=replace(pending, requested_window=context.window,
                                                waiting_for_response=True))
    return MissionResult(state, (request,), tuple(events) + transitions)


def _return_id(observer: str) -> str:
    return f"{observer}-return"


def apply_lsc_result(task_state: TaskState, lsc_result: LscResultLike) -> MissionResult:
    """Consume the outstanding safety result. A refusal is retried at a later Freeze."""
    pending = task_state.return_state
    observer = task_state.observer
    if (pending is None or not pending.waiting_for_response
            or lsc_result.platform_id != observer or lsc_result.request_id != _return_id(observer)
            or lsc_result.window != pending.requested_window):
        return MissionResult(task_state)

    status = "Returning" if lsc_result.accepted else "WaitingForClearance"
    state = replace(task_state, return_state=replace(pending, status=status, waiting_for_response=False))
    if status == pending.status:
        return MissionResult(state)
    event = _task_event(observer, _return_id(observer), lsc_result.window, pending.status,
                        status, "lsc_accepted" if lsc_result.accepted else "lsc_denied", pending.command_id)
    event["payload"]["lsc_reasons"] = list(lsc_result.reasons)
    return MissionResult(state, events=(event,))
