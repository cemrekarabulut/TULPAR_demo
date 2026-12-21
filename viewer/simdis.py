"""Replay'den SIMDIS SDK ASI dosyası (WP05, plan s. 11'deki B planı).

SIMDIS SDK örneği `example_asiviewer` ASI biçimindeki platform izlerini, ışınları
(beam) ve kapıları (gate) zaman kaydırıcısıyla oynatır. Bu modül tamamlanmış bir
`replay.jsonl` dosyasını o biçime çevirir; hiçbir kararı, sınıfı ya da güveni hesaplamaz,
olay alanlarını bire bir görsel öğeye aktarır:

| Replay | ASI |
| --- | --- |
| `PlatformSample` (1 Hz) | Platform izi: `lat_deg`, `lon_deg`, `z_cm`, `course_deg` |
| `LinkChange` | İki platform arasında hedef ışını: `up` yeşil, `down` kırmızı |
| `SatcomState` | Ağ geçidinden `SUP-EP` uç noktasına ışın: `up` yeşil, `down` gri |
| `TrustState`, `HistoryCorrection` (`kind: trust`) | Seçilen gözlemciye göre her platformun çevresinde halka |
| `LscDecision.zones` | Yasak bölge diski, `start_ms`-`end_ms` arasında görünür |
| `RunEnd.run_id` | Sahnede "RUN <RunId>" etiketi (T14) |

Halkanın rengi gözlemcinin o ana kadarki son güven olayının `new` değeridir; ilk durum
sözleşmedeki başlangıç durumu `Trusted`'dır. Gözlemcinin kendi halkası beyazdır ("self").
`SUP-EP`, RUN etiketi ve yasak bölge sahnede sabit noktalardır; yerel (x, y) konumları
örneklerdeki doğrusal (x_cm, y_cm) -> (enlem, boylam) eşlemesiyle yerleştirilir.

TULPAR'ın simVis oynatıcısı yerel düzlemi ve renkleri #Tulpar yorumlarından okur.
Bu satırlar standart ASI okuyucuları için yorumdur. Birimler saniye ve metredir.

Kullanım: python -m viewer.simdis <replay.jsonl> <çıktı.asi> [--observer UAV-1]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping

from viewer.replay_reader import ReplayView, load_replay

BOOKMARKS = (("K1", 340000), ("K2", 840000), ("K2", 1025000),
             ("K3", 1380000), ("K3", 1530000), ("K3", 1620000))
DEFAULT_OBSERVER = "UAV-1"  # plan s. 6: gözlemci değiştirilemiyorsa halkalar UAV-1'e göre
ICONS = {"UAV": "dragon_eye/dragon_eye.ive", "USV": "USSV/ussv.ive"}
TRUST_COLORS = {"Trusted": "green", "Watch": "yellow", "Restricted": "orange", "Quarantined": "red"}
LINK_COLORS = {"up": "green", "down": "red"}
SATCOM_COLORS = {"up": "green", "down": "gray"}
INITIAL_TRUST = "Trusted"

RUN_MARKER_ID, SUPEP_ID = 100, 101
ZONE_PLATFORM, LINK_BEAM, SATCOM_BEAM, RING_BEAM, RING_GATE, ZONE_BEAM, ZONE_GATE = (
    200, 1000, 2000, 3000, 4000, 5000, 6000)
SUPEP_ALT_M = 6000.0  # soyut uydu uç noktası; yalnız çizgi yönü için
RUN_MARKER_ALT_M = 1500.0
RING_INNER_M, RING_OUTER_M = 180.0, 260.0


class SimdisError(ValueError):
    """Replay ASI dosyasına çevrilemiyor."""


def _seconds(t_ms: int) -> str:
    return f"{t_ms / 1000:.3f}"


def _quote(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


class _LocalToGeo:
    """Örneklerdeki doğrusal eşleme: enlem y'ye, boylam x'e bağlıdır (motorun yerel düzlemi)."""

    def __init__(self, samples: list[Mapping[str, Any]]) -> None:
        by_y = sorted(samples, key=lambda p: p["y_cm"])
        by_x = sorted(samples, key=lambda p: p["x_cm"])
        lo_y, hi_y, lo_x, hi_x = by_y[0], by_y[-1], by_x[0], by_x[-1]
        if hi_y["y_cm"] == lo_y["y_cm"] or hi_x["x_cm"] == lo_x["x_cm"]:
            raise SimdisError("konum örnekleri enlem/boylam eşlemesi için yetersiz")
        self.lat_per_cm = (hi_y["lat_deg"] - lo_y["lat_deg"]) / (hi_y["y_cm"] - lo_y["y_cm"])
        self.lon_per_cm = (hi_x["lon_deg"] - lo_x["lon_deg"]) / (hi_x["x_cm"] - lo_x["x_cm"])
        self.lat0 = lo_y["lat_deg"] - lo_y["y_cm"] * self.lat_per_cm
        self.lon0 = lo_x["lon_deg"] - lo_x["x_cm"] * self.lon_per_cm

    def __call__(self, x_cm: float, y_cm: float) -> tuple[float, float]:
        return self.lat0 + y_cm * self.lat_per_cm, self.lon0 + x_cm * self.lon_per_cm


def build_asi(view: ReplayView, observer: str = DEFAULT_OBSERVER) -> str:
    """ASI metni. Replay'i değiştirmez."""
    if view.test_only or not view.run_id or view.run_end.get("status") != "COMPLETE":
        raise SimdisError("yalnız COMPLETE durumunda, RunId içeren replay açılabilir")
    events = view.events
    samples = [e for e in events if e["type"] == "PlatformSample"]
    if not samples:
        raise SimdisError("replay'de PlatformSample yok")
    platforms: dict[str, int] = {}
    kinds: dict[str, tuple[str, str]] = {}
    for e in samples:
        if e["subject"] not in platforms:
            platforms[e["subject"]] = len(platforms) + 1
            kinds[e["subject"]] = (str(e["payload"]["kind"]), str(e["payload"]["group"]))
    if observer not in platforms:
        raise SimdisError(f"gözlemci {observer!r} replay'de yok; seçenekler: {', '.join(platforms)}")
    geo = _LocalToGeo([e["payload"] for e in samples])
    run_end = view.run_end or {}
    run_id = str(run_end.get("run_id", "?"))
    status = str(run_end.get("status", "?"))

    out: list[str] = [
        f"# TULPAR replay -> SIMDIS ASI. RunId {run_id}, durum {status}, kaynak {_quote(view.source_name)}",
        f"# Halkalar gözlemci {observer} için. Üreten: python -m viewer.simdis (sonuç hesaplanmaz).",
        "Version 1",
        "DegreeAngles 1",
        "ReferenceYear 2026",
    ]

    out.append(f'#TulparRun {_quote(run_id)} {_quote(observer)} {_seconds(view.last_t)}')
    for crisis, t in BOOKMARKS:
        out.append(f"#TulparBookmark {crisis} {_seconds(t)}")

    def static_platform(pid: int, name: str, lat: float, lon: float, alt: float) -> None:
        out.extend([f"PlatformID {pid}", f"PlatformName {pid} {_quote(name)}",
                    f"PlatformData {pid} -1 {lat:.7f} {lon:.7f} {alt:.1f} 0 0 0 0 0 0"])

    # Platformlar ve izleri
    for name, pid in platforms.items():
        kind, group = kinds[name]
        out.append(f"#TulparPlatform {pid} {_quote(name)} {_quote(kind)} {_quote(group)}")
        out.append(f"PlatformID {pid}")
        out.append(f"PlatformName {pid} {_quote(f'{name} ({group})')}")
        if kind in ICONS:
            out.append(f"PlatformIcon {pid} {_quote(ICONS[kind])}")
    for e in samples:
        p = e["payload"]
        out.append(f"#TulparPoint {platforms[e['subject']]} {_seconds(e['t'])} "
                   f"{p['x_cm']/100} {p['y_cm']/100} {p['z_cm']/100} {p['course_deg']}")
        out.append(f"PlatformData {platforms[e['subject']]} {_seconds(e['t'])} {p['lat_deg']:.7f} "
                   f"{p['lon_deg']:.7f} {p['z_cm'] / 100:.2f} {p['course_deg']:.1f} 0 0 0 0 0")

    lat0, lon0 = geo(0, 0)
    static_platform(RUN_MARKER_ID, f"RUN {run_id} | {status} | gözlemci {observer}", lat0, lon0, RUN_MARKER_ALT_M)

    # Wi-Fi bağlantıları
    links: dict[tuple[str, str], int] = {}
    for e in events:
        if e["type"] != "LinkChange":
            continue
        a, b, state = e["payload"]["a"], e["payload"]["b"], e["payload"]["state"]
        if a not in platforms or b not in platforms:
            continue
        out.append(f"#TulparLink {platforms[a]} {platforms[b]} {_seconds(e['t'])} {int(state == 'up')}")
        key = (a, b)
        if key not in links:
            bid = links[key] = LINK_BEAM + len(links)
            out.extend(_target_beam(bid, platforms[a], platforms[b], e["t"]))
        out.append(f"BeamColorCmd {links[key]} {_seconds(e['t'])} {LINK_COLORS.get(state, 'white')}")

    # SATCOM
    satcom = [e for e in events if e["type"] == "SatcomState" and e["subject"] in platforms]
    if satcom:
        endpoint = str(satcom[0]["payload"].get("endpoint", "SUP-EP"))
        static_platform(SUPEP_ID, f"{endpoint} (SATCOM)", lat0, lon0, SUPEP_ALT_M)
        beams: dict[str, int] = {}
        for e in satcom:
            gw = e["subject"]
            out.append(f"#TulparLink {platforms[gw]} 0 {_seconds(e['t'])} {int(e['payload']['state'] == 'up')}")
            if gw not in beams:
                bid = beams[gw] = SATCOM_BEAM + len(beams)
                out.extend(_target_beam(bid, platforms[gw], SUPEP_ID, e["t"]))
            out.append(f"BeamColorCmd {beams[gw]} {_seconds(e['t'])} "
                       f"{SATCOM_COLORS.get(e['payload']['state'], 'white')}")

    # Güven halkaları (seçilen gözlemcinin yerel durumu)
    first_t = view.first_t
    for n, (name, pid) in enumerate(platforms.items()):
        beam, gate = RING_BEAM + n, RING_GATE + n
        out.extend(_ring(pid, beam, gate, first_t, RING_INNER_M, RING_OUTER_M))
        color = "white" if name == observer else TRUST_COLORS[INITIAL_TRUST]
        out.append(f"GateColorCmd {gate} {_seconds(first_t)} {color}")
        out.append(f"#TulparRing {pid} {_seconds(first_t)} {color}")
        if name == observer:
            continue
        for e in _trust_events(events, observer, name):
            new = TRUST_COLORS.get(e["payload"]["new"], "white")
            if new != color:  # geç düzeltme her etkilenen pencere için ayrı olaydır; renk bir kez değişir
                out.append(f"#TulparRing {pid} {_seconds(e['t'])} {new}")
                color = new
                out.append(f"GateColorCmd {gate} {_seconds(e['t'])} {color}")

    # LSC yasak bölgeleri
    zones: dict[str, Mapping[str, Any]] = {}
    for e in events:
        if e["type"] == "LscDecision":
            p = e["payload"]
            if e["subject"] in platforms:
                x, y, _ = p["waypoint_cm"]
                out.append(f"#TulparRoute {platforms[e['subject']]} {_seconds(e['t'])} "
                           f"{x/100} {y/100} {int(p['accepted'])}")
            for zone in p.get("zones", ()):
                zones.setdefault(str(zone["zone_id"]), zone)
    for n, (zone_id, zone) in enumerate(sorted(zones.items())):
        lat, lon = geo(zone["x_cm"], zone["y_cm"])
        static_platform(ZONE_PLATFORM + n, f"{zone_id} (LSC yasak bölge)", lat, lon, 0.0)
        radius = zone["radius_cm"] / 100
        out.append(f"#TulparZone {_quote(zone_id)} {zone['x_cm']/100} {zone['y_cm']/100} "
                   f"{radius} {_seconds(zone['start_ms'])} {_seconds(zone['end_ms'])}")
        out.extend(_ring(ZONE_PLATFORM + n, ZONE_BEAM + n, ZONE_GATE + n, first_t, 0.0, radius, on=False))
        gate = ZONE_GATE + n
        out.append(f"GateColorCmd {gate} {_seconds(first_t)} orange")
        out.append(f"GateOnOffCmd {gate} {_seconds(zone['start_ms'])} 1")
        out.append(f"GateOnOffCmd {gate} {_seconds(zone['end_ms'])} 0")
    return "\n".join(out) + "\n"


