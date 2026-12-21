"""Tek kompozisyon kökü: pencereleri yürütür, modülleri sabit sırayla çağırır.

Aşama sırası RSD-EVD-05d: freeze -> observation -> security -> apply. Her aşama
bütün gözlemciler için bitmeden sonraki başlamaz; her gözlemci kendi yerel
görünümüyle değerlendirilir.
"""
from __future__ import annotations

import json
from collections import defaultdict
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from .inputs import RunInputs
from .lsc import LscContext, evaluate_lsc
from .mobility import Mobility
from .network import Network
from .outputs import COMPLETE, INCOMPLETE, PARTIAL_NAME, REPLAY_NAME, prepare_outputs, publish_outputs
from .ports import CHAIN, Modules
from .replay_writer import ReplayWriter
from .scheduler import DeliveryQueue


@dataclass(frozen=True)
class DeliveredCommand:
    card: Any
    delivered_ms: int
    gateway: str


@dataclass(frozen=True)
class MissionContext:
    """evaluate_mission'a verilen yerel, salt okunur bağlam."""

    observer: str
    group: str
    window: int
    now_ms: int
    position_cm: tuple[int, int, int]
    home_cm: tuple[int, int, int]  # rotanın ilk noktası
    observation: Any
    security: Any


@dataclass(frozen=True)
class HistoryEntry:
    """Bir gözlemcinin değerlendirme geçmişi; kayıt silinmez, düzeltme sona eklenir."""

    window: int
    observation: Any = None
    security: Any = None
    correction: Any = None


@dataclass(frozen=True)
class RunResult:
    run_id: str
    status: str
    replay_path: Path
    event_count: int
    missing: tuple[str, ...]
    undelivered_commands: tuple[str, ...]
    audit: Any
    undelivered_records: tuple[dict[str, Any], ...] = ()


def run(inputs: RunInputs, modules: Modules, out_dir: Path, run_id: str | None = None) -> RunResult:
    out_dir = Path(out_dir)
    # Kanıt deposu süreç içinde tutulur: aynı süreçteki önceki run'ın kayıtları bu run'a karışmamalı.
    reset = getattr(modules.evidence, "reset", None)
    if callable(reset):
        reset()
    prepare_outputs(out_dir)
    with TemporaryDirectory(dir=out_dir, prefix=".tulpar-run-") as temp:
        stage = Path(temp)
        partial = stage / PARTIAL_NAME
        with closing(ReplayWriter(partial)) as writer:
            engine = _Run(inputs, modules, writer, run_id or inputs.scenario.scenario_id)
            engine.execute()
        name = REPLAY_NAME[engine.status]
        partial.rename(stage / name)
        audit = None
        if modules.audit is not None:
            metadata = {"run_id": engine.run_id, "scenario_id": inputs.scenario.scenario_id,
                        "status": engine.status, "missing": list(engine.missing)}
            audit = modules.audit.write_audit(tuple(writer.events), inputs.files, metadata, stage)
        publish_outputs(stage, out_dir, name)
    return RunResult(engine.run_id, engine.status, out_dir / name, len(writer.events), engine.missing,
                     engine.undelivered, audit, engine.undelivered_records)


