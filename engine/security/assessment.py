"""WP02 runner ports for the local Observation and Security stages."""

from dataclasses import asdict, dataclass
from functools import cached_property

from .findings import Proof, conflicts
from .fusion import Claim, Report, fuse, reports_from
from .policy import Policy
from .states import SecurityResult, SecurityState, advance, event


@dataclass(frozen=True)
class ObservationState:
    observer: str
    window: int
    claims: dict[str, Claim]
    prior_security: SecurityState
    current: tuple[Report, ...]
    proofs: dict[str, Proof]
    policy: Policy

    @cached_property
    def security(self) -> SecurityResult:
        # WP02 passes only observation state to the next observation. Keep the
        # result on this local checkpoint, never on the runner or the snapshot.
        return advance(self.prior_security, self.window, self.current, self.proofs, self.policy)


@dataclass(frozen=True)
class ObservationResult:
    state: ObservationState
    events: tuple[dict, ...]
    evidence_digest: object


def evaluate(observer, window, reports, prior, policy):
    if prior is not None and (prior.observer != observer or prior.window >= window):
        raise ValueError("expected an earlier observation of the same observer")
    security = prior.security.state if prior else SecurityState.initial(observer, policy)
    previous = prior.claims if prior else {}
    proofs = conflicts(observer, reports)
    excluded = {s for s, status in security.trust.items() if status == policy.f3_trust}
    excluded.update(proofs)
    # Recovery comparisons can still read new reports from a limited channel.
    current = tuple(r for r in reports if r.window == window and r.source not in excluded)
    eligible = (r for r in reports if r.source not in excluded
                and (r.key not in security.channels or security.channels[r.key].eligible(r.window)))
    return ObservationState(observer, window, fuse(eligible, previous, policy),
                            security, current, proofs, policy)


def describe(claim):
    if claim is None:
        return None
    return {"llr": claim.llr, "class": claim.classification,
            "positive": claim.positive, "negative": claim.negative,
            "n_positive": claim.n_positive, "n_negative": claim.n_negative,
            "m_positive": claim.m_positive, "m_negative": claim.m_negative,
            "contributions": [asdict(c) for c in claim.contributions]}


def assess_observation(snapshot, prior_state, policy) -> ObservationResult:
    parsed = Policy.load(policy)
    state = evaluate(snapshot.observer, snapshot.window, reports_from(snapshot, parsed),
                     prior_state, parsed)
    events = []
    for claim_id, claim in state.claims.items():
        old = prior_state.claims.get(claim_id) if prior_state else None
        if old == claim and prior_state.policy == parsed:
            continue
        thresholds = {"corroborated": parsed.corroborated, "confirmed": parsed.confirmed,
                      "refuted": parsed.refuted}
        events.append(event("LlrUpdate", state.observer, claim_id, state.window,
                            old=old.llr if old else None, new=claim.llr,
                            thresholds=thresholds, **describe(claim)))
        if not old or old.classification != claim.classification:
            events.append(event("ClaimClass", state.observer, claim_id, state.window,
                                old=old.classification if old else None, new=claim.classification,
                                llr=claim.llr, thresholds=thresholds, reason="LLR and root counts"))
    return ObservationResult(state, tuple(events), getattr(snapshot, "digest", None))


def assess_security(snapshot, observation_result, prior_state, policy) -> SecurityResult:
    state = observation_result.state
    if (snapshot.observer, snapshot.window) != (state.observer, state.window):
        raise ValueError("observation and security cut do not match")
    if observation_result.evidence_digest != getattr(snapshot, "digest", None):
        raise ValueError("evidence changed between observation and security")
    if state.policy != Policy.load(policy):
        raise ValueError("policy changed between observation and security")
    if prior_state != (state.prior_security if state.prior_security.window >= 0 else None):
        raise ValueError("security history does not match observation checkpoint")
    return state.security
