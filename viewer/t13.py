"""T13 kabul denetimi (WP05): replay şeması, sıra ve konum örnekleri.

Denetlenen: olay türleri ve dondurulmuş payload alanları ortak sözleşmeye uyar
(`engine.contracts.EVENT_TYPES`, `REQUIRED_PAYLOAD`); `seq`/`t` sırası (okuyucu); her platform
için her örnek anında tam bir `PlatformSample` (19 × 1801 gibi); son örnek ve son pencere
açıklığı; tek `RunEnd` en sonda, pencere sayısı ve senaryo kimliği. Beklenen değerler
`scenario.json`dan okunur, koda gömülmez. Denetim yalnız okur; replay'i değiştirmez.

Kullanım: python -m viewer.t13 <replay.jsonl> <scenario.json>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Mapping

from engine.contracts import EVENT_TYPES, REQUIRED_PAYLOAD
from viewer.replay_reader import ReplayError, ReplayView, load_replay

MAX_LISTED = 10


def check_t13(view: ReplayView, scenario: Mapping[str, Any]) -> list[str]:
    """Sorun listesi döndürür; boş liste T13'ün geçtiğini gösterir."""
    problems: list[str] = []
    time = scenario["time"]
    window_ms, end_ms = time["window_ms"], time["end_ms"]
    period, last_sample = time["sample_period_ms"], time["last_sample_ms"]
    platforms = [p["id"] for p in scenario["platforms"]]
    ticks = last_sample // period + 1

    unknown = sorted({e["type"] for e in view.events} - EVENT_TYPES)
    if unknown:
        problems.append(f"sözleşmede olmayan olay türü: {', '.join(unknown)}")
    missing_fields = []
    for event in view.events:
        need = REQUIRED_PAYLOAD.get(event["type"], ())
        lacking = [k for k in need if k not in event["payload"]]
        if lacking:
            missing_fields.append(f"seq {event['seq']} {event['type']}: {', '.join(lacking)}")
    problems += [f"dondurulmuş payload alanı eksik: {m}" for m in missing_fields[:MAX_LISTED]]

    seen: dict[str, list[int]] = {pid: [] for pid in platforms}
    strangers = set()
    for event in view.events:
        if event["type"] == "PlatformSample":
            if event["subject"] in seen:
                seen[event["subject"]].append(event["t"])
            else:
                strangers.add(str(event["subject"]))
    if strangers:
        problems.append(f"senaryoda olmayan platform örneği: {', '.join(sorted(strangers))}")
    expected = list(range(0, last_sample + 1, period))
    total = sum(len(v) for v in seen.values())
    if total != len(platforms) * ticks:
        problems.append(f"konum örneği {total}, beklenen {len(platforms)} × {ticks} = {len(platforms) * ticks}")
    wrong = [pid for pid, ts in seen.items() if ts != expected]
    if wrong:
        problems.append(f"örnek anları 0..{last_sample} ms / {period} ms ile eşleşmeyen platform: "
                        + ", ".join(wrong[:MAX_LISTED]))

    last_window_open = end_ms - window_ms
    if not last_window_open <= last_sample < end_ms:
        problems.append(f"son örnek {last_sample} ms son pencerede değil [{last_window_open}, {end_ms})")

    run_ends = [e for e in view.events if e["type"] == "RunEnd"]
    if len(run_ends) != 1 or view.events[-1]["type"] != "RunEnd":
        problems.append(f"tam bir RunEnd en sonda olmalı ({len(run_ends)} bulundu)")
    else:
        end = view.events[-1]
        if end["t"] != end_ms:
            problems.append(f"RunEnd t {end['t']}, beklenen {end_ms}")
        if end["payload"].get("windows") != end_ms // window_ms:
            problems.append(f"RunEnd windows {end['payload'].get('windows')}, beklenen {end_ms // window_ms}")
        if end["payload"].get("scenario_id") != scenario.get("scenario_id"):
            problems.append("RunEnd scenario_id senaryo kimliğiyle aynı değil")
    if view.last_t > end_ms:
        problems.append(f"koşu sonundan ({end_ms}) sonra olay var")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("kullanım: python -m viewer.t13 <replay.jsonl> <scenario.json>", file=sys.stderr)
        return 2
    try:
        view = load_replay(argv[0])
    except ReplayError as exc:
        print("T13 FAIL: replay okunamadı", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    scenario = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    problems = check_t13(view, scenario)
    samples = view.type_counts().get("PlatformSample", 0)
    label = " [TEST ONLY]" if view.test_only else ""
    print(f"{view.source_name}{label}: RunId {view.run_id}, {len(view.events)} olay, {samples} konum örneği")
    if problems:
        print("T13 FAIL")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("T13 PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
