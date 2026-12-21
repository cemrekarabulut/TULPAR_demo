"""Runner ve CLI testleri. Sahte modüllerle çalışır; gerçek entegrasyon testi değildir."""
import json
import random
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from sim_doubles import Doubles

from engine.__main__ import main
from engine.contracts import SetupError
from engine.sim.inputs import Transmission, load_inputs
from engine.sim.outputs import MARKER_NAME
from engine.sim.ports import MissingModuleError, Modules, load_modules
from engine.sim.runner import INCOMPLETE, run
from engine.sim.scenario import InputError, LinkEvent

ROOT = Path(__file__).resolve().parents[2]
MINI_DIR = ROOT / "tests" / "sim" / "mini"
MINI = load_inputs(MINI_DIR, allow_missing=True)
IDS = MINI.scenario.ids  # UAV-1, USV-1 (grup A); USV-3 (grup B)


def record(record_id, t_ms, sender="USV-3", to=IDS, **body):
    return Transmission(t_ms, sender, to, {"obsId": record_id, "t": t_ms, "observer": sender, **body})


def command(command_id, t_ms, to=IDS, **body):
    return Transmission(t_ms, None, to, {"commandId": command_id, "t": t_ms, **body})


def go(tmp_path, doubles, records=(), commands=(), inputs=MINI, **modules):
    result = run(replace(inputs, records=tuple(records), commands=tuple(commands)),
                 doubles.modules(**modules), tmp_path)
    return result, read(result.replay_path)


def read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_stage_order_is_a_barrier_across_observers(tmp_path):
    d = Doubles()
    go(tmp_path, d)
    stages = ("freeze", "observation", "security", "apply")
    assert d.calls == [(s, who, w) for w in range(MINI.scenario.clock.window_count)
                       for s in stages for who in IDS]
    assert (IDS[0], 0, None) in d.prior_states and (IDS[0], 5, 4) in d.prior_states


def test_replay_is_ordered_and_marked_test_only(tmp_path):
    d = Doubles()
    result, events = go(tmp_path, d, commands=[command("c1", 1000)])
    assert result.status == INCOMPLETE and result.replay_path.name == "replay.INCOMPLETE.jsonl"
    assert [e["seq"] for e in events] == list(range(len(events)))
    assert all(a["t"] <= b["t"] for a, b in zip(events, events[1:]))
    assert events[-1]["type"] == "RunEnd" and events[-1]["t"] == 65_000
    assert Counter(e["type"] for e in events)["PlatformSample"] == 3 * 61
    (seen, files, metadata), = d.audit_calls
    assert list(seen) == events and metadata["status"] == INCOMPLETE
    assert files == (MINI_DIR / "scenario.json",)


def test_t06_lost_push_is_repaired_by_pull_after_the_heal(tmp_path):
    """Bağlantı 20-40 s arası kopuk: 25. saniyedeki kayıt ancak birleşmeden sonra ulaşır."""
    d = Doubles()
    _, events = go(tmp_path, d, [record("before", 1000), record("during", 25_000)])
    assert ("USV-3", "during") in d.ingested  # üretici kendi kaydını hemen görür
    assert ("UAV-1", "before") in d.ingested and ("UAV-1", "during") not in d.ingested
    assert ("UAV-1", ("during",)) in d.reconciled
    assert ("UAV-1", "USV-3") in d.peers and ("USV-3", "UAV-1") in d.peers  # eş kimliği geçirilir
    pull = next(e for e in events if e["type"] == "PullDone" and e["observer"] == "UAV-1")
    assert pull["subject"] == "USV-3"
    assert pull["t"] == 45_000  # özet 40.000 ms'de çıkar, 40.040'ta varır, o pencere 45.000'de kapanır
    # Her yön için tek pull: A'daki iki araç ile USV-3 arasında. Eksik yoksa ikincisi yapılmaz.
    assert Counter(e["observer"] for e in events if e["type"] == "PullDone") == {
        "UAV-1": 1, "USV-1": 1, "USV-3": 2}
    # Geç kayıt eski pencereyi yeniden değerlendirir ve sonraki durumun temeli olur.
    assert ("UAV-1", (5,), 8) in d.reassessed
    assert ("UAV-1", 8, "corrected") in d.prior_states
    assert all(d.store[who].keys() == {"before", "during"} for who in IDS)


def test_records_are_delivered_only_to_the_named_recipients(tmp_path):
    d = Doubles()
    go(tmp_path, d, [record("x", 1000, to=("UAV-1",))])
    assert d.ingested == [("UAV-1", "x")]


