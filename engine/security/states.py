"""Separate channel and platform transitions. No mission or evidence writes."""

from dataclasses import asdict, dataclass, replace

from .findings import Comparison, compare_channels


@dataclass(frozen=True)
class Channel:
    status: str = "Normal"
    clean: int = 0
    contradictions: tuple[Comparison, ...] = ()
    compatible: tuple[str, ...] = ()
    changed_at: int = -1
    basis: tuple[Comparison, ...] = ()
    recovery_periods: tuple[tuple[int, int], ...] = ()

    def eligible(self, window):
        """A closed limit still excludes reports made for recovery only."""
        return self.status != "Limited" and not any(
            start <= window <= end for start, end in self.recovery_periods
        )


@dataclass(frozen=True)
class SecurityState:
    observer: str
    window: int
    channels: dict[tuple[str, str], Channel]
    trust: dict[str, str]

    @classmethod
    def initial(cls, observer, policy):
        if observer not in policy.profiles:
            raise ValueError(f"unconfigured observer {observer}")
        trust = {s: policy.initial_trust for s in sorted(policy.profiles) if s != observer}
        channels = {(s, policy.profiles[s][2]): Channel() for s in trust}
        return cls(observer, -1, channels, trust)

    @property
    def limited(self):
        return {k for k, channel in self.channels.items() if channel.status == "Limited"}


@dataclass(frozen=True)
class SecurityResult:
    state: SecurityState
    findings: tuple[dict, ...]
    events: tuple[dict, ...]


def step_channel(old, comparisons, policy, window):
    """One step per window. Silence interrupts recovery and never escalates."""
    if old.status not in ("Normal", "Flagged", "Limited"):
        raise ValueError(f"unknown channel state {old.status}")
    adverse = {c.claim: c for c in old.contradictions}
    compatible = set(old.compatible)
    fresh = False
    for c in comparisons:
        if c.adverse:
            adverse[c.claim] = c
            compatible.discard(c.claim)
            fresh = True
        else:
            compatible.add(c.claim)
            adverse.pop(c.claim, None)
    status, clean, reason = old.status, 0, None
    if fresh:
        g2 = len(adverse) >= policy.contradictory_claims and len(adverse) > len(compatible)
        reason = "F1/G2" if g2 else "F1/G1"
        if status == "Normal":
            status = "Flagged"
        elif status == "Flagged" and g2:
            status = "Limited"
    elif comparisons and status != "Normal":
        clean = old.clean + 1
        if clean >= policy.clean_windows:
            status = "Flagged" if status == "Limited" else "Normal"
            periods = old.recovery_periods
            if old.status == "Limited":
                # A transition at cut k affects fusion starting at k + 1.
                periods += ((old.changed_at + 1, window),)
            return Channel(status=status, changed_at=window, basis=tuple(comparisons),
                           recovery_periods=periods), "Clean"
    contradictions = tuple(adverse[k] for k in sorted(adverse))
    new = replace(old, status=status, clean=clean, contradictions=contradictions,
                  compatible=tuple(sorted(compatible)))
    if status != old.status:
        new = replace(new, changed_at=window, basis=contradictions)
    return new, reason


def event(event_type, observer, subject, window, **payload):
    return {"type": event_type, "observer": observer, "subject": subject,
            "payload": {"window": window, **payload}}


def advance(prior, window, current, proofs, policy):
    """F3 takes precedence. F1 affects only the named source channel."""
    observer = prior.observer
    channels, trust = dict(prior.channels), dict(prior.trust)
    findings, events = [], []
    for source, proof in sorted(proofs.items()):
        old = trust[source]
        if old == policy.f3_trust:
            continue
        trust[source] = policy.f3_trust
        basis = asdict(proof)
        findings.append({"type": "F3", "grade": "G3", "subject": source, "proof": basis})
        events.append(event("TrustState", observer, source, window, old=old, new=trust[source],
                            reason="F3/G3", proof=basis))

    comparisons = compare_channels(observer, current, prior.limited, policy)
    # Only channels with evidence or a running clean streak need work on this cut.
    streaks = {key for key, channel in channels.items() if channel.clean}
    for key in sorted(streaks | comparisons.keys()):
        source, channel = key
        old = channels.get(key, Channel())
        if old.clean and prior.window + 1 != window:
            old = replace(old, clean=0)
        evidence = comparisons.get(key, ())
        new, reason = step_channel(old, evidence, policy, window)
        channels[key] = new
        if reason and reason.startswith("F1"):
            findings.append({"type": "F1", "grade": reason[-2:], "subject": source,
                             "channel": channel, "evidence": [asdict(c) for c in new.contradictions]})
        if old.status != new.status:
            events.append(event("ChannelState", observer, source, window, channel=channel,
                                old=old.status, new=new.status, reason=reason,
                                evidence=[asdict(c) for c in new.basis]))
    return SecurityResult(SecurityState(observer, window, channels, trust), tuple(findings),
                          tuple(events))
