"""Saat, ağ, LSC, yazıcı ve senaryo birim testleri (T02, T06, T11, T12)."""
import json
from dataclasses import replace
from pathlib import Path

import pytest

from engine.sim.clock import Clock
from engine.sim.lsc import LscContext, evaluate_lsc, path_enters
from engine.sim.mobility import Mobility
from engine.sim.network import Network
from engine.sim.replay_writer import ReplayWriter
from engine.sim.scenario import InputError, load_scenario
from engine.sim.scheduler import DeliveryQueue

ROOT = Path(__file__).resolve().parents[2]
FULL = load_scenario(ROOT / "data" / "scenario.json")
CUT, HEAL = 840_000, 1_020_000  # K2: 14:00-17:00
SAT_DOWN, SAT_UP = 1_502_500, 1_562_500  # 25:02.500-26:02.500
ZONE_ON, ZONE_OFF = 1_620_000, 1_660_000  # 27:00-27:40


# --- T02: Freeze sınırı -----------------------------------------------------

@pytest.mark.parametrize("arrival, window", [(4999, 0), (5000, 1), (5001, 1)])
def test_t02_freeze_boundary(arrival, window):
    clock = Clock(5000, 15_000)
    queue = DeliveryQueue()
    queue.push(arrival, "x")
    seen = [k for k in range(clock.window_count) if queue.freeze(clock.freeze_ms(k))]
    assert seen == [window] == [clock.window_of(arrival)]


def test_queue_keeps_insertion_order_on_equal_time():
    queue = DeliveryQueue()
    for item in ({"b": 1}, {"a": 1}):  # karşılaştırılamayan öğeler
        queue.push(10, item)
    queue.push(9, "ilk")
    assert [i for _, i in queue.freeze(11)] == ["ilk", {"b": 1}, {"a": 1}]


# --- Senaryo ----------------------------------------------------------------

def test_reference_roster():
    groups = {}
    for p in FULL.platforms:
        groups.setdefault(p.group, []).append(p.platform_id)
    assert groups == {  # RSD-ORG-01a
        "A": ["UAV-1", "UAV-2", "UAV-3", "UAV-4", "USV-1", "USV-2"],
        "B": ["UAV-5", "UAV-6", "UAV-7", "UAV-8", "USV-3", "USV-4", "USV-5"],
        "C": ["UAV-9", "UAV-10", "UAV-11", "UAV-12", "USV-6", "USV-7"]}
    assert sum(p.kind == "UAV" for p in FULL.platforms) == 12
    assert FULL.clock.window_count == 361 and FULL.last_sample_ms == 1_800_000


def test_scripted_routes_stay_inside_the_envelope():
    limits = FULL.lsc_limits
    fence, sep = limits["geofence_m"], limits["separation_m"]
    for p in FULL.platforms:
        kind = limits["by_kind"][p.kind]
        assert p.speed_cmps <= kind["max_speed_mps"] * 100
        for a, b in zip(p.route, p.route[1:] + p.route[:1]):
            assert (fence["x_min"] * 100 <= a[0] <= fence["x_max"] * 100
                    and fence["y_min"] * 100 <= a[1] <= fence["y_max"] * 100)
            assert kind["z_min_m"] * 100 <= a[2] <= kind["z_max_m"] * 100
            assert not any(path_enters(z, a, b) for z in FULL.no_go_zones)
    mobility = Mobility(FULL)
    for t in range(0, FULL.last_sample_ms + 1, 5000):
        mobility.advance_to(t)
        points = list(mobility.positions().values())
        for i, a in enumerate(points):
            for b in points[i + 1:]:
                assert ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 >= (sep["horizontal"] * 100) ** 2
                        or abs(a[2] - b[2]) >= sep["vertical"] * 100)
    for p in FULL.platforms:
        assert mobility.energy_left_cm()[p.platform_id] > limits["by_kind"][p.kind]["energy_reserve_m"] * 100


@pytest.mark.parametrize("change", [
    lambda s: s["platforms"].append(s["platforms"][0]),
    lambda s: s["platforms"][0].update(kind="SUB"),
    lambda s: s["time"].update(end_ms=1_804_999),
    lambda s: s["mesh"]["events"][0].update(links=[["UAV-1", "UAV-12"]]),
    lambda s: s["satcom"]["outages"][0].update(end_ms=0),
    lambda s: s.pop("lsc_limits"),
    lambda s: s["platforms"][0].update(speed_mps=1.5),
    lambda s: s["no_go_zones"][0].update(end_ms=0),
])
def test_bad_scenario_is_rejected(tmp_path, change):
    raw = json.loads((ROOT / "data" / "scenario.json").read_text(encoding="utf-8"))
    change(raw)
    path = tmp_path / "scenario.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(InputError):
        load_scenario(path)