def _target_beam(beam: int, host: int, target: int, t_ms: int) -> list[str]:
    return [f"BeamID {host} {beam}", f"BeamType {beam} {_quote('TARGET')}", f"HorzBW {beam} 0.2",
            f"VertBW {beam} 0.2", f"BeamTargetIDCmd {beam} {_seconds(t_ms)} {target}",
            f"BeamDataRAE {beam} {_seconds(t_ms)} 0 0 1", f"BeamOnOffCmd {beam} {_seconds(t_ms)} 1"]


def _ring(host: int, beam: int, gate: int, t_ms: int, inner_m: float, outer_m: float,
          on: bool = True) -> list[str]:
    """Yatay düzlemde 360 derecelik kapı: platformun çevresinde halka (inner 0 ise disk)."""
    return [f"BeamID {host} {beam}", f"HorzBW {beam} 0.1", f"VertBW {beam} 0.1",
            f"BeamDataRAE {beam} {_seconds(t_ms)} 0 -90 0.1", f"BeamOnOffCmd {beam} {_seconds(t_ms)} 1",
            f"GateID {beam} {gate}", f"GateDataRAE {gate} {_seconds(t_ms)} 0 0 360 4 "
            f"{inner_m:.1f} {outer_m:.1f} {(inner_m + outer_m) / 2:.1f}",
            f"GateOnOffCmd {gate} {_seconds(t_ms)} {int(on)}"]


