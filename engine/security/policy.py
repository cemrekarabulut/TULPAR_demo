"""Candidate WP01 input contract. All LLR quantities are scaled integers."""

from collections.abc import Mapping
from dataclasses import dataclass

MODALITIES = ("EO", "IR", "Radar")


def name(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"expected a nonempty {field}")
    return value


def integer(value, field, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"invalid {field}: {value!r}")
    return value


def _fields(raw, keys, where):
    if not isinstance(raw, Mapping) or raw.keys() != set(keys.split()):
        raise ValueError(f"{where}: expected {keys}")
    return raw


@dataclass(frozen=True)
class Policy:
    window_ms: int
    weights: Mapping[str, int]
    cap: int
    cancel: int
    corroborated: int
    confirmed: int
    refuted: int
    comparison_roots: int
    contradictory_claims: int
    clean_windows: int
    initial_trust: str
    f3_trust: str
    profiles: Mapping[str, tuple[str, str, str]]
    causes: Mapping[str, Mapping[str, str]]

    @classmethod
    def load(cls, raw):
        _fields(raw, "version windowMs weights thresholds channel platform profiles commonCauses",
                "policy")
        if raw["version"] != "0.1":
            raise ValueError("unsupported policy version")
        weights = _fields(raw["weights"], "D N T O U", "weights")
        signs = {"D": 1, "T": 1, "N": -1, "O": -1, "U": 0}
        for outcome, value in weights.items():
            integer(value, outcome, -(2**63))
            if value >= 2**63 or (value > 0) - (value < 0) != signs[outcome]:
                raise ValueError(f"invalid weight for {outcome}")
        limits = _fields(raw["thresholds"], "rootCap cancel corroborated confirmed refuted",
                         "thresholds")
        c, x, a, b, refuted = (
            integer(limits[k], k, -(2**63))
            for k in ("rootCap", "cancel", "corroborated", "confirmed", "refuted")
        )
        if not (0 < x <= c < a <= 2 * c < b <= 3 * c and b >= a + c
                and -3 * c <= refuted <= -a - c):
            raise ValueError("inconsistent LLR thresholds")
        channel = _fields(raw["channel"], "comparisonRoots contradictoryClaims cleanWindows",
                          "channel")
        platform = _fields(raw["platform"], "initial F3", "platform")
        if platform != {"initial": "Trusted", "F3": "Quarantined"}:
            raise ValueError("unsupported platform transition")
        profiles = {}
        if not isinstance(raw["profiles"], Mapping) or not raw["profiles"]:
            raise ValueError("profiles required")
        for source, p in raw["profiles"].items():
            if not isinstance(p, (list, tuple)) or len(p) != 3 or p[2] not in MODALITIES:
                raise ValueError(f"invalid profile for {source}")
            profiles[name(source, "source")] = (name(p[0], "profile"), name(p[1], "build"), p[2])
        causes = raw["commonCauses"]
        if not isinstance(causes, Mapping):
            raise ValueError("commonCauses must map claims to source tags")
        for claim, tags in causes.items():
            name(claim, "claim")
            if not isinstance(tags, Mapping) or not tags.keys() <= profiles.keys():
                raise ValueError(f"invalid common causes for {claim}")
            for tag in tags.values():
                name(tag, "common cause")
        return cls(integer(raw["windowMs"], "windowMs", 1), dict(weights), c, x, a, b, refuted,
                   integer(channel["comparisonRoots"], "comparisonRoots", 2),
                   integer(channel["contradictoryClaims"], "contradictoryClaims", 2),
                   integer(channel["cleanWindows"], "cleanWindows", 1),
                   platform["initial"], platform["F3"], profiles,
                   {claim: dict(tags) for claim, tags in causes.items()})

    def root(self, claim, source):
        cause = self.causes.get(claim, {}).get(source)
        if cause is not None:
            return ("cause", cause)
        profile, build, _ = self.profiles[source]
        return ("profile", profile, build)
