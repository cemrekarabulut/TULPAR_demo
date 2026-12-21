"""Deterministic cumulative observation fusion, B-45 and B-50 through B-54."""

from collections import defaultdict
from dataclasses import dataclass

from .policy import MODALITIES, Policy, integer, name


@dataclass(frozen=True)
class Report:
    record_id: str
    obs_id: str
    window: int
    source: str
    channel: str
    claim: str
    value: str
    modality: str
    root: tuple[str, ...]
    weight: int

    @property
    def key(self):
        return self.source, self.channel


def reports_from(snapshot, policy: Policy) -> tuple[Report, ...]:
    """Read only authenticated evidence. The store owns verification and admission."""
    name(snapshot.observer, "observer")
    integer(snapshot.window, "window")
    reports = []
    for body, verification in snapshot.records:
        if type(verification.valid) is not bool:
            raise ValueError("verification.valid must be boolean")
        if not verification.valid:
            continue
        window = integer(body.get("t"), "t") // policy.window_ms
        if window > snapshot.window:
            continue
        source = name(body.get("observer"), "observer")
        if source not in policy.profiles:
            raise ValueError(f"unconfigured source {source}")
        profile, _, modality = policy.profiles[source]
        claim = name(body.get("claim"), "claim")
        obs_id = name(body.get("obsId"), "obsId")
        value = name(body.get("value"), "value")
        if value not in policy.weights:
            raise ValueError(f"invalid outcome {value}")
        if body.get("profile", profile) != profile or body.get("modality", modality) != modality:
            raise ValueError(f"{obs_id}: profile does not match policy")
        cause = policy.causes.get(claim, {}).get(source)
        if body.get("commonCause") not in (None, cause):
            raise ValueError(f"{obs_id}: common cause does not match policy")
        reports.append(Report(
            name(getattr(verification, "record_id", obs_id), "record_id"), obs_id, window,
            source, name(body.get("channelId", modality), "channelId"), claim, value,
            modality, policy.root(claim, source), policy.weights[value],
        ))
    return tuple(sorted(reports, key=lambda r: (r.record_id, r.source, r.obs_id, r.value)))


@dataclass(frozen=True)
class Contribution:
    root: tuple[str, ...]
    llr: int
    modality: str | None
    records: tuple[str, ...]


def reduce_root(members: list[Report], policy: Policy) -> Contribution:
    """Keep the strongest representative or both references for a cancellation."""
    ordered = sorted(members, key=lambda r: (-abs(r.weight), MODALITIES.index(r.modality),
                                             r.record_id))
    best = ordered[0]
    positive = next((r for r in ordered if r.weight >= policy.cancel), None)
    negative = next((r for r in ordered if r.weight <= -policy.cancel), None)
    if positive and negative:
        return Contribution(best.root, 0, None, (positive.record_id, negative.record_id))
    value = max(-policy.cap, min(best.weight, policy.cap))
    return Contribution(best.root, value, best.modality if value else None, (best.record_id,))


@dataclass(frozen=True)
class Claim:
    llr: int
    classification: str
    positive: int
    negative: int
    n_positive: int
    n_negative: int
    m_positive: int
    m_negative: int
    contributions: tuple[Contribution, ...]
    ever_supported: bool


def classify(roots, prior: Claim | None, policy: Policy, *, exhausted=False) -> Claim:
    """First matching rule wins. Only the mission owner can signal exhaustion."""
    plus = [r for r in roots if r.llr > 0]
    minus = [r for r in roots if r.llr < 0]
    pos, neg = sum(r.llr for r in plus), sum(r.llr for r in minus)
    mp, mn = len({r.modality for r in plus}), len({r.modality for r in minus})
    total = pos + neg
    supported = prior is not None and prior.ever_supported
    a = policy.corroborated
    if supported and not plus:
        status = "Retracted"
    elif total >= policy.confirmed and mp >= 2 and neg > -a:
        status = "Confirmed"
    elif total <= policy.refuted and len(minus) >= 2 and mn >= 2 and mp <= 1:
        status = "Refuted"
    elif pos >= a and neg <= -a:
        status = "Contested"
    elif total >= a and len(plus) >= 2 and neg > -a:
        status = "Corroborated"
    elif exhausted:
        status = "Unknown"
    else:
        status = "Reported"
    return Claim(total, status, pos, neg, len(plus), len(minus), mp, mn, tuple(roots),
                 supported or status in ("Corroborated", "Confirmed"))


def fuse(eligible, previous, policy):
    grouped = defaultdict(lambda: defaultdict(list))
    for r in eligible:
        grouped[r.claim][r.root].append(r)
    claims = {}
    for claim in sorted(grouped.keys() | previous.keys()):
        groups = grouped[claim]
        roots = [reduce_root(groups[k], policy) for k in sorted(groups)]
        claims[claim] = classify(roots, previous.get(claim), policy)
    return claims