# --- Kesinti, bekleyen kayıt ve alıcı kapsamı ---------------------------------

BRIDGES = (("UAV-1", "USV-3"), ("USV-1", "USV-3"))


def mini_with(*events):
    """Mini senaryo, (zaman, açık mı, bağlantılar) listesindeki kesintilerle."""
    return replace(MINI, scenario=replace(MINI.scenario, link_events=tuple(
        LinkEvent(t, up, links) for t, up, links in events)))


def holders(doubles):
    return {who for who, records in doubles.store.items() if records}


def first_seen(doubles, who, record_id):
    """Kaydın bu gözlemcinin Freeze görünümüne girdiği ilk pencere; hiç girmediyse None."""
    return min((w for (i, w), seen in doubles.views.items() if i == who and record_id in seen),
               default=None)


@pytest.mark.parametrize("sent, heal, window", [
    (25_000, 40_000, 8),  # özet 40.000'de çıkar, 40.040'ta varır, pencere 8'e girer
    (25_000, 41_000, 8),  # 41.040'ta varır, 45.000'de değerlendirilir
    (39_999, 40_000, 8),  # kesintinin son anında gönderilen
    (41_000, 42_000, 8),  # aynı pencere içinde teslim, geçmiş düzeltmesi yok
    (25_000, 44_959, 8),  # 44.999'da varır
    (25_000, 44_960, 9),  # tam Freeze anında varır
    (25_000, 61_000, 12),  # son pencere
    (25_000, 64_959, 12),  # koşu sonundan 1 ms önce varır
])
def test_a_record_for_an_unreachable_recipient_is_held_until_the_heal(tmp_path, sent, heal, window):
    d = Doubles()
    inputs = mini_with((20_000, False, BRIDGES), (heal, True, BRIDGES))
    _, events = go(tmp_path, d, [record("r", sent, to=("UAV-1",))], inputs=inputs)
    assert first_seen(d, "UAV-1", "r") == window
    assert d.ingested == []  # geç kayıt push olarak değil uzlaştırmayla girer
    # Gönderici kaydı bekletir ama kendi kanıtı saymaz; birleşmeden sonra yalnız pull ile alabilir.
    assert "UAV-1" in holders(d) and holders(d) - {"UAV-1"} <= pulled(d, "r")
    late = sent // 5000 < window
    corrections = [e["t"] for e in events if e["type"] == "HistoryCorrection" and e["observer"] == "UAV-1"]
    assert corrections == ([(window + 1) * 5000] if late else [])
    assert [r for r in d.reassessed if r[0] == "UAV-1"] == ([("UAV-1", (sent // 5000,), window)] if late else [])
    assert events[-1]["type"] == "RunEnd" and events[-1]["t"] == 65_000


def test_short_reconnection_delivers_held_record_before_next_freeze(tmp_path):
    d = Doubles()
    inputs = mini_with((20_000, False, BRIDGES), (41_000, True, BRIDGES), (44_000, False, BRIDGES))
    sent = [record("held", 25_000, to=("UAV-1",)), record("new", 42_000, to=("UAV-1",))]
    go(tmp_path, d, sent, inputs=inputs)
    assert first_seen(d, "UAV-1", "held") == first_seen(d, "UAV-1", "new") == 8
    assert d.reassessed == [("UAV-1", (5,), 8)]
    assert holders(d) == {"UAV-1"}


def test_multiple_reconnections_inside_one_window_preserve_send_times(tmp_path):
    d = Doubles()
    inputs = mini_with((20_000, False, BRIDGES), (41_000, True, BRIDGES),
                       (42_000, False, BRIDGES), (44_970, True, BRIDGES))
    _, events = go(tmp_path, d, [record("early", 25_000, to=("UAV-1",)),
                                 record("later", 43_000, to=("UAV-1",))], inputs=inputs)
    assert first_seen(d, "UAV-1", "early") == 8
    assert first_seen(d, "UAV-1", "later") == 9
    assert [(e["t"], e["observer"], e["payload"]["windows"]) for e in events
            if e["type"] == "HistoryCorrection" and e["observer"] == "UAV-1"] == [
        (45_000, "UAV-1", [5]), (50_000, "UAV-1", [8])]


def test_first_window_reconnection_does_not_need_an_earlier_freeze(tmp_path):
    d = Doubles()
    inputs = mini_with((0, False, BRIDGES), (2000, True, BRIDGES), (3000, False, BRIDGES))
    go(tmp_path, d, [record("r", 1000, to=("UAV-1",))], inputs=inputs)
    assert first_seen(d, "UAV-1", "r") == 0
    assert holders(d) == {"UAV-1"} and not d.reassessed


@pytest.mark.parametrize("sent, cut, joined, window", [
    (40_500, 41_000, 42_000, 9),  # UAV-1 kaydı 40.540'ta alır; son Freeze görünümünde yoktur
    (44_970, 44_980, 44_990, 10),  # kayıt birleşmede hâlâ yolda, UAV-1'e Freeze'den sonra varır
])
def test_a_peer_passes_on_a_record_it_got_after_its_last_freeze(tmp_path, sent, cut, joined, window):
    """Gönderen kopar ve dönmez; kaydı alan eş, aynı pencerede ulaştığı alıcıya aktarır."""
    ab, ac, bc = ("UAV-1", "USV-1"), ("UAV-1", "USV-3"), ("USV-1", "USV-3")
    inputs = mini_with((10_000, False, (ab, bc)), (cut, False, (ac,)), (joined, True, (ab,)))
    d = Doubles()
    go(tmp_path, d, [record("x", sent)], inputs=inputs)
    assert first_seen(d, "USV-1", "x") == window
    assert Counter(name for who, names in d.reconciled if who == "USV-1" for name in names) == {"x": 1}


def test_a_record_still_in_flight_is_not_requested_again(tmp_path):
    """44.980'de gönderilen kayıt 45.000 Freeze'inde hâlâ yoldadır; eksik sayılmaz."""
    d = Doubles()
    _, events = go(tmp_path, d, [record("x", 44_980)])
    assert {who for who, _ in d.ingested} == set(IDS)
    assert Counter(e["observer"] for e in events if e["type"] == "PullDone") == {
        "UAV-1": 1, "USV-1": 1, "USV-3": 2}


def test_peers_that_stay_connected_share_every_in_scope_record(tmp_path):
    """Sabit tohumlu 60 senaryo: bir gönderen kalıcı olarak kopar, kalan iki araç sonra birleşir."""
    links = MINI.scenario.links
    for seed in range(60):
        rng = random.Random(seed)
        gone = rng.choice(IDS)
        events = [(t, rng.random() < 0.5, tuple(rng.sample(links, rng.randint(1, 2))))
                  for t in sorted(rng.sample(range(1, 20_000), 6))]
        events += [(rng.randrange(20_000, 22_000), False, tuple(k for k in links if gone in k)),
                   (rng.randrange(22_000, 25_000), True, tuple(k for k in links if gone not in k))]
        sent = [record(f"r{n}", rng.randrange(22_000), rng.choice(IDS), rng.choice([IDS, IDS[:2], IDS[1:]]))
                for n in range(20)]
        d = Doubles()
        go(tmp_path / str(seed), d, sent, inputs=mini_with(*events))
        pair = set(IDS) - {gone}
        for item in sent:
            name = item.body["obsId"]
            have = {who for who in pair if name in d.store.get(who, {})}
            assert not have or pair & set(item.recipients) <= have, (seed, name)
            assert have - set(item.recipients) <= pulled(d, name), (seed, name)


@pytest.mark.parametrize("heal", [64_960, 64_961, 65_000])
def test_reconnection_cannot_deliver_at_or_after_run_end(tmp_path, heal):
    d = Doubles()
    inputs = mini_with((20_000, False, BRIDGES), (heal, True, BRIDGES))
    go(tmp_path, d, [record("r", 25_000, to=("UAV-1",))], inputs=inputs)
    assert not holders(d) and not d.eligible and not d.reassessed


def test_a_held_record_is_never_delivered_while_the_link_stays_down(tmp_path):
    d = Doubles()
    go(tmp_path, d, [record("r", 25_000, to=("UAV-1",))], inputs=mini_with((20_000, False, BRIDGES)))
    assert holders(d) == set() and d.eligible == []


def test_a_heal_does_not_hand_over_records_from_the_future(tmp_path):
    """Gönderimler baştan planlanır; ilk birleşme, ikinci kesintide gönderilecek kaydı taşıyamaz."""
    d = Doubles()
    inputs = mini_with((10_000, False, BRIDGES), (20_000, True, BRIDGES),
                       (30_000, False, BRIDGES), (40_000, True, BRIDGES))
    go(tmp_path, d, [record("second", 35_000, to=("UAV-1",)), record("first", 12_000, to=("UAV-1",))],
       inputs=inputs)
    assert (first_seen(d, "UAV-1", "first"), first_seen(d, "UAV-1", "second")) == (4, 8)


def test_a_held_record_with_a_bad_signature_is_reported_as_rejected(tmp_path):
    d = Doubles()
    _, events = go(tmp_path, d, [record("forged", 25_000, to=("UAV-1",), bad=True)])
    rejected = [(e["t"], e["observer"]) for e in events if e["type"] == "RecordRejected"]
    assert rejected == [(45_000, "UAV-1")] and holders(d) == set()


def pulled(doubles, name):
    """Kaydı uzlaştırmayla (pull) alan gözlemciler."""
    return {who for who, names in doubles.reconciled if name in names}


@pytest.mark.parametrize("sent", [1000, 25_000, 50_000])  # kesintiden önce, kesintide, sonra
@pytest.mark.parametrize("names", [
    ["USV-3"], ["UAV-1"], ["A"], ["B"], ["UAV-1", "USV-3"], ["A", "USV-3"], ["ALL"]])
def test_recipients_are_the_push_targets_and_merges_spread_the_rest(tmp_path, names, sent):
    """Sözleşme v0.3: recipients ilk dağıtım hedefidir. Birleşmede eş, deposundaki her kaydı sunar."""
    scope = set(MINI.scenario.expand(names, "test"))
    d = Doubles()
    go(tmp_path, d, [record("r", sent, to=tuple(sorted(scope)))])
    assert {who for who, name in d.ingested if name == "r"} <= scope  # push yalnız hedeflere
    assert scope <= holders(d)  # hiçbir hedef kaybedilmez
    assert holders(d) - scope <= pulled(d, "r")  # hedef dışındakiler yalnız birleşmede alır
    if "USV-3" in scope and sent < 40_000:  # USV-3'ün deposundaki kayıt 40 s'deki birleşmede A'ya yayılır
        assert holders(d) == set(IDS)


def test_scope_from_the_input_files_and_the_default(tmp_path):
    data = write_inputs(tmp_path, observations=json.dumps([
        {"obsId": "default", "observer": "USV-3", "t": 25_000},
        {"obsId": "own", "observer": "USV-3", "t": 25_000, "recipients": ["USV-3"]},
        {"obsId": "group", "observer": "USV-3", "t": 25_000, "recipients": ["A"]},
        {"obsId": "all", "observer": "USV-3", "t": 25_000, "recipients": ["ALL"]}]))
    inputs = load_inputs(data)
    d = Doubles()
    go(tmp_path / "out", d, inputs.records, inputs=inputs)
    pushed = {(who, name) for who, name in d.ingested}
    assert pushed == {("USV-3", "default"), ("USV-3", "own"), ("USV-3", "all")}  # A'ya yol yok
    # 40 s'deki birleşmede iki yön de eşin deposundaki her kaydı alır.
    assert {who: set(records) for who, records in d.store.items()} == {
        who: {"default", "own", "group", "all"} for who in IDS}


def test_push_targets_belong_to_the_content_not_to_the_record_id(tmp_path):
    """Aynı kimlikli iki çelişkili kayıt (F3): push'ta her içerik yalnız kendi hedeflerine gider."""
    class Pushes(Doubles):
        def ingest(self, who, batch):
            self.pushed = getattr(self, "pushed", set()) | {(who, r["value"]) for r, _ in batch}
            return super().ingest(who, batch)

    d = Pushes()
    go(tmp_path, d, [record("x", 1000, to=("USV-3", "UAV-1"), value="D"),
                     record("x", 1000, to=("USV-3",), value="N")])
    assert d.pushed == {("USV-3", "D"), ("UAV-1", "D"), ("USV-3", "N")}


def test_a_stored_record_that_was_never_sent_stops_the_run(tmp_path):
    """Kapsamı bilinmeyen kayıt sessizce yayılmaz ya da atlanmaz."""
    d = Doubles()
    d.store["USV-3"] = {"stranger": ({"obsId": "stranger", "t": 0}, None)}
    with pytest.raises(ValueError, match="girdide yok"):
        go(tmp_path, d)


def test_repeated_merges_have_no_second_effect(tmp_path):
    d = Doubles()
    cuts = [(t, up, BRIDGES) for t, up in ((20_000, False), (30_000, True), (35_000, False),
                                           (40_000, True), (45_000, False), (50_000, True))]
    go(tmp_path, d, [record("held", 25_000, to=("UAV-1",)), record("all", 26_000)],
       inputs=mini_with(*cuts))
    gained = Counter((who, name) for who, names in d.reconciled for name in names)
    # "held" önce bekleme kuyruğundan UAV-1'e, sonraki birleşmelerde eşlerin deposundan USV-3'e
    # ve USV-1'e geçer (sözleşme v0.3). Her kayıt her gözlemciye bir kez girer.
    assert gained == {("UAV-1", "held"): 1, ("UAV-1", "all"): 1, ("USV-1", "all"): 1,
                      ("USV-3", "held"): 1, ("USV-1", "held"): 1}
    assert [(who, windows) for who, windows, _ in d.reassessed] == [
        ("UAV-1", (5,)), ("USV-1", (5,)), ("USV-3", (5,)), ("USV-1", (5,))]


def test_random_partitions_lose_nothing_and_push_only_to_recipients(tmp_path):
    """Sabit tohumlu 60 senaryo: son birleşmeden sonra her hedef kaydı tutar; hedef dışındaki
    gözlemci kaydı yalnız uzlaştırmayla alır (sözleşme v0.3)."""
    links = MINI.scenario.links
    subsets = [tuple(i for n, i in enumerate(IDS) if mask >> n & 1) for mask in range(1, 8)]
    for seed in range(60):
        rng = random.Random(seed)
        events = [(t, rng.random() < 0.5, tuple(rng.sample(links, rng.randint(1, 3))))
                  for t in sorted(rng.sample(range(1, 50_000), 8))]
        sent = [record(f"r{n}", rng.randrange(50_000), rng.choice(IDS), rng.choice(subsets))
                for n in range(12)]
        d = Doubles()
        go(tmp_path / str(seed), d, sent, inputs=mini_with(*events, (50_000, True, links)))
        for item in sent:
            name = item.body["obsId"]
            have = {who for who, store in d.store.items() if name in store}
            assert set(item.recipients) <= have, seed
            assert have - set(item.recipients) <= pulled(d, name), seed
            assert {who for who, pushed in d.ingested if pushed == name} <= set(item.recipients), seed
            assert all(first_seen(d, who, name) >= item.t_ms // 5000 for who in item.recipients), seed
        gained = Counter((who, name) for who, names in d.reconciled for name in names)
        assert not gained or max(gained.values()) == 1, seed


def test_commands_verified_then_passed_once_per_recipient(tmp_path):
    d = Doubles()
    _, events = go(tmp_path, d, commands=[command("ok", 4700, to=("USV-1", "UAV-1")),
                                          command("forged", 4700, to=("USV-1",), bad=True)])
    # 4700 + 270 = 4970 (pencere 0); UAV-1 bir hop uzakta, 5010 (pencere 1)
    assert d.commands == [("USV-1", 0, "ok", 4970), ("UAV-1", 1, "ok", 5010)]
    types = Counter(e["type"] for e in events)
    assert (types["CommandIssued"], types["CommandDelivered"]) == (2, 3)
    assert (types["CommandVerified"], types["CommandRejected"]) == (2, 1)


def test_t11_command_held_by_satcom_outage_and_undelivered_reported(tmp_path):
    d = Doubles()
    result, _ = go(tmp_path, d, commands=[command("held", 50_000, to=("USV-1",)),
                                          command("late", 64_800, to=("USV-1",))])
    assert d.commands == [("USV-1", 11, "held", 55_270)]
    assert result.undelivered_commands == ("late->USV-1",)


def test_records_that_never_reach_a_push_target_are_listed_in_run_end(tmp_path):
    """Sözleşme v0.3: koşu sonuna kadar hedefine ulaşmayan kayıt RunEnd'de listelenir."""
    d = Doubles()
    inputs = mini_with((20_000, False, BRIDGES))  # köprüler bir daha açılmaz
    result, events = go(tmp_path, d, [record("stuck", 25_000, to=("UAV-1", "USV-3")),
                                      record("late", 64_990, to=("USV-1",), sender="UAV-1"),
                                      record("ok", 1000, to=("UAV-1",)),
                                      record("forged", 1000, to=("UAV-1",), bad=True)], inputs=inputs)
    expected = [{"obs_id": "stuck", "sender": "USV-3", "t": 25_000, "recipient": "UAV-1"},
                {"obs_id": "late", "sender": "UAV-1", "t": 64_990, "recipient": "USV-1"}]
    assert list(result.undelivered_records) == expected  # imzası düşen kayıt ulaşmış sayılır
    assert events[-1]["payload"]["undelivered_records"] == expected


def lsc_request(x, y=-1400, platform="USV-1", speed=10):
    return {"request_id": "r", "platform_id": platform, "speed_cmps": speed * 100,
            "waypoint": {"x_cm": x * 100, "y_cm": y * 100, "z_cm": 0}}


@pytest.mark.parametrize("x, accepted", [(-8600, True), (-9100, False)])
def test_t12_lsc_decides_motion_mission_decides_task(tmp_path, x, accepted):
    d = Doubles(lsc_request=(2, lsc_request(x)))
    _, events = go(tmp_path, d)
    decision, = [e for e in events if e["type"] == "LscDecision"]
    assert decision["payload"]["accepted"] is accepted and decision["t"] == 15_000
    (task_state, result), = d.lsc_results
    assert task_state == "task" and result.accepted is accepted
    track = samples(events, "USV-1")
    if accepted:
        assert (track[-1]["x_cm"], track[-1]["y_cm"]) == (-860_000, -140_000)
    else:  # ret t=15 s: araç o andaki yerinde bekler
        assert len({(p["x_cm"], p["y_cm"]) for p in track[15:]}) == 1
        assert track[14] != track[15]


def samples(events, platform):
    return [e["payload"] for e in events if e["type"] == "PlatformSample" and e["subject"] == platform]


def test_a_vehicle_cannot_request_motion_for_another(tmp_path):
    d = Doubles()
    d.evaluate_mission = lambda context, commands, prior: type("R", (), {
        "state": None, "events": (), "lsc_requests": (lsc_request(-8600, platform="USV-3"),)})
    with pytest.raises(ValueError, match="hedef isteyemez"):
        go(tmp_path, d)


def test_two_runs_are_byte_identical(tmp_path):
    sent = [record("r", 25_000), record("held", 26_000, to=("UAV-1",))]
    for n in "ab":
        go(tmp_path / n, Doubles(), sent, [command("c", 1000)])
    outputs = [{p.name: p.read_bytes() for p in (tmp_path / n).iterdir()} for n in "ab"]
    assert outputs[0] == outputs[1] and "replay.INCOMPLETE.jsonl" in outputs[0]


def test_run_empties_the_evidence_store_before_the_first_window(tmp_path):
    class Resettable(Doubles):
        def reset(self):
            self.calls.append(("reset", None, None))
            self.store.clear()

    d = Resettable()
    d.store["UAV-1"] = {"önceki-run": None}  # aynı süreçteki önceki run'dan kalan kayıt
    go(tmp_path, d)
    assert d.calls[0] == ("reset", None, None) and d.calls.count(("reset", None, None)) == 1
    assert "önceki-run" not in d.views["UAV-1", 0]


def test_failed_run_leaves_no_replay(tmp_path):
    go(tmp_path, Doubles())
    broken = Doubles()

    def write_then_fail(events, input_files, metadata, out_dir):
        (out_dir / "manifest.json").write_text("yarım")
        raise ZeroDivisionError
    broken.write_audit = write_then_fail
    with pytest.raises(ZeroDivisionError):
        go(tmp_path, broken)
    assert not list(tmp_path.iterdir())


def test_stages_after_a_missing_module_are_skipped_not_faked(tmp_path):
    d = Doubles()
    result, _ = go(tmp_path, d, security=None)
    assert {c[0] for c in d.calls} == {"freeze"}
    assert result.missing[0] == "engine.security"


def test_full_network_only_run(tmp_path):
    """19 platformluk geliştirme koşusu: yalnız simülasyon, modül yok."""
    inputs = load_inputs(ROOT / "data", allow_missing=True)
    result = run(replace(inputs, records=(), commands=()), Modules(), tmp_path)
    events = read(result.replay_path)
    types = Counter(e["type"] for e in events)
    assert result.status == INCOMPLETE
    assert types["PlatformSample"] == 19 * 1801
    assert types["SatcomState"] == 3 * 3  # açık, kapalı, açık
    assert events[-1]["t"] == 1_805_000
    down = [(e["t"], e["subject"]) for e in events
            if e["type"] == "LinkChange" and e["payload"]["state"] == "down"]
    assert down == [(840_000, link) for link in
                    ("UAV-4|UAV-9", "USV-2|USV-6", "UAV-8|UAV-9", "USV-5|USV-6")]


@pytest.mark.parametrize("dp4_sent", [True, False])
def test_plan_scenes_on_the_full_scenario(tmp_path, dp4_sent):
    """K2, DP3 ve DP4'ün simülasyon tarafı. LLR, güven ve komutun görev etkisi burada sınanmaz."""
    full = load_inputs(ROOT / "data", allow_missing=True)
    home = next(p for p in full.scenario.platforms if p.platform_id == "USV-7").route[0]
    request = {"request_id": "DP4-return", "platform_id": "USV-7", "speed_cmps": 1000,
               "waypoint": dict(zip(("x_cm", "y_cm", "z_cm"), home))}
    d = Doubles(lsc_after=("DP4", request))
    ids = full.scenario.ids
    group_b = full.scenario.expand(["B"], "DP3")
    commands = [command("DP3", 1_530_000, group_b)]
    if dp4_sent:
        commands.append(command("DP4", 1_620_000, ("USV-7",)))
    result = run(replace(full, records=(record("c2", 900_000, "USV-6", ids),),
                         commands=tuple(commands)),
                 d.modules(), tmp_path)
    events = read(result.replay_path)

    # K2: 15:00 kaydı önce yalnız C'de; 17:00 birleşmesinden sonraki pencerede A ve B'ye pull ile gelir.
    group_c = {p.platform_id for p in full.scenario.platforms if p.group == "C"}
    assert {who for who, _ in d.ingested} == group_c
    gained = {who for who, added in d.reconciled if added}
    assert gained == set(ids) - group_c
    assert {e["t"] for e in events if e["type"] == "HistoryCorrection"} == {1_025_000}

    # DP3: kesinti bitince çıkar, 270 ms sonra gateway'e varır, 26:05 Freeze'inde görev modülüne iletilir.
    dp3 = [e for e in events if e["type"] == "CommandDelivered" and e["subject"] == "DP3"]
    assert {e["payload"]["sent_ms"] for e in dp3} == {1_562_500}
    assert group_b == ("UAV-5", "UAV-6", "UAV-7", "UAV-8", "USV-3", "USV-4", "USV-5")
    assert {e["observer"]: e["t"] for e in dp3} == {
        who: 1_562_770 if who == "USV-3" else 1_562_810 for who in group_b}
    assert [(who, w) for who, w, name, _ in d.commands if name == "DP3"] == [(who, 312) for who in group_b]

    # DP4: 27:05'ten 27:35'e kadar ret ve yerinde bekleme, 27:40'ta kabul ve eve dönüş.
    # Dönüş isteğini sahte görev modülü, DP4 kendisine ulaşınca üretir.
    decisions = [(e["t"], e["payload"]["accepted"], e["payload"]["reasons"])
                 for e in events if e["type"] == "LscDecision"]
    if not dp4_sent:
        assert decisions == []
        return
    assert ("USV-7", 324, "DP4", 1_620_310) in d.commands
    assert decisions == [(t, False, ["NO_GO_ZONE"]) for t in range(1_625_000, 1_660_000, 5000)] \
        + [(1_660_000, True, [])]
    where = [(p["x_cm"], p["y_cm"]) for p in samples(events, "USV-7")]
    assert len(set(where[1625:1661])) == 1 and where[1624] != where[1625] and where[1661] != where[1660]
    assert where[-1][1] < where[1660][1]  # eve doğru (güneye) gidiyor


# --- Girdiler, modül bulma, CLI ----------------------------------------------

def write_inputs(tmp_path, **files):
    contents = {"scenario": (MINI_DIR / "scenario.json").read_text(encoding="utf-8"),
                "observations": '[]', "adversary": '[]',
                "operator_cards": '[]', "policy": "{}", **files}
    for name, text in contents.items():
        (tmp_path / f"{name}.json").write_text(text, encoding="utf-8")
    return tmp_path


def test_inputs_expand_recipients_and_sender(tmp_path):
    data = write_inputs(
        tmp_path,
        observations='[{"obsId": "o", "observer": "USV-3", "t": 1}]',
        adversary='[{"obsId": "f", "observer": "USV-3", "sender": "UAV-1", "t": 2,'
                  ' "recipients": ["USV-1"]}]',
        operator_cards='[{"commandId": "c", "t": 3, "recipients": ["A"]}]')
    inputs = load_inputs(data)
    assert [(t.t_ms, t.sender, t.recipients) for t in (*inputs.records, *inputs.commands)] == [
        (1, "USV-3", IDS), (2, "UAV-1", ("USV-1",)), (3, None, ("UAV-1", "USV-1"))]
    assert inputs.missing == () and len(inputs.files) == 5


@pytest.mark.parametrize("files", [
    {"observations": "{"}, {"observations": "{}"}, {"policy": "[]"}, {"policy": '{"a": NaN}'},
    {"policy": '{"a": 1, "a": 2}'},
    {"observations": '[{"obsId": "o", "observer": "UAV-99", "t": 1}]'},
    {"observations": '[{"obsId": "o", "observer": "USV-3", "t": 1.5}]'},
    {"operator_cards": '[{"commandId": "c", "t": 1}]'},
    {"operator_cards": '[{"commandId": "c", "t": 65000, "recipients": ["ALL"]}]'},
])
def test_bad_input_fails_even_in_development_mode(tmp_path, files):
    with pytest.raises(InputError):
        load_inputs(write_inputs(tmp_path, **files), allow_missing=True)


def test_missing_packages_stop_a_real_run(tmp_path, monkeypatch, capsys):
    def absent(name):
        raise ModuleNotFoundError(name=name)
    monkeypatch.setattr("engine.sim.ports.importlib.import_module", absent)
    with pytest.raises(MissingModuleError, match="engine.crypto"):
        load_modules(tmp_path)
    data, out = write_inputs(tmp_path), tmp_path / "out"
    assert main(["run", "--data", str(data), "--out", str(out)]) == 2
    assert not out.exists()
    assert main(["run", "--data", str(data), "--out", str(out), "--allow-incomplete"]) == 0
    assert {p.name for p in out.iterdir()} == {"replay.INCOMPLETE.jsonl", MARKER_NAME}


def test_a_broken_dependency_is_not_reported_as_a_missing_package(tmp_path, monkeypatch):
    def broken(name):
        raise ModuleNotFoundError("No module named 'oqs'", name="oqs")
    monkeypatch.setattr("engine.sim.ports.importlib.import_module", broken)
    with pytest.raises(ModuleNotFoundError, match="oqs"):
        load_modules(tmp_path, allow_missing=True)


def test_engine_does_not_import_test_code():
    for path in (ROOT / "engine" / "sim").glob("*.py"):
        assert "doubles" not in path.read_text(encoding="utf-8")


def test_setup_error_during_a_run_is_shown_as_an_error_line(tmp_path, monkeypatch, capsys):
    """Ör. imzalandıktan sonra değişen girdi: CLI traceback yerine HATA satırı ve 2 döner."""
    def stop(*args, **kwargs):
        raise SetupError("OBS-0001: imza bulunamadı")
    monkeypatch.setattr("engine.__main__.load_modules", lambda keys, allow_missing: Modules())
    monkeypatch.setattr("engine.__main__.run", stop)
    data, out = write_inputs(tmp_path), tmp_path / "out"
    assert main(["run", "--data", str(data), "--out", str(out)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("HATA: OBS-0001: imza bulunamadı") and "Traceback" not in err


def test_unreadable_input_is_reported_as_an_input_error(tmp_path, capsys):
    """Okuma hatası (OSError alt türleri) HATA satırı olur; Windows'ta da Linux'ta da."""
    data = tmp_path / "data"
    (data / "scenario.json").mkdir(parents=True)  # dosya yerine klasör
    with pytest.raises(InputError, match="okunamadı"):
        load_inputs(data)
    note = tmp_path / "notlar.txt"
    note.write_text("kullanıcı", encoding="utf-8")
    with pytest.raises(InputError, match="girdi dosyası yok"):  # Linux'ta NotADirectoryError
        load_inputs(note / "yok")
    for folder in (data, note / "yok"):
        assert main(["run", "--data", str(folder), "--out", str(tmp_path / "out")]) == 2
        assert capsys.readouterr().err.startswith("HATA:")


def test_an_unloadable_dependency_is_shown_as_an_error_line(tmp_path, monkeypatch, capsys):
    def no_liboqs(keys, allow_missing):
        raise ImportError("liboqs yüklenemedi (No oqs shared libraries found); bkz. README", name="oqs")
    monkeypatch.setattr("engine.__main__.load_modules", no_liboqs)
    data, out = write_inputs(tmp_path), tmp_path / "out"
    assert main(["run", "--data", str(data), "--out", str(out)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("HATA: bağımlılık yüklenemedi: liboqs") and "Traceback" not in err
