"""Rota takibi, yerinde bekleme ve LSC'nin kabul ettiği hedefe gidiş.

Konum, mesafe ve enerji tamsayı santimetredir (plan s. 2). Yalnız gösterim için
yazılan enlem, boylam ve rota açısı ondalıktır; hiçbir karar bunları kullanmaz.
"""
from __future__ import annotations

import math

from .scenario import Point, Scenario

_CM_PER_DEG_LAT = 11_132_000


def distance_cm(a: Point, b: Point) -> int:
    return math.isqrt(sum((q - p) ** 2 for p, q in zip(a, b)))


class _Track:
    """Bir aracın bulunduğu doğrusal bacak. target None ise araç durur."""

    def __init__(self, start: Point, target: Point | None, speed_cmps: int) -> None:
        self.start, self.target, self.speed_cmps = start, target, speed_cmps
        self.length = distance_cm(start, target) if target else 0
        self.done = 0  # cm*ms/s birimi: hız (cm/s) * süre (ms); 1000'e bölününce cm

    def position(self) -> Point:
        if not self.target or not self.length:
            return self.target or self.start
        scale = self.length * 1000
        return tuple(a + (b - a) * self.done // scale for a, b in zip(self.start, self.target))


class Mobility:
    def __init__(self, scenario: Scenario) -> None:
        self._s = scenario
        self._t = 0
        self._by_id = {p.platform_id: p for p in scenario.platforms}
        self._leg = {i: 1 for i in scenario.ids}  # rotadaki sıradaki nokta; ayrılınca kullanılmaz
        self._on_route = {i: True for i in scenario.ids}
        self._track = {p.platform_id: _Track(p.route[0], p.route[1], p.speed_cmps)
                       for p in scenario.platforms}
        self._course = {i: self._course_of(self._track[i], 0.0) for i in scenario.ids}
        self._travelled = {i: 0 for i in scenario.ids}  # _Track.done ile aynı birim
        self._cm_per_deg_lon = round(_CM_PER_DEG_LAT * math.cos(math.radians(scenario.origin_lat_deg)))

    @staticmethod
    def _course_of(track: _Track, previous: float) -> float:
        if not track.target or track.start[:2] == track.target[:2]:
            return previous
        dx, dy = track.target[0] - track.start[0], track.target[1] - track.start[1]
        return round(math.degrees(math.atan2(dx, dy)) % 360, 1)

    def advance_to(self, t_ms: int) -> None:
        if t_ms < self._t:
            raise ValueError("mobilite geriye alınamaz")
        dt, self._t = t_ms - self._t, t_ms
        for pid in self._s.ids if dt else ():
            self._move(pid, dt)

    def _move(self, pid: str, dt_ms: int) -> None:
        route = self._by_id[pid].route
        track = self._track[pid]
        left = track.speed_cmps * dt_ms
        while track.target and left:
            step = min(left, track.length * 1000 - track.done)
            track.done += step
            self._travelled[pid] += step
            left -= step
            if track.done < track.length * 1000:
                return
            if not self._on_route[pid]:
                track = _Track(track.target, None, 0)  # hedefte bekler
            else:
                self._leg[pid] = (self._leg[pid] + 1) % len(route)
                track = _Track(track.target, route[self._leg[pid]], track.speed_cmps)
            self._set(pid, track)

    def _set(self, pid: str, track: _Track) -> None:
        self._track[pid] = track
        self._course[pid] = self._course_of(track, self._course[pid])

    def divert(self, pid: str, waypoint: Point, speed_cmps: int) -> None:
        """Yalnız LSC kabulünden sonra çağrılır (RSD-SAF-01c)."""
        self._on_route[pid] = False
        self._set(pid, _Track(self._track[pid].position(), waypoint, speed_cmps))

    def hold(self, pid: str) -> None:
        """LSC reddinden sonra araç bulunduğu yerde bekler (plan s. 6, T12)."""
        self._on_route[pid] = False
        self._set(pid, _Track(self._track[pid].position(), None, 0))

    def positions(self) -> dict[str, Point]:
        return {i: self._track[i].position() for i in self._s.ids}

    def destinations(self) -> dict[str, Point]:
        """LSC'nin kabul ettiği ve hâlâ gidilen hedefler."""
        return {i: self._track[i].target for i in self._s.ids
                if not self._on_route[i] and self._track[i].target}

    def energy_left_cm(self) -> dict[str, int]:
        """Sentetik enerji: kalan menzil."""
        return {i: self._by_id[i].endurance_cm - self._travelled[i] // 1000 for i in self._s.ids}

    def sample(self, pid: str) -> dict[str, object]:
        x, y, z = self._track[pid].position()
        platform = self._by_id[pid]
        return {
            "kind": platform.kind, "group": platform.group, "x_cm": x, "y_cm": y, "z_cm": z,
            "lat_deg": round(self._s.origin_lat_deg + y / _CM_PER_DEG_LAT, 7),
            "lon_deg": round(self._s.origin_lon_deg + x / self._cm_per_deg_lon, 7),
            "course_deg": self._course[pid],
        }
