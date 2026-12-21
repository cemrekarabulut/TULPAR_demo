"""data/scenario.json okuma ve doğrulama. Hatalı girdi koşuyu başlatmaz."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .clock import Clock

Point = tuple[int, int, int]  # yerel ENU, santimetre
KINDS = ("UAV", "USV")


class InputError(ValueError):
    """Girdi dosyası eksik ya da sözleşmeye aykırı."""


@dataclass(frozen=True)
class Platform:
    platform_id: str
    kind: str
    group: str
    speed_cmps: int
    route: tuple[Point, ...]  # kapalı devre; ilk nokta başlangıç konumu
    endurance_cm: int


@dataclass(frozen=True)
class Outage:
    gateways: tuple[str, ...]
    start_ms: int
    end_ms: int


@dataclass(frozen=True)
class NoGoZone:
    zone_id: str
    x_cm: int
    y_cm: int
    radius_cm: int
    ceiling_cm: int  # bu yüksekliğin üstü serbest
    start_ms: int
    end_ms: int

    def active(self, t_ms: int) -> bool:
        return self.start_ms <= t_ms < self.end_ms


@dataclass(frozen=True)
class LinkEvent:
    t_ms: int
    up: bool
    links: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    clock: Clock
    sample_period_ms: int
    last_sample_ms: int
    origin_lat_deg: float
    origin_lon_deg: float
    platforms: tuple[Platform, ...]  # dosyadaki sıra = koşudaki sabit sıra
    links: tuple[tuple[str, str], ...]
    link_events: tuple[LinkEvent, ...]
    hop_latency_ms: int
    satcom_endpoint: str
    satcom_delay_ms: int
    gateways: tuple[str, ...]
    outages: tuple[Outage, ...]
    no_go_zones: tuple[NoGoZone, ...]
    lsc_limits: Mapping[str, Any]

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(p.platform_id for p in self.platforms)

    def expand(self, recipients: list[str], where: str) -> tuple[str, ...]:
        """Platform kimliği, grup adı veya "ALL" listesini sabit sıralı alıcılara açar."""
        chosen: set[str] = set()
        for name in recipients:
            members = [p.platform_id for p in self.platforms
                       if name in ("ALL", p.group, p.platform_id)]
            if not members:
                raise InputError(f"{where}: bilinmeyen alıcı {name!r}")
            chosen.update(members)
        return tuple(i for i in self.ids if i in chosen)


def link_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def read_json(path: Path) -> Any:
    def reject_constant(name: str) -> None:
        raise InputError(f"{path}: {name} geçerli bir sayı değil")

    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out = dict(pairs)
        if len(out) != len(pairs):
            raise InputError(f"{path}: yinelenen JSON anahtarı")
        return out

    try:
        text = path.read_text(encoding="utf-8")
        return json.loads(text, parse_constant=reject_constant, object_pairs_hook=unique)
    except (FileNotFoundError, NotADirectoryError):
        raise InputError(f"girdi dosyası yok: {path}") from None
    except OSError as exc:  # ör. klasör, izin yok: kullanıcıya HATA olarak gösterilir
        raise InputError(f"girdi dosyası okunamadı: {path} ({exc.strerror or exc})") from None
    except json.JSONDecodeError as exc:
        raise InputError(f"{path}: JSON okunamadı ({exc})") from exc


def require_ms(value: Any, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise InputError(f"{where}: negatif olmayan tamsayı ms olmalı, gelen {value!r}")
    return value


def _cm(value_m: Any) -> int:
    if isinstance(value_m, bool) or not isinstance(value_m, int):
        raise InputError(f"metre değerleri tamsayı olmalı, gelen {value_m!r}")
    return value_m * 100


def load_scenario(path: Path) -> Scenario:
    raw = read_json(path)
    try:
        return _parse(raw)
    except InputError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise InputError(f"{path}: geçersiz senaryo ({type(exc).__name__}: {exc})") from exc


def _parse(raw: Mapping[str, Any]) -> Scenario:
    time = raw["time"]
    clock = Clock(require_ms(time["window_ms"], "window_ms"), require_ms(time["end_ms"], "end_ms"))
    period = require_ms(time["sample_period_ms"], "sample_period_ms")
    last_sample = require_ms(time["last_sample_ms"], "last_sample_ms")
    if not period or clock.window_ms % period or last_sample % period or last_sample >= clock.end_ms:
        raise InputError("örnekleme periyodu pencereyi bölmeli, son örnek koşu içinde olmalı")

    platforms = []
    for p in raw["platforms"]:
        route = tuple((_cm(x), _cm(y), _cm(z)) for x, y, z in p["route_m"])
        platform = Platform(p["id"], p["kind"], p["group"], _cm(p["speed_mps"]), route,
                            _cm(p["endurance_m"]))
        if platform.kind not in KINDS:
            raise InputError(f"{platform.platform_id}: bilinmeyen tür {platform.kind!r}")
        if platform.speed_cmps <= 0 or len(set(route)) < 2:
            raise InputError(f"{platform.platform_id}: hız pozitif, rota en az iki farklı nokta olmalı")
        platforms.append(platform)
    ids = [p.platform_id for p in platforms]
    groups = {p.group for p in platforms}
    if len(set(ids)) != len(ids) or set(ids) & {*groups, "ALL"}:
        raise InputError("platform kimlikleri tekil olmalı ve grup adlarıyla çakışmamalı")

    mesh = raw["mesh"]
    if mesh["intra_group"] != "full":
        raise InputError("mesh.intra_group için yalnız 'full' destekleniyor")
    links = {link_key(a.platform_id, b.platform_id)
             for i, a in enumerate(platforms) for b in platforms[i + 1:] if a.group == b.group}
    for a, b in mesh["inter_group_links"]:
        if a not in ids or b not in ids or a == b:
            raise InputError(f"geçersiz bağlantı: {a}|{b}")
        links.add(link_key(a, b))
    events = []
    for e in mesh["events"]:
        changed = tuple(link_key(a, b) for a, b in e["links"])
        if e["state"] not in ("up", "down") or not set(changed) <= links:
            raise InputError(f"geçersiz bağlantı olayı: {e}")
        events.append(LinkEvent(require_ms(e["t_ms"], "mesh.events.t_ms"), e["state"] == "up", changed))
    if [e.t_ms for e in events] != sorted({e.t_ms for e in events}):
        raise InputError("bağlantı olayları artan ve farklı zamanlarda olmalı")

    sat = raw["satcom"]
    gateways = tuple(sat["gateways"])
    if not set(gateways) <= set(ids):
        raise InputError("bilinmeyen gateway")
    outages = []
    for o in sat["outages"]:
        outage = Outage(tuple(o["gateways"]), require_ms(o["start_ms"], "outage.start_ms"),
                        require_ms(o["end_ms"], "outage.end_ms"))
        if outage.start_ms >= outage.end_ms or not set(outage.gateways) <= set(gateways):
            raise InputError(f"geçersiz SATCOM kesintisi: {o}")
        outages.append(outage)

    zones = []
    for z in raw["no_go_zones"]:
        zone = NoGoZone(z["id"], _cm(z["x_m"]), _cm(z["y_m"]), _cm(z["radius_m"]), _cm(z["ceiling_m"]),
                        require_ms(z["start_ms"], "zone.start_ms"), require_ms(z["end_ms"], "zone.end_ms"))
        if zone.radius_cm <= 0 or zone.start_ms >= zone.end_ms:
            raise InputError(f"geçersiz yasak bölge: {z}")
        zones.append(zone)

    return Scenario(
        scenario_id=raw["scenario_id"], clock=clock, sample_period_ms=period,
        last_sample_ms=last_sample, origin_lat_deg=float(raw["origin"]["lat_deg"]),
        origin_lon_deg=float(raw["origin"]["lon_deg"]), platforms=tuple(platforms),
        links=tuple(sorted(links)), link_events=tuple(events),
        hop_latency_ms=require_ms(mesh["hop_latency_ms"], "hop_latency_ms"),
        satcom_endpoint=sat["endpoint"],
        satcom_delay_ms=require_ms(sat["one_way_delay_ms"], "one_way_delay_ms"),
        gateways=gateways, outages=tuple(outages), no_go_zones=tuple(zones), lsc_limits=raw["lsc_limits"])