def _trust_events(events: Iterable[Mapping[str, Any]], observer: str,
                  subject: str) -> list[Mapping[str, Any]]:
    return [e for e in events if e["observer"] == observer and e["subject"] == subject and (
        e["type"] == "TrustState"
        or e["type"] == "HistoryCorrection" and e["payload"].get("kind") == "trust")]


def main(argv: list[str]) -> int:
    args = list(argv)
    observer = DEFAULT_OBSERVER
    if "--observer" in args:
        at = args.index("--observer")
        if at + 1 >= len(args):
            print("HATA: --observer bir platform kimliği ister", file=sys.stderr)
            return 2
        observer = args.pop(at + 1)
        args.pop(at)
    if len(args) != 2:
        print("Kullanım: python -m viewer.simdis <replay.jsonl> <çıktı.asi> [--observer UAV-1]",
              file=sys.stderr)
        return 2
    try:
        target = Path(args[1])
        if target.exists() and target.samefile(args[0]):
            raise SimdisError("çıktı replay ile aynı dosya olamaz")
        view = load_replay(args[0])
        text = build_asi(view, observer)
        target.write_text(text, encoding="utf-8", newline="\n")
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 2
    print(f"ASI yazıldı: {target} ({len(text.splitlines())} satır, RunId {view.run_id}, gözlemci {observer})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