class _Run:
    def __init__(self, inputs: RunInputs, modules: Modules, writer: ReplayWriter, run_id: str) -> None:
        self.inputs, self.modules, self.writer, self.run_id = inputs, modules, writer, run_id
        self.scenario = inputs.scenario
        self.ids = self.scenario.ids
        self.group = {p.platform_id: p.group for p in self.scenario.platforms}
        self.home = {p.platform_id: p.route[0] for p in self.scenario.platforms}
        self.network = Network(self.scenario)
        self.mobility = Mobility(self.scenario)

        # Zincirin eksiksiz başlangıç kısmı çalışır; eksik aşama taklit edilmez, atlanır.
        self.active: set[str] = set()
        for name in CHAIN:
            if getattr(modules, name) is None:
                break
            self.active.add(name)
        absent = [f"engine.{n}" for n in (*CHAIN, "audit") if getattr(modules, n) is None]
        self.missing = tuple(modules.missing or absent) + inputs.missing
        self.status = COMPLETE if modules.real and not self.missing else INCOMPLETE

        self.records = DeliveryQueue()  # (gözlemci, kayıt)
        self.commands = DeliveryQueue()  # (gözlemci, DeliveredCommand)
        self.pulls = DeliveryQueue()  # (gözlemci, (eşin özeti, eşin verdiği kayıtlar))
        self.held = defaultdict(DeliveryQueue)  # (alıcı, gönderen) -> yol bekleyen kayıtlar
        self.scope: dict[str, set[str]] = {}  # kayıt içeriği -> ilk dağıtım hedefleri (push)
        self.sent_ms: dict[str, int] = {}  # kayıt içeriği -> gönderim zamanı
        self.timeline = DeliveryQueue()  # simülasyon olayları
        self.snapshots: dict[str, Any] = {}  # son tamamlanan Freeze'in yerel görünümleri
        self.contents: dict[str, dict[str, Any]] = {}  # aynı görünümlerin içerik -> kayıt tablosu
        self.rejoined = DeliveryQueue()  # (birleşme anı, eş, gözlemci), ikinci karşılaştırma için
        self.obs_state = dict.fromkeys(self.ids)
        self.sec_state = dict.fromkeys(self.ids)
        self.task_state = dict.fromkeys(self.ids)
        self.history: dict[str, list[HistoryEntry]] = {i: [] for i in self.ids}
        self.undelivered: tuple[str, ...] = ()
        self.delivered: set[tuple[str, str]] = set()  # (alıcı, kayıt içeriği): bir Freeze'e ulaşan
        self.undelivered_records: tuple[dict[str, Any], ...] = ()

    # --- hazırlık -----------------------------------------------------------

    def _draft(self, t_ms: int, type_: str, subject: str, payload: dict[str, Any],
               observer: str | None = None) -> None:
        self.timeline.push(t_ms, {"type": type_, "observer": observer, "subject": subject,
                                  "payload": payload})

    def _plan(self) -> None:
        """Bilinen bütün iletimleri kuyruğa koyar. Ekleme sırası, eşit zamandaki sıradır."""
        s = self.scenario
        for a, b in s.links:
            self._draft(0, "LinkChange", f"{a}|{b}", {"a": a, "b": b, "state": "up"})
        for event in s.link_events:
            for a, b in event.links:
                self._draft(event.t_ms, "LinkChange", f"{a}|{b}",
                            {"a": a, "b": b, "state": "up" if event.up else "down"})
        for t, gateway, up in self.network.satcom_changes():
            self._draft(t, "SatcomState", gateway, {
                "state": "up" if up else "down", "endpoint": s.satcom_endpoint,
                "one_way_delay_ms": s.satcom_delay_ms,
                "parameter_source": "scenario input, not a measurement"})
        for item in self.inputs.records:
            key = _content(item.body)
            self.scope.setdefault(key, set()).update(item.recipients)
            self.sent_ms[key] = item.t_ms
            for dst in item.recipients:
                delay = self.network.latency(item.sender, dst, item.t_ms)
                if delay is not None:
                    self.records.push(item.t_ms + delay, (dst, item.body))
                else:  # yol yoksa gönderende bekler (plan s. 3), birleşmede pull ile verilir
                    self.held[dst, item.sender].push(item.t_ms, item.body)
        undelivered = []
        for item in self.inputs.commands:
            command_id = item.body["commandId"]
            self._draft(item.t_ms, "CommandIssued", command_id, {
                "command_id": command_id, "recipients": list(item.recipients),
                "source": "scripted_demo"})
            in_time = {d.recipient: d for d in self.network.route_command(item.t_ms, item.recipients)
                       if d.arrival_ms < s.clock.end_ms}
            for dst in item.recipients:
                if dst not in in_time:
                    undelivered.append(f"{command_id}->{dst}")
                    continue
                d = in_time[dst]
                self.commands.push(d.arrival_ms,
                                   (dst, DeliveredCommand(item.body, d.arrival_ms, d.gateway)))
                self._draft(d.arrival_ms, "CommandDelivered", command_id, {
                    "command_id": command_id, "gateway": d.gateway, "issued_ms": item.t_ms,
                    "sent_ms": d.sent_ms}, observer=dst)
        self.undelivered = tuple(undelivered)

    # --- yürütme ------------------------------------------------------------

    def execute(self) -> None:
        self._plan()
        clock = self.scenario.clock
        for window in range(clock.window_count):
            self._emit_world(window)
            now = clock.freeze_ms(window)
            self.mobility.advance_to(now)
            self._evaluate(window, now)
        self.undelivered_records = self._undelivered_records()
        self.writer.emit("sim", clock.end_ms, {"type": "RunEnd", "payload": {
            "run_id": self.run_id, "scenario_id": self.scenario.scenario_id, "status": self.status,
            "missing": list(self.missing), "windows": clock.window_count,
            "undelivered_commands": list(self.undelivered),
            "undelivered_records": list(self.undelivered_records)}})

    def _undelivered_records(self) -> tuple[dict[str, Any], ...]:
        """Koşu bitene kadar ilk dağıtım hedefine (recipients) hiç ulaşmayan kayıtlar (sözleşme v0.3).

        Ulaşmak, push ya da pull ile bir Freeze'e girmektir; imzası düşen kayıt ulaşmış sayılır.
        """
        missing = [{"obs_id": item.body["obsId"], "sender": item.sender, "t": item.t_ms, "recipient": dst}
                   for item in self.inputs.records for dst in item.recipients
                   if (dst, _content(item.body)) not in self.delivered]
        return tuple(sorted(missing, key=lambda m: (m["t"], m["obs_id"], m["recipient"], m["sender"])))

    def _emit_world(self, window: int) -> None:
        """Pencere içindeki bağlantı, SATCOM, komut ve konum olayları; zaman sırasıyla."""
        s = self.scenario
        start, freeze = s.clock.open_ms(window), s.clock.freeze_ms(window)
        for tick in range(start, freeze, s.sample_period_ms):
            if tick > s.last_sample_ms:
                break
            self._emit_timeline(tick + 1)  # aynı andaki durum değişimi konumdan önce yazılır
            self.mobility.advance_to(tick)
            for pid in self.ids:
                self.writer.emit("sim", tick, {"type": "PlatformSample", "subject": pid,
                                               "payload": self.mobility.sample(pid)})
        self._emit_timeline(freeze)

    def _emit_timeline(self, before_ms: int) -> None:
        for t, draft in self.timeline.freeze(before_ms):
            self.writer.emit("sim", t, draft)

    def _evaluate(self, window: int, now: int) -> None:
        m, policy = self.modules, self.inputs.policy
        arrived = self._by_observer(self.records.freeze(now))
        for who, records in arrived.items():
            self.delivered.update((who, _content(r)) for r in records)
        if "crypto" not in self.active:
            return

        # 1. Freeze
        if "evidence" in self.active:
            self._schedule_pulls(self.scenario.clock.open_ms(window), now)
        commands = self._by_observer(self.commands.freeze(now))
        pulls = self._by_observer(self.pulls.freeze(now))
        verified_commands: dict[str, list] = {i: [] for i in self.ids}
        for who in self.ids:
            for delivered in commands[who]:
                result = m.crypto.verify_command(delivered.card, m.key_context)
                self._emit("evidence", now, result, who)
                if result.valid:
                    verified_commands[who].append((delivered, result))
        if "evidence" not in self.active:
            return
        late: dict[str, set[int]] = {i: set() for i in self.ids}
        for who in self.ids:
            batch = self._verify(arrived[who])
            for _, result in batch:
                self._emit("evidence", now, result, who)
            deltas = [m.evidence.ingest(who, batch)] if batch else []
            for peer, digest, records in pulls[who]:
                self.delivered.update((who, _content(r)) for r in records)
                pulled = self._verify(records)
                for _, result in pulled:
                    if not result.valid:  # yalnız bekleyen kayıtta olur; depodakiler zaten geçerliydi
                        self._emit("evidence", now, result, who)
                deltas.append(m.evidence.reconcile(who, peer, digest, pulled))
            for delta in deltas:
                self._emit("evidence", now, delta, who)
                late[who].update(w for w in delta.affected_windows if w < window)
        snapshots = {who: m.evidence.snapshot(who, window) for who in self.ids}
        self.snapshots, self.contents = snapshots, {}
        self._schedule_missed(now)
        if "security" not in self.active:
            return

        # 2. Observation: önce geç kanıtın düzeltmesi, sonra bu pencere
        observations, securities = {}, {}
        for who in self.ids:
            if late[who]:
                fix = m.security.reassess(snapshots[who], tuple(sorted(late[who])),
                                          tuple(self.history[who]), policy)
                self._emit("security", now, fix, who)
                self.obs_state[who], self.sec_state[who] = fix.observation_state, fix.security_state
                self.history[who].append(HistoryEntry(window, correction=fix))
            result = m.security.assess_observation(snapshots[who], self.obs_state[who], policy)
            self._emit("security", now, result, who)
            self.obs_state[who], observations[who] = result.state, result

        # 3. Security
        for who in self.ids:
            result = m.security.assess_security(snapshots[who], observations[who],
                                                self.sec_state[who], policy)
            self._emit("security", now, result, who)
            self.sec_state[who], securities[who] = result.state, result
            self.history[who].append(HistoryEntry(window, observations[who], result))
        if "mission" not in self.active:
            return

        # 4. Apply
        positions = self.mobility.positions()
        for who in self.ids:
            context = MissionContext(who, self.group[who], window, now, positions[who], self.home[who],
                                     observations[who], securities[who])
            result = m.mission.evaluate_mission(context, tuple(verified_commands[who]),
                                                self.task_state[who])
            self._emit("mission", now, result, who)
            self.task_state[who] = result.state
            for request in result.lsc_requests:
                self._decide_waypoint(window, now, who, request)

    def _decide_waypoint(self, window: int, now: int, who: str, request: Any) -> None:
        if request["platform_id"] != who:
            raise ValueError(f"{who}, {request['platform_id']} için hedef isteyemez")
        decision = evaluate_lsc(request, LscContext(
            self.scenario, window, now, self.mobility.positions(), self.mobility.destinations(),
            self.mobility.energy_left_cm()))
        self.writer.emit("sim", now, {"type": "LscDecision", "subject": who, "payload": {
            "request_id": decision.request_id, "window": window, "accepted": decision.accepted,
            "reasons": list(decision.reasons), "zones": [asdict(z) for z in decision.zones],
            "from_cm": list(self.mobility.positions()[who]),
            "waypoint_cm": list(decision.waypoint)}}, observer=who)
        if decision.accepted:
            self.mobility.divert(who, decision.waypoint, decision.speed_cmps)
        else:
            self.mobility.hold(who)
        result = self.modules.mission.apply_lsc_result(self.task_state[who], decision)
        if result.lsc_requests:
            raise ValueError("apply_lsc_result aynı pencerede yeni LSC isteği üretemez")
        self._emit("mission", now, result, who)
        self.task_state[who] = result.state

    def _schedule_pulls(self, start: int, freeze: int) -> None:
        """Her birleşmede son donmuş görünüm ve o ana kadar bekleyen kayıtlar gönderilir.

        Sözleşme v0.3: `recipients` yalnız ilk dağıtımın (push) hedefidir. Birleşmede eş, kendi
        deposundaki bütün kayıtları sunar; kanıt kümesi birleşmeyle büyür (RSD-EVD).
        """
        settle = len(self.ids) * self.scenario.hop_latency_ms  # en uzun yolun gecikmesini aşar
        for sent, peer, who, delay in self.network.reconnections(start, freeze):
            if peer not in self.snapshots:
                # İlk pencere kapanmadan birleşme olduysa henüz teslim almamış depoyu oku.
                self.snapshots[peer] = self.modules.evidence.snapshot(peer, 0)
            offer = dict(self._stored(peer))
            for _, record in self.held[who, peer].freeze(sent):
                offer.setdefault(_content(record), record)
            self.pulls.push(sent + delay, (who, (peer, self.snapshots[peer].digest, tuple(offer.values()))))
            self.rejoined.push(sent + settle, (sent, peer, who))

    def _schedule_missed(self, now: int) -> None:
        """Birleşmede yollanan görünüm, eşin son Freeze'den sonra aldıklarını içermez.

        Yoldaki mesajlar vardıktan sonra çift bir kez daha karşılaştırılır; yalnız eksik varsa
        pull yapılır. Birleşmeden sonra gönderilenler zaten doğrudan ya da yeni birleşmede gider.
        """
        latest = {(peer, who): sent for _, (sent, peer, who) in self.rejoined.freeze(now)}
        for (peer, who), joined in latest.items():
            delay = self.network.latency(peer, who, now)
            if delay is None:  # yeniden koptu; sonraki birleşme baştan başlatır
                continue
            missed = tuple(r for key, r in self._stored(peer).items()
                           if self.sent_ms[key] < joined and key not in self._stored(who))
            if missed:
                self.pulls.push(now + delay, (who, (peer, self.snapshots[peer].digest, missed)))

    def _stored(self, who: str) -> dict[str, Any]:
        """Son görünümdeki kayıtlar, içerikleriyle. Kapsamı bilinmeyen kayıt koşuyu durdurur."""
        if who not in self.contents:
            table = {_content(r): r for r, _ in self.snapshots[who].records}
            if unknown := table.keys() - self.scope.keys():
                raise ValueError(f"{who} deposundaki kayıt girdide yok: {min(unknown)}")
            self.contents[who] = table
        return self.contents[who]

    # --- yardımcılar --------------------------------------------------------

    def _verify(self, records: Any) -> list[tuple[Any, Any]]:
        m = self.modules
        return [(record, m.crypto.verify_record(record, m.key_context)) for record in records]

    def _by_observer(self, frozen: list[tuple[int, tuple[str, Any]]]) -> dict[str, list[Any]]:
        out: dict[str, list[Any]] = {i: [] for i in self.ids}
        for _, (who, item) in frozen:
            out[who].append(item)
        return out

    def _emit(self, producer: str, now: int, result: Any, who: str) -> None:
        for draft in result.events:
            self.writer.emit(producer, now, draft, observer=who)


def _content(record: Any) -> str:
    """Kaydı içeriğiyle tanır; kayıt kimliği çelişkili kayıtlarda (F3) aynı olabilir."""
    return json.dumps(dict(record), sort_keys=True, ensure_ascii=False)
