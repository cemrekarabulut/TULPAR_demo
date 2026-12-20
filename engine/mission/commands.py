"""Scripted demo card fields owned by the mission package."""

from collections.abc import Set
from dataclasses import dataclass
from typing import Mapping

GROUPS = {
    "A": ("UAV-1", "UAV-2", "UAV-3", "UAV-4", "USV-1", "USV-2"),
    "B": ("UAV-5", "UAV-6", "UAV-7", "UAV-8", "USV-3", "USV-4", "USV-5"),
    "C": ("UAV-9", "UAV-10", "UAV-11", "UAV-12", "USV-6", "USV-7"),
}
PLATFORMS = frozenset(platform for members in GROUPS.values() for platform in members)
OPERATORS = frozenset({"OP-1", "OP-2"})
DEMO_END_MS = 1_805_000


def text_field(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{name}: expected a nonempty string")
    return value


def logical_time(value: object, name: str) -> int:
    if type(value) is not int or not 0 <= value < DEMO_END_MS:
        raise ValueError(f"{name}: expected logical milliseconds in the demo interval")
    return value


def identifiers(value: object, name: str, allowed: Set[str], *, unique: bool = True) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{name}: expected a nonempty identifier list")
    names = tuple(text_field(item, name) for item in value)
    if not set(names) <= allowed:
        raise ValueError(f"{name}: unknown identifier")
    if unique and len(set(names)) != len(names):
        raise ValueError(f"{name}: repeated identifier")
    return names


@dataclass(frozen=True)
class CommandCard:
    command_id: str
    issued_ms: int
    action: str
    recipients: tuple[str, ...]
    signers: tuple[str, ...]
    duration_ms: int | None
    hold_id: str | None

    @property
    def expires_ms(self) -> int | None:
        if self.duration_ms is None:
            return None
        return self.issued_ms + self.duration_ms

    def includes(self, observer: str) -> bool:
        return any(scope == "ALL" or observer == scope or observer in GROUPS.get(scope, ())
                   for scope in self.recipients)


def parse_card(body: Mapping[str, object]) -> CommandCard:
    base_fields = {"commandId", "t", "action", "recipients", "signers", "source"}
    action = text_field(body.get("action"), "action")
    action_fields = {"HOLD": {"durationMs"}, "RESUME": {"durationMs", "releasesCommandId"},
                     "ABORT": set()}
    if action not in action_fields:
        raise ValueError(f"action: unknown command {action!r}")
    if not base_fields | action_fields[action] <= body.keys():
        raise ValueError(f"{action}: missing card fields")
    if (body.keys() & {"durationMs", "releasesCommandId"}) != action_fields[action]:
        raise ValueError(f"{action}: unexpected action fields")
    if body["source"] != "scripted_demo":
        raise ValueError("source: expected scripted_demo")

    duration = body.get("durationMs")
    if action != "ABORT" and (type(duration) is not int or duration <= 0):
        raise ValueError("durationMs: expected a positive integer")
    hold_id = text_field(body["releasesCommandId"], "releasesCommandId") if action == "RESUME" else None
    # Cardinality and repeated signers are judged by the verification stage.
    return CommandCard(
        text_field(body["commandId"], "commandId"), logical_time(body["t"], "t"), action,
        identifiers(body["recipients"], "recipients", PLATFORMS | GROUPS.keys() | {"ALL"}),
        identifiers(body["signers"], "signers", OPERATORS, unique=False), duration, hold_id,
    )
