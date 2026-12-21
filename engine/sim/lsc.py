"""Sentetik Local Safety Controller: önerilen hedef noktanın zarf kontrolü.

Demo senaryosu yasak bölgeyi kullanır (plan s. 6, 10). Kontrol kümesinin geri kalanı
RSD-SAF-03c'dendir; sınır değerleri scenario.json'daki demo varsayımlarıdır. LSC
kayıt veya komut çözümlemez ve görev durumunu yazmaz. Aritmetik tamsayıdır (cm).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .mobility import distance_cm
from .scenario import NoGoZone, Point, Scenario


@dataclass(frozen=True)
class LscContext:
    """Değerlendirme anındaki salt okunur simülasyon durumu."""

    scenario: Scenario
    window: int
    now_ms: int
    positions: Mapping[str, Point]
    destinations: Mapping[str, Point]  # daha önce kabul edilmiş hedefler
    energy_left_cm: Mapping[str, int]


@dataclass(frozen=True)
class LscResult:
    request_id: str
    platform_id: str
    window: int
    accepted: bool
    reasons: tuple[str, ...]
    zones: tuple[NoGoZone, ...]  # yolu kesen aktif yasak bölgeler
    waypoint: Point
    speed_cmps: int


def _integer(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"LSC isteği: {name} tamsayı olmalı")
    return value


def _near(a: Point, b: Point, limit_cm: int) -> bool:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 < limit_cm ** 2


def path_enters(zone: NoGoZone, a: Point, b: Point) -> bool:
    """a-b doğrusu bölgenin içinden geçiyor mu? Yarıçapın tam üstü dışarıdadır."""
    if min(a[2], b[2]) > zone.ceiling_cm:
        return False
    center = (zone.x_cm, zone.y_cm, 0)
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    along = (center[0] - a[0]) * dx + (center[1] - a[1]) * dy
    if 0 < along < length2:  # en yakın nokta bacağın içinde
        cross = (center[0] - a[0]) * dy - (center[1] - a[1]) * dx
        return cross * cross < zone.radius_cm ** 2 * length2
    return _near(center, a, zone.radius_cm) or _near(center, b, zone.radius_cm)


def evaluate_lsc(request: Mapping[str, Any], context: LscContext) -> LscResult:
    """İstek: {request_id, platform_id, waypoint: {x_cm, y_cm, z_cm}, speed_cmps}.

    Bütün ihlaller sabit sırayla döner. Biçimsiz istek ret değil programlama
    hatasıdır ve istisna yükseltir.
    """
    pid = request["platform_id"]
    platform = next((p for p in context.scenario.platforms if p.platform_id == pid), None)
    if platform is None:
        raise ValueError(f"LSC isteği: bilinmeyen platform {pid!r}")
    waypoint = tuple(_integer(request["waypoint"][k], k) for k in ("x_cm", "y_cm", "z_cm"))
    speed = _integer(request["speed_cmps"], "speed_cmps")
    limits = context.scenario.lsc_limits
    kind = limits["by_kind"][platform.kind]
    here = context.positions[pid]
    x, y, z = waypoint
    reasons = []

    fence = limits["geofence_m"]
    if not (fence["x_min"] * 100 <= x <= fence["x_max"] * 100
            and fence["y_min"] * 100 <= y <= fence["y_max"] * 100):
        reasons.append("GEOFENCE")
    zones = tuple(zone for zone in context.scenario.no_go_zones
                  if zone.active(context.now_ms) and path_enters(zone, here, waypoint))
    if zones:
        reasons.append("NO_GO_ZONE")
    minimum = limits["separation_m"]
    occupied = [p for other in context.positions if other != pid
                for p in (context.positions[other], context.destinations.get(other)) if p]
    if any(_near(waypoint, p, minimum["horizontal"] * 100)
           and abs(z - p[2]) < minimum["vertical"] * 100 for p in occupied):
        reasons.append("SEPARATION")
    needed = distance_cm(here, waypoint) + distance_cm(waypoint, platform.route[0])
    if needed + kind["energy_reserve_m"] * 100 > context.energy_left_cm[pid]:
        reasons.append("ENERGY_RESERVE")
    if not (0 < speed <= kind["max_speed_mps"] * 100
            and kind["z_min_m"] * 100 <= z <= kind["z_max_m"] * 100):
        reasons.append("KINEMATIC")
    if limits["sea_state"] > kind["max_sea_state"]:
        reasons.append("SEA_STATE")
    return LscResult(request["request_id"], pid, context.window, not reasons, tuple(reasons), zones,
                     waypoint, speed)
