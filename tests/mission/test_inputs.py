"""Reference inputs and deterministic generation for WP03."""

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from engine.mission.inputs import read_rows, validate_cards, validate_observations
from tools.gen_observations import C0, C1, C2, build_observations

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


def test_the_four_scripted_cards_and_the_deliberate_single_signer():
    cards = validate_cards(read_rows(DATA / "operator_cards.json"))
    assert [(card.command_id, card.issued_ms, card.action, card.recipients) for card in cards] == [
        ("DP1", 1_380_000, "HOLD", ("B",)),
        ("DP2", 1_400_000, "HOLD", ("A",)),
        ("DP3", 1_530_000, "RESUME", ("B",)),
        ("DP4", 1_620_000, "ABORT", ("USV-7",)),
    ]
    assert [len(card.signers) for card in cards] == [2, 1, 2, 2]
    assert (cards[0].duration_ms, cards[2].duration_ms, cards[2].hold_id) == (600_000, 120_000, "DP1")


@pytest.mark.parametrize("index, patch", [
    (1, {"commandId": "DP1"}), (0, {"t": -1}), (0, {"t": True}),
    (0, {"t": 1_805_000}), (0, {"recipients": ["UAV-99"]}),
    (0, {"durationMs": 0}), (2, {"recipients": ["A"]}), (2, {"releasesCommandId": "DP4"}),
    (0, {"source": "live"}),
])
def test_invalid_card_input(index, patch):
    rows = read_rows(DATA / "operator_cards.json")
    rows[index].update(patch)
    with pytest.raises(ValueError):
        validate_cards(rows)


def test_signer_count_is_not_used_as_a_cryptographic_verdict():
    rows = read_rows(DATA / "operator_cards.json")
    rows[0]["signers"] = ["OP-1", "OP-1"]
    assert validate_cards(rows)[0].signers == ("OP-1", "OP-1")


@pytest.mark.parametrize("patch", [
    {"obsId": ""}, {"t": 1.5}, {"observer": "USV-8"}, {"value": "BAD"}, {"modality": ""},
    {"profile": None}, {"commonCause": []}, {"class": "Refuted"}, {"recipients": ["D"]},
])
def test_invalid_observation_input(patch):
    rows = build_observations()
    rows[0].update(patch)
    with pytest.raises(ValueError):
        validate_observations(rows)


def test_common_cause_may_be_left_out():
    """Contract v0.3 decision 2: data/policy.json decides the common cause; the field is optional."""
    rows = build_observations()
    for row in rows:
        row.pop("commonCause")
    validate_observations(rows)


def test_sensor_fields_are_left_to_the_policy():
    """profile and modality come from data/policy.json; the generator never writes them."""
    rows = build_observations()
    assert all("profile" not in row and "modality" not in row for row in rows)
    rows[0].update(profile="EO-X", modality="EO")
    validate_observations(rows)


def test_duplicate_observation_id_and_duplicate_json_keys(tmp_path):
    rows = build_observations()
    with pytest.raises(ValueError, match="duplicate obsId"):
        validate_observations(rows + [rows[0]])
    bad = tmp_path / "duplicate.json"
    bad.write_text('[{"t": 1, "t": 2}]', encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate JSON key"):
        read_rows(bad)


def test_observation_actors_times_and_roots_match_the_synthetic_scenes():
    profiles = json.loads((DATA / "policy.json").read_text(encoding="utf-8"))["profiles"]
    root = {source: (profile, build) for source, (profile, build, _) in profiles.items()}
    modality = {source: sensor for source, (_, _, sensor) in profiles.items()}
    rows = read_rows(DATA / "observations.json")
    validate_observations(rows)
    assert rows == build_observations()

    early = [row for row in rows if row["claim"] == C0]
    assert {row["t"] for row in early} == {150_000}
    assert [(row["observer"], row["value"]) for row in early if row["observer"] == "UAV-4"] == [
        ("UAV-4", "D"),
    ]
    k1 = [row for row in rows if row["claim"] == C1]
    assert Counter(row["value"] for row in k1) == {"D": 2, "N": 4}
    assert {(row["observer"], row["commonCause"]) for row in k1 if row["value"] == "D"} == {
        ("UAV-4", "FEED-7"), ("UAV-5", "FEED-7"),
    }
    negative = {row["observer"] for row in k1 if row["value"] == "N"}
    assert negative == {"USV-1", "USV-2", "UAV-1", "UAV-2"}
    assert len({root[observer] for observer in negative}) == 4
    assert {modality[observer] for observer in negative} == {"Radar", "EO"}
    assert all(row["commonCause"] is None for row in k1 if row["value"] == "N")
    c2 = [row for row in rows if row["claim"] == C2]
    first = {row["observer"] for row in c2 if row["t"] == 780_000}
    assert first == {"UAV-1", "UAV-7", "USV-3"} and len({root[observer] for observer in first}) == 3
    assert {modality[observer] for observer in first} == {"EO", "IR", "Radar"}  # plan s. 5
    assert [(row["observer"], row["t"]) for row in c2 if row["t"] > 780_000] == [("USV-6", 900_000)]
    assert all("recipients" not in row for row in c2)
    assert len([row for row in rows if row["claim"].startswith("BG-")]) == 38


def test_x02_generator_matches_reference_across_processes(tmp_path):
    expected = (DATA / "observations.json").read_text(encoding="utf-8").encode("utf-8")
    for name in ("a.json", "b.json"):
        generated = tmp_path / name
        subprocess.run([sys.executable, "-m", "tools.gen_observations", "--out", str(generated)],
                       cwd=ROOT, check=True)
        assert generated.read_bytes() == expected