# --- T06: bağlantı bölünmesi ------------------------------------------------

def test_t06_partition_boundaries():
    net = Network(FULL)
    assert net.latency("UAV-1", "UAV-12", CUT - 1) is not None
    assert net.latency("UAV-1", "UAV-12", CUT) is None
    assert net.latency("UAV-1", "UAV-12", HEAL - 1) is None
    assert net.latency("UAV-1", "UAV-12", HEAL) is not None
    # Bölünme yalnız C'yi ayırır; bileşen içi ve A-B haberleşmesi sürer.
    assert net.latency("UAV-9", "USV-7", CUT) == FULL.hop_latency_ms
    assert net.latency("UAV-1", "USV-5", CUT) is not None


def test_t06_reconnections_see_a_short_cut_inside_a_window():
    up, down = FULL.link_events[1], FULL.link_events[0]
    short = replace(FULL, link_events=(replace(down, t_ms=1000), replace(up, t_ms=2000)))
    net = Network(short)
    found = {(src, dst): (t, delay) for t, src, dst, delay in net.reconnections(0, 5000)}
    assert found["UAV-1", "UAV-12"] == (2000, net.latency("UAV-1", "UAV-12", 2000))
    assert ("UAV-12", "UAV-1") in found and ("UAV-1", "USV-5") not in found
    # Yarı açık aralık: açılış anı, başladığı pencereye aittir.
    assert not list(net.reconnections(0, 2000)) and not list(net.reconnections(2001, 10_000))
    assert len(list(net.reconnections(2000, 2001))) == len(found)


# --- T11: SATCOM ------------------------------------------------------------

@pytest.mark.parametrize("issued, sent", [
    (SAT_DOWN - 1, SAT_DOWN - 1), (SAT_DOWN, SAT_UP), (SAT_UP - 1, SAT_UP), (SAT_UP, SAT_UP)])
def test_t11_outage_is_half_open(issued, sent):
    delivery, = Network(FULL).route_command(issued, ("USV-1",))
    assert (delivery.sent_ms, delivery.arrival_ms) == (sent, sent + FULL.satcom_delay_ms)
    assert delivery.gateway == "USV-1"


def test_t11_one_gateway_outage_uses_another():
    outage = replace(FULL.outages[0], gateways=("USV-1",))
    delivery, = Network(replace(FULL, outages=(outage,))).route_command(SAT_DOWN, ("USV-1",))
    assert delivery.sent_ms == SAT_DOWN and delivery.gateway == "USV-3"


def test_t11_touching_outages_are_waited_out():
    first = FULL.outages[0]
    second = replace(first, start_ms=first.end_ms, end_ms=first.end_ms + 1000)
    delivery, = Network(replace(FULL, outages=(first, second))).route_command(SAT_DOWN, ("USV-1",))
    assert delivery.sent_ms == second.end_ms


def test_t11_satcom_reaches_the_partitioned_group():
    delivery, = Network(FULL).route_command(CUT, ("UAV-9",))
    assert delivery.gateway == "USV-6"
    assert delivery.arrival_ms == CUT + FULL.satcom_delay_ms + FULL.hop_latency_ms


def test_command_waits_at_the_gateway_until_the_mesh_heals():
    only_a = replace(FULL, gateways=("USV-1",), outages=())
    delivery, = Network(only_a).route_command(CUT, ("UAV-9",))
    assert delivery.sent_ms == CUT and delivery.arrival_ms > HEAL
    never = replace(only_a, link_events=only_a.link_events[:1])
    assert Network(never).route_command(CUT, ("UAV-9",)) == []


# --- T12: LSC ---------------------------------------------------------------

def lsc(platform="UAV-5", point=(-2600, -3000, 120), speed=18, now=0, **changes):
    mobility = Mobility(FULL)
    context = LscContext(FULL, 7, now, mobility.positions(), {}, mobility.energy_left_cm())
    request = {"request_id": "r1", "platform_id": platform, "speed_cmps": speed * 100,
               "waypoint": dict(zip(("x_cm", "y_cm", "z_cm"), (c * 100 for c in point)))}
    return evaluate_lsc(request, replace(context, **changes))


