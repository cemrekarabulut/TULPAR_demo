"""Replay only local decisions from the first affected window, preserving execution."""

from dataclasses import asdict, dataclass

from .assessment import ObservationState, describe, evaluate
from .fusion import reports_from
from .policy import Policy, integer
from .states import Channel, SecurityState, event


@dataclass(frozen=True)
class CorrectionResult:
    observation_state: ObservationState
    security_state: SecurityState
    events: tuple[dict, ...]
    corrected: tuple[ObservationState, ...]


def _changes(old, new, now):
    def change(subject, kind, before, after, **details):
        return event("HistoryCorrection", new.observer, subject, now,
                     affected_window=new.window, kind=kind, old=before, new=after,
                     reason="late evidence", **details)

    for key in sorted(old.claims.keys() | new.claims.keys()):
        before, after = old.claims.get(key), new.claims.get(key)
        if before != after:
            yield change(key, "claim", describe(before), describe(after))
    left, right = old.security.state, new.security.state
    for key in sorted(left.channels.keys() | right.channels.keys()):
        before = left.channels.get(key, Channel())
        after = right.channels.get(key, Channel())
        if before.status != after.status:
            yield change(key[0], "channel", before.status, after.status, channel=key[1],
                         previous_evidence=[asdict(c) for c in before.basis],
                         evidence=[asdict(c) for c in after.basis])
    for source in sorted(left.trust.keys() | right.trust.keys()):
        if left.trust.get(source) != right.trust.get(source):
            proof = new.proofs.get(source)
            yield change(source, "trust", left.trust.get(source), right.trust.get(source),
                         proof=asdict(proof) if proof else None)


def reassess(snapshot, affected_windows, prior_history, policy) -> CorrectionResult:
    parsed = Policy.load(policy)
    reports = reports_from(snapshot, parsed)
    windows = [integer(w, "affected window") for w in affected_windows]
    if not windows or max(windows) >= snapshot.window:
        raise ValueError("reassessment requires past windows")
    # An earlier correction is the baseline for a second pull. HistoryEntry
    # objects and their original decision results always remain untouched.
    history = {}
    for entry in prior_history:
        if entry.correction is not None:
            states = entry.correction.corrected
        else:
            states = (entry.observation.state,)
        for state in states:
            if state.observer != snapshot.observer or state.window >= snapshot.window:
                raise ValueError("history does not belong to this observer and cut")
            history[state.window] = state

    start = min(windows)
    prior = history.get(start - 1)
    if start and prior is None:
        raise ValueError("missing checkpoint before the affected window")
    events, corrected = [], []
    for window in range(start, snapshot.window):
        if window not in history:
            raise ValueError(f"missing history for window {window}")
        cut = tuple(r for r in reports if r.window <= window)
        state = evaluate(snapshot.observer, window, cut, prior, parsed)
        events.extend(_changes(history[window], state, snapshot.window))
        corrected.append(state)
        prior = state
    return CorrectionResult(prior, prior.security.state, tuple(events), tuple(corrected))
