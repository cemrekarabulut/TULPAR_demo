"""Synthetic WP01 inputs. No signing, delivery or evidence-store code in the engine."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from engine.security import assess_observation, assess_security

DATA = Path(__file__).resolve().parents[2] / "data"


@pytest.fixture
def policy():
    return json.loads((DATA / "policy.json").read_text(encoding="utf-8"))


@pytest.fixture
def contradictory():
    """F3 çifti. adversary.json'daki sahte imzalı kayıt (signedBy) WP04'te reddedilir, WP01'e ulaşmaz."""
    rows = json.loads((DATA / "adversary.json").read_text(encoding="utf-8"))
    return [row for row in rows if "signedBy" not in row]


def reports(t, claim, **outcomes):
    return [{"obsId": f"{claim}-{t}-{source}", "observer": source.replace("_", "-"),
             "t": t, "claim": claim, "value": value} for source, value in outcomes.items()]


@pytest.fixture
def c0():
    return reports(150_000, "C0", UAV_4="D", USV_1="N", USV_2="N")


@pytest.fixture
def c1():
    items = reports(305_000, "C1-berth3-empty", UAV_4="D", UAV_5="D",
                    USV_1="N", USV_2="N", UAV_1="N", UAV_2="N")
    for record in items[:2]:
        record["commonCause"] = "FEED-7"
    items[0].update(obsId="OBS-0107", profile="EO-A", modality="EO")
    return items


@pytest.fixture
def c2():
    return reports(780_000, "C2", UAV_1="D", UAV_7="D", USV_1="D")


def snapshot(window, records, observer="UAV-3", invalid=()):
    pairs = tuple((r, SimpleNamespace(valid=i not in invalid, record_id=r["obsId"] + r["value"]))
                  for i, r in enumerate(records))
    return SimpleNamespace(observer=observer, window=window, records=pairs)


def assess(view, policy, prior=None):
    obs = assess_observation(view, prior.observation.state if prior else None, policy)
    sec = assess_security(view, obs, prior.security.state if prior else None, policy)
    return SimpleNamespace(window=view.window, observation=obs, security=sec, correction=None)