def test_t12_accepts_a_point_inside_the_envelope():
    result = lsc()
    assert result.accepted and result.reasons == () and result.window == 7


@pytest.mark.parametrize("kwargs, reason", [
    (dict(point=(-2600, -4501, 120)), "GEOFENCE"),
    (dict(point=(-8500, -4200, 130)), "SEPARATION"),  # UAV-1'in yanı
    (dict(destinations={"UAV-6": (-260_000, -300_000, 12_000)}), "SEPARATION"),
    (dict(energy_left_cm={"UAV-5": 610_000}), "ENERGY_RESERVE"),
    (dict(speed=26), "KINEMATIC"),
    (dict(speed=0), "KINEMATIC"),
    (dict(point=(-2600, -3000, 301)), "KINEMATIC"),
    (dict(scenario=replace(FULL, lsc_limits={**FULL.lsc_limits, "sea_state": 7})), "SEA_STATE"),
])
def test_t12_rejects_with_the_reason(kwargs, reason):
    result = lsc(**kwargs)
    assert not result.accepted and result.reasons == (reason,)


@pytest.mark.parametrize("now, accepted", [
    (ZONE_ON - 1, True), (ZONE_ON, False), (ZONE_OFF - 1, False), (ZONE_OFF, True)])
def test_t12_zone_is_active_on_a_half_open_interval(now, accepted):
    result = lsc("USV-7", (7600, 1500, 0), 8, now)  # yol bölgeden geçer, uçları dışarıda
    assert result.accepted is accepted
    assert [z.zone_id for z in result.zones] == ([] if accepted else ["NGZ-1"])


def test_zone_geometry():
    zone = replace(FULL.no_go_zones[0], x_cm=0, y_cm=0, radius_cm=100, ceiling_cm=50)
    assert path_enters(zone, (-500, 99, 0), (500, 99, 0))
    assert not path_enters(zone, (-500, 100, 0), (500, 100, 0))  # teğet
    assert not path_enters(zone, (200, 0, 0), (500, 0, 0))  # doğrunun uzantısı keser, yol kesmez
    assert path_enters(zone, (0, 0, 0), (0, 0, 0))
    assert not path_enters(zone, (-500, 0, 51), (500, 0, 51))  # tavanın üstü


def test_t12_reports_every_violation_and_refuses_malformed_requests():
    assert lsc(point=(99_000, 0, 999), speed=99).reasons == ("GEOFENCE", "ENERGY_RESERVE", "KINEMATIC")
    with pytest.raises(ValueError):
        lsc(speed=1.5)
    with pytest.raises(ValueError):
        lsc(platform="UAV-99")


def test_positions_are_integers_and_do_not_depend_on_the_step():
    fine, coarse = Mobility(FULL), Mobility(FULL)
    for t in range(0, 1_800_001, 1000):
        fine.advance_to(t)
    coarse.advance_to(1_800_000)
    assert fine.positions() == coarse.positions()
    assert all(type(c) is int for p in fine.positions().values() for c in p)


# --- Replay yazıcısı --------------------------------------------------------

def test_writer_envelope_and_guards(tmp_path):
    writer = ReplayWriter(tmp_path / "r.jsonl")
    payload = {"n": 1}
    writer.emit("mission", 5, {"type": "TaskStatus", "payload": payload}, observer="UAV-1")
    payload["n"] = 2
    for producer, t, draft in [
        ("mission", 5, {"type": "TrustState"}),  # başka sahibin olayı
        ("mission", 5, {"type": "Uydurma"}),
        ("mission", 4, {"type": "TaskStatus"}),  # zaman geriye
        ("mission", 5, {"type": "TaskStatus", "seq": 9}),  # seq'i yalnız yazıcı verir
        ("mission", 5, {"type": "TaskStatus", "payload": {"x": float("nan")}}),
        ("mission", 5, {"type": "TaskStatus", "subject": 3}),
    ]:
        with pytest.raises(ValueError):
            writer.emit(producer, t, draft)
    writer.emit("mission", 5, {"type": "TaskStatus", "observer": "UAV-2"}, observer="UAV-1")
    writer.close()
    lines = [json.loads(x) for x in (tmp_path / "r.jsonl").read_text(encoding="utf-8").splitlines()]
    assert lines == writer.events
    assert lines[0] == {"seq": 0, "t": 5, "type": "TaskStatus", "observer": "UAV-1", "subject": None,
                        "payload": {"n": 1}}
    assert (lines[1]["seq"], lines[1]["observer"]) == (1, "UAV-2")
