"""Write the deterministic synthetic observation input for the WP03 reference run."""

import argparse
import json
from pathlib import Path

from engine.mission.commands import GROUPS
from engine.mission.inputs import validate_observations

DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "data" / "observations.json"

C0 = "C0"
C1 = "C1-berth3-empty"
C2 = "C2-contact7"


def _reference_records() -> list[tuple]:
    # (logical ms, observer, claim, value, modality, demo profile, shared source)
    return [
        (150_000, "UAV-4", C0, "D", "EO", "EO-A", None),
        (150_000, "UAV-1", C0, "N", "EO", "EO-B", None),
        (150_000, "UAV-2", C0, "N", "EO", "EO-C", None),
        (150_000, "USV-1", C0, "N", "RADAR", "RADAR-A", None),
        (150_000, "USV-2", C0, "N", "RADAR", "RADAR-B", None),
        (305_000, "UAV-4", C1, "D", "EO", "EO-A", "FEED-7"),
        (305_000, "UAV-5", C1, "D", "EO", "EO-A", "FEED-7"),
        (305_000, "USV-1", C1, "N", "RADAR", "RADAR-A", None),
        (305_000, "USV-2", C1, "N", "RADAR", "RADAR-B", None),
        (305_000, "UAV-1", C1, "N", "EO", "EO-B", None),
        (305_000, "UAV-2", C1, "N", "EO", "EO-C", None),
        (780_000, "UAV-1", C2, "D", "EO", "EO-B", None),
        (780_000, "UAV-5", C2, "D", "IR", "IR-A", None),
        (780_000, "USV-3", C2, "D", "RADAR", "RADAR-C", None),
        (900_000, "USV-6", C2, "D", "RADAR", "RADAR-D", None),
    ]


def build_observations() -> list[dict]:
    raw = _reference_records()
    platforms = tuple(platform for members in GROUPS.values() for platform in members)
    for cycle, start_ms in enumerate((30_000, 180_000), start=1):
        for slot, observer in enumerate(platforms):
            modality = "EO" if observer.startswith("UAV-") else "RADAR"
            raw.append((start_ms + slot * 2_000, observer, f"BG-{cycle}-{observer}",
                        "U", modality, f"{modality}-BG", None))

    rows = []
    for number, (time_ms, observer, claim, value, modality, profile, cause) in enumerate(
        sorted(raw, key=lambda row: row[:3]), start=1,
    ):
        rows.append({
            "obsId": f"OBS-{number:04d}", "t": time_ms, "observer": observer, "claim": claim,
            "value": value, "modality": modality, "profile": profile, "commonCause": cause,
        })
    validate_observations(rows)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    rendered = json.dumps(build_observations(), ensure_ascii=False, indent=2) + "\n"
    args.out.write_text(rendered, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
