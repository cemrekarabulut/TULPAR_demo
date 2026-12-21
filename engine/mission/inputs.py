"""Validation for the two source datasets maintained in WP03."""

import json
from pathlib import Path

from .commands import CommandCard, GROUPS, PLATFORMS, identifiers, logical_time, parse_card, text_field

OBSERVATION_FIELDS = {"obsId", "t", "observer", "claim", "value"}
# The sensor fields and commonCause are optional: engine.security reads the observer's profile,
# modality and common cause from data/policy.json and rejects a record whose fields differ from it
# (docs/contract.md, decisions 2 and v0.3). The generator still writes commonCause, null or the
# policy's tag, so the K1 shared feed is visible in the input file.
OPTIONAL_FIELDS = {"recipients", "profile", "modality", "commonCause"}
VALUES = {"D", "N", "U"}


def unique_json_keys(pairs: list[tuple[str, object]]) -> dict:
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"duplicate JSON key: {key}")
        value[key] = item
    return value


def _items(rows: object) -> list[dict]:
    if not isinstance(rows, list) or not all(isinstance(item, dict) for item in rows):
        raise ValueError("expected a list of JSON objects")
    return rows


def validate_cards(rows: object) -> tuple[CommandCard, ...]:
    cards = tuple(parse_card(row) for row in _items(rows))
    by_id = {card.command_id: card for card in cards}
    if len(by_id) != len(cards):
        raise ValueError("duplicate commandId")
    for card in cards:
        if card.hold_id is None:
            continue
        target = by_id.get(card.hold_id)
        if target is None or target.action != "HOLD" or target.issued_ms >= card.issued_ms:
            raise ValueError(f"{card.command_id}: RESUME must reference an earlier HOLD")
        if any(card.includes(pid) and not target.includes(pid) for pid in PLATFORMS):
            raise ValueError(f"{card.command_id}: RESUME scope exceeds the referenced HOLD")
    return cards


def validate_observations(rows: object) -> None:
    seen = set()
    for row in _items(rows):
        if not OBSERVATION_FIELDS <= row.keys() <= OBSERVATION_FIELDS | OPTIONAL_FIELDS:
            raise ValueError("observation: unexpected or missing fields")
        obs_id = text_field(row["obsId"], "obsId")
        if obs_id in seen:
            raise ValueError(f"duplicate obsId: {obs_id}")
        seen.add(obs_id)
        logical_time(row["t"], "t")
        if text_field(row["observer"], "observer") not in PLATFORMS:
            raise ValueError(f"{obs_id}: unknown observer")
        text_field(row["claim"], "claim")
        if text_field(row["value"], "value") not in VALUES:
            raise ValueError(f"{obs_id}: unknown observation value")
        for key in ("profile", "modality"):
            if key in row:
                text_field(row[key], key)
        if row.get("commonCause") is not None:
            text_field(row["commonCause"], "commonCause")
        if "recipients" in row:
            identifiers(row["recipients"], "recipients", PLATFORMS | GROUPS.keys() | {"ALL"})


def read_rows(path: Path) -> list[dict]:
    try:
        return _items(json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_json_keys))
    except ValueError as exc:
        raise ValueError(f"{path.name}: {exc}") from exc
