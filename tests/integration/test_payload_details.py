"""Check the v0.3 nested data used by the local viewer."""
import json
from pathlib import Path

import pytest

from engine.contracts import ContractError, validate_draft


def test_claim_details_match_the_schema():
    defs = json.loads((Path(__file__).parents[2] / "schemas/replay_event.schema.json").read_text(
        encoding="utf-8"))["$defs"]
    assert set(defs["thresholds"]["required"]) == {"corroborated", "confirmed", "refuted"}
    assert set(defs["contributions"]["items"]["required"]) == {"root", "records", "modality", "llr"}
    assert set(defs["correctedClaim"]["required"]) == {"class", "llr", "contributions"}


def test_validation_of_viewer_fields():
    payload = dict(window=1, old=None, new="Reported", llr=1, reason="test",
                   thresholds=dict(corroborated=1, confirmed=2, refuted=-2))
    validate_draft("security", dict(type="ClaimClass", payload=payload))
    del payload["thresholds"]["refuted"]
    with pytest.raises(ContractError):
        validate_draft("security", dict(type="ClaimClass", payload=payload))

    item = dict(root=("cause", "feed"), records=("abc",), modality="EO", llr=1)
    change = dict(type="HistoryCorrection", payload=dict(kind="claim", window=3, affected_window=1,
                  old=None, new={"llr": 1, "class": "Reported", "contributions": [item]}, reason="test"))
    validate_draft("security", change)
    del item["root"]
    with pytest.raises(ContractError):
        validate_draft("security", change)
