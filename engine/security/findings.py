"""Local F1 channel comparisons and F3 equivocation for the offline demo."""

from collections import defaultdict
from dataclasses import dataclass

from .fusion import reduce_root


@dataclass(frozen=True)
class Proof:
    source: str
    window: int
    obs_id: str
    claim: str
    records: tuple[tuple[str, str], ...]


def conflicts(observer, reports):
    """Two verified values in one signed slot. Transport fields are not evidence."""
    slots = defaultdict(dict)
    for r in reports:
        if r.source != observer:
            slot = (r.source, r.window, r.obs_id, r.claim)
            slots[slot].setdefault(r.value, r.record_id)
    proofs = {}
    for slot, values in sorted(slots.items()):
        if len(values) > 1:
            proofs.setdefault(slot[0], Proof(*slot, tuple(sorted(values.items()))))
    return proofs


@dataclass(frozen=True)
class Comparison:
    claim: str
    adverse: bool
    records: tuple[str, ...]
    opposing: int
    agreeing: int


def compare_channels(observer, current, limited, policy):
    """Compare fresh reports against independent roots in their event window.

    A limited source can demonstrate recovery but cannot vote on another source.
    """
    by_channel = defaultdict(list)
    by_claim = defaultdict(lambda: defaultdict(list))
    for r in current:
        if r.source != observer:
            by_channel[r.key, r.claim].append(r)
        if r.key not in limited:
            by_claim[r.claim][r.root].append(r)

    roots = {claim: [reduce_root(group, policy) for _, group in sorted(groups.items())]
             for claim, groups in by_claim.items()}
    result = defaultdict(list)
    for (key, claim), group in sorted(by_channel.items()):
        own = reduce_root(group, policy)
        if not own.llr:
            continue
        others = [c for c in roots.get(claim, ()) if c.root != own.root and c.llr]
        opposing = sum(c.llr * own.llr < 0 for c in others)
        agreeing = len(others) - opposing
        if max(opposing, agreeing) < policy.comparison_roots or opposing == agreeing:
            continue
        records = own.records + tuple(ref for c in others for ref in c.records)
        result[key].append(Comparison(claim, opposing > agreeing, records, opposing, agreeing))
    return result
