"""Offline projection of recorded facts and T14's shared time axis."""
import re
from pathlib import Path

import pytest

from viewer.replay_reader import ReplayView
from viewer.simdis import BOOKMARKS, SimdisError, build_asi, main


def scene():
    def event(t, type_, subject, observer=None, **payload):
        return dict(t=t, type=type_, observer=observer, subject=subject, payload=payload)

    samples = [event(0, "PlatformSample", f"UAV-{i}", x_cm=i*100, y_cm=i*200, z_cm=0,
                     lat_deg=40+i/100, lon_deg=28+i/100, course_deg=90, group="A", kind="UAV")
               for i in range(1, 4)]
    return ReplayView("scene.jsonl", (*samples,
        event(10, "LinkChange", "UAV-1|UAV-2", a="UAV-1", b="UAV-2", state="down"),
        event(20, "SatcomState", "UAV-2", endpoint="SUP-EP", state="down"),
        event(30, "TrustState", "UAV-2", "UAV-1", new="Quarantined"),
        event(70, "HistoryCorrection", "UAV-2", "UAV-3", kind="trust", new="Quarantined"),
        event(1805000, "RunEnd", None, run_id="LOCAL-14", status="COMPLETE")), False)


def test_t14_asi_uses_run_end_and_panel_times():
    view = scene()
    asi = build_asi(view)
    assert f'#TulparRun "{view.run_id}" "UAV-1" 1805.000' in asi
    timeline = (Path(__file__).parents[2] / "panel/timeline.js").read_text(encoding="utf-8")
    marks = re.findall(r'\{ label: "(K\d)", t: (\d+) \}', timeline)
    assert tuple((label, int(t)) for label, t in marks) == BOOKMARKS
    assert [s for s in asi.splitlines() if s.startswith("#TulparBookmark")] == [
        f"#TulparBookmark {label} {t / 1000:.3f}" for label, t in BOOKMARKS]


def test_simdis_preserves_local_trust_and_delivery_times():
    view = scene()
    a, b = build_asi(view), build_asi(view, "UAV-3")
    assert "#TulparLink 1 2 0.010 0" in a and "#TulparLink 2 0 0.020 0" in b
    assert "#TulparRing 2 0.030 red" in a and "#TulparRing 2 0.030 red" not in b
    assert "#TulparRing 2 0.070 red" in b and "#TulparRing 2 0.070 red" not in a
    with pytest.raises(SimdisError):
        build_asi(view, "absent")
    with pytest.raises(SimdisError):
        build_asi(ReplayView(view.source_name, view.events, True))


def test_simdis_rejects_bad_input_without_overwriting_replay(tmp_path):
    source = tmp_path / "broken.jsonl"
    source.write_bytes(b"broken")
    assert main([str(source), str(source)]) == 2
    assert main([str(source), str(tmp_path / "out.asi")]) == 2
    assert source.read_bytes() == b"broken"
    assert not (tmp_path / "out.asi").exists()
