"""Ortak sözleşme testleri (X01 kapsamı).

Paket bağımsız testler her dalda çalışır. Diğer paketlerle uyum testleri, ilgili
paket dalda yoksa atlanır; birleşik dalda gerçek kodla çalışır.
"""
from __future__ import annotations

import dataclasses
import importlib
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from engine.contracts import (
    DRAFT_FIELDS,
    EVENT_PRODUCERS,
    EVENT_TYPES,
    MODULE_FUNCTIONS,
    REPLAY_FIELDS,
    REQUIRED_PAYLOAD,
    ContractError,
    DeliveredCommandLike,
    HistoryEntryLike,
    LscResultLike,
    MissionContextLike,
    SetupError,
    missing_functions,
    protocol_members,
    validate_draft,
    validate_replay_event,
)
from engine.types import (
    CONTRACT_VERSION,
    OPERATORS,
    WINDOW_MS,
    AuditResult,
    EvidenceDelta,
    EvidenceSnapshot,
    VerificationResult,
    window_of,
)

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = ROOT / "schemas"
DATA = ROOT / "data"


def _optional(name):
    try:
        module = importlib.import_module(name)
    except ImportError as exc:
        if (isinstance(exc, ModuleNotFoundError) and exc.name is not None
                and (exc.name == name or name.startswith(exc.name + "."))):
            pytest.skip(f"{name} bu dalda yok")
        if exc.name == "oqs":  # liboqs-python ya da C kütüphanesi yok
            pytest.skip(f"liboqs kullanılamıyor ({exc}); bkz. README")
        raise
    if getattr(module, "__file__", None) is None:  # yalnız __pycache__ kalmış boş klasör
        pytest.skip(f"{name} bu dalda yok (boş klasör)")
    return module


def _schema(name):
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))


def _sample(**payload):
    keys = REQUIRED_PAYLOAD["PlatformSample"]
    return {"type": "PlatformSample", "subject": "UAV-1",
            "payload": {k: 0 for k in keys} | payload}


# --- tipler --------------------------------------------------------------------------------


def test_contract_version_and_window():
    assert CONTRACT_VERSION == "0.3"
    assert WINDOW_MS == 5000
    assert (window_of(0), window_of(4999), window_of(5000), window_of(5001)) == (0, 0, 1, 1)
    for bad in (-1, 1.5, True, "5000"):
        with pytest.raises(ValueError):
            window_of(bad)


def test_verification_result_rules():
    ok = VerificationResult(True, record_id="r1", signers=("UAV-1",))
    assert ok.reason is None and ok.events == ()
    VerificationResult(False, command_id="CMD-1", reason="bad-signature")
    with pytest.raises(TypeError):
        VerificationResult(1, record_id="r1")
    with pytest.raises(ValueError):
        VerificationResult(False, record_id="r1")  # ret nedeni zorunlu
    with pytest.raises(ValueError):
        VerificationResult(True, record_id="r1", reason="x")
    with pytest.raises(ValueError):
        VerificationResult(True, command_id="CMD-1", signers=("OP-1", "OP-1"))
    for missing_id in ({}, {"record_id": ""}, {"record_id": "r1", "command_id": "CMD-1"}):
        with pytest.raises(ValueError):
            VerificationResult(True, **missing_id)  # geçerli sonuç tam olarak bir kimlik taşır
    with pytest.raises(dataclasses.FrozenInstanceError):
        ok.valid = False


def test_owned_results_are_frozen_and_carry_runner_fields():
    check = VerificationResult(True, record_id="r1")
    snap = EvidenceSnapshot("UAV-1", 3, "d", (({"obsId": "o"}, check),))
    delta = EvidenceDelta("UAV-1", ("r1",), (0, 2))
    audit = AuditResult("abc", ("manifest.json", "decision_digest.txt"), 10)
    assert (snap.observer, snap.window, snap.digest, snap.records[0][1].valid) == ("UAV-1", 3, "d", True)
    assert delta.affected_windows == (0, 2) and delta.events == ()
    for value in (snap, delta, audit):
        with pytest.raises(dataclasses.FrozenInstanceError):
            value.events = ()  # type: ignore[misc]


# --- olay tabloları ve şema --------------------------------------------------------------------


def test_event_producers_are_disjoint_and_complete():
    counted = sum(len(v) for v in EVENT_PRODUCERS.values())
    assert counted == len(EVENT_TYPES) == 20
    assert set(REQUIRED_PAYLOAD) == EVENT_TYPES  # v0.3: her türün yükü dondurulmuş


def test_replay_schema_mirrors_contract():
    schema = _schema("replay_event.schema.json")
    assert tuple(schema["required"]) == REPLAY_FIELDS
    assert set(schema["properties"]) == set(REPLAY_FIELDS)
    assert schema["additionalProperties"] is False
    assert schema["properties"]["type"]["enum"] == sorted(EVENT_TYPES)
    frozen = {rule["if"]["properties"]["type"]["const"]:
              tuple(rule["then"]["properties"]["payload"]["required"]) for rule in schema["allOf"]}
    assert frozen == dict(REQUIRED_PAYLOAD)


def test_input_schemas_freeze_only_transport_and_consumer_fields():
    record = _schema("record.schema.json")["$defs"]["record"]
    card = _schema("operator_card.schema.json")["$defs"]["card"]
    assert record["required"] == ["obsId", "t", "observer", "claim", "value"]
    assert card["required"] == ["commandId", "t", "recipients", "signers"]
    assert card["properties"]["signers"]["items"]["enum"] == list(OPERATORS)
    assert record["additionalProperties"] is True and card["additionalProperties"] is True


# --- denetim yardımcıları -----------------------------------------------------------------------


def test_validate_draft_accepts_owned_events():
    validate_draft("sim", _sample())
    validate_draft("evidence", {"type": "RecordRejected", "subject": "UAV-1", "payload": {
        "record_id": "r1", "obs_id": "OBS-1", "reason": "bad-signature"}})
    validate_draft("evidence", {"type": "PullDone", "observer": "UAV-1", "subject": "USV-3", "payload": {
        "offered": 1, "added": 0, "affected_windows": []}})
    validate_draft("security", {"type": "TrustState", "observer": "UAV-1", "subject": "UAV-11", "payload": {
        "window": 90, "old": "Trusted", "new": "Quarantined", "reason": "F3/G3", "proof": None}})
    assert DRAFT_FIELDS == {"type", "observer", "subject", "payload"}


@pytest.mark.parametrize("producer, draft", [
    ("mission", {"type": "RecordAccepted"}),                       # başkasının olayı
    ("sim", _sample() | {"seq": 1}),                               # seq yalnız yazıcıdan
    ("sim", {"subject": "UAV-1"}),                                 # tür yok
    ("evidence", {"type": "PullDone", "payload": []}),             # payload nesne değil
    ("security", {"type": "TrustState", "observer": 7}),           # kimlik metin değil
    ("sim", {"type": "PlatformSample", "payload": {"x_cm": 1}}),   # dondurulmuş alan eksik
    ("security", {"type": "TrustState", "payload": {               # durum adı sözleşmede yok (v0.3)
        "window": 1, "old": "Trusted", "new": "Probation", "reason": "x", "proof": None}}),
    ("evidence", {"type": "DigestMismatch", "subject": None,       # eş kimliği yok (v0.3)
                  "payload": {"local_digest": "a", "peer_digest": "b"}}),
    ("viewer", {"type": "RunEnd"}),                                # bilinmeyen üretici
])
def test_validate_draft_rejects(producer, draft):
    with pytest.raises(ContractError):
        validate_draft(producer, draft)


def test_validate_replay_event():
    line = {"seq": 0, "t": 1000, "observer": None} | _sample()
    validate_replay_event(line)
    for broken in ({**line, "seq": True}, {**line, "t": -1}, {**line, "type": "Unknown"},
                   {k: v for k, v in line.items() if k != "observer"}, {**line, "extra": 1}):
        with pytest.raises(ContractError):
            validate_replay_event(broken)


# --- diğer paketlerle uyum (paket yoksa atlanır) ---------------------------------------------


def test_writer_event_table_matches_contract():
    writer = _optional("engine.sim.replay_writer")
    assert {k: frozenset(v) for k, v in writer.EVENT_TYPES.items()} == dict(EVENT_PRODUCERS)


def test_setup_error_is_a_runtime_error():
    assert issubclass(SetupError, RuntimeError) and not issubclass(SetupError, ContractError)


def test_runner_treats_setup_error_as_missing_module(tmp_path, monkeypatch):
    """Anahtar klasörü yoksa geliştirme run'ı crypto'suz sürer; gerçek run hiç başlamaz."""
    ports = _optional("engine.sim.ports")

    def no_keys(keys_dir):
        raise SetupError(f"{keys_dir}: anahtar yok")

    crypto = SimpleNamespace(load_key_context=no_keys, verify_record=print, verify_command=print)
    monkeypatch.setitem(sys.modules, "engine.crypto", crypto)
    modules = ports.load_modules(tmp_path, allow_missing=True)
    assert modules.crypto is None and modules.key_context is None
    assert any("engine.crypto" in item and "anahtar yok" in item for item in modules.missing)
    with pytest.raises(ports.MissingModuleError, match="anahtar yok"):
        ports.load_modules(tmp_path, allow_missing=False)


def test_runner_port_chain_matches_contract():
    ports = _optional("engine.sim.ports")
    assert dict(ports.CHAIN | ports.AUDIT) == dict(MODULE_FUNCTIONS)


@pytest.mark.parametrize("cls_path, protocol", [
    ("engine.sim.runner:MissionContext", MissionContextLike),
    ("engine.sim.runner:HistoryEntry", HistoryEntryLike),
    ("engine.sim.runner:DeliveredCommand", DeliveredCommandLike),
    ("engine.sim.lsc:LscResult", LscResultLike),
])
def test_sim_classes_carry_contract_fields(cls_path, protocol):
    module, name = cls_path.split(":")
    cls = getattr(_optional(module), name)
    members = protocol_members(protocol)
    assert members and set(members) <= {f.name for f in dataclasses.fields(cls)}


@pytest.mark.parametrize("package", ["crypto", "evidence", "security", "mission", "audit"])
def test_packages_expose_contract_functions(package):
    module = _optional(f"engine.{package}")
    assert missing_functions(module, package) == ()


def test_mission_operators_match_contract():
    commands = _optional("engine.mission.commands")
    assert set(commands.OPERATORS) == set(OPERATORS)


def test_security_results_carry_runner_fields():
    security = _optional("engine.security")
    expected = {"ObservationResult": {"state", "events"}, "SecurityResult": {"state", "events"},
                "CorrectionResult": {"observation_state", "security_state", "events"}}
    for name, fields in expected.items():
        assert fields <= {f.name for f in dataclasses.fields(getattr(security, name))}


@pytest.mark.parametrize("name, keys", [("scenario.json", ("time", "window_ms")),
                                        ("policy.json", ("windowMs",))])
def test_input_window_matches_contract(name, keys):
    path = DATA / name
    if not path.is_file():
        pytest.skip(f"data/{name} bu dalda yok")
    value = json.loads(path.read_text(encoding="utf-8"))
    for key in keys:
        value = value[key]
    assert value == WINDOW_MS


@pytest.mark.parametrize("name, required", [
    ("observations.json", {"obsId": str, "t": int, "observer": str, "claim": str, "value": str}),
    ("adversary.json", {"obsId": str, "t": int, "observer": str, "claim": str, "value": str}),
    ("operator_cards.json", {"commandId": str, "t": int, "recipients": list, "signers": list}),
])
def test_input_files_carry_frozen_fields(name, required):
    path = DATA / name
    if not path.is_file():
        pytest.skip(f"data/{name} bu dalda yok")
    items = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(items, list)
    for n, item in enumerate(items):
        for key, kind in required.items():
            value = item.get(key)
            assert isinstance(value, kind) and not isinstance(value, bool), f"{name}[{n}].{key}"
        assert "recipients" not in item or (isinstance(item["recipients"], list) and item["recipients"])


def test_record_sensor_fields_match_policy():
    """WP01 kaydın profile ve modality alanlarını politikadaki gözlemci profiliyle karşılaştırır;
    uyuşmayan kayıt gerçek run'ı durdurur. Alanlar yazılmazsa politikadaki değerler kullanılır."""
    policy = DATA / "policy.json"
    if not policy.is_file():
        pytest.skip("data/policy.json bu dalda yok")
    profiles = json.loads(policy.read_text(encoding="utf-8"))["profiles"]
    mismatches = []
    for name in ("observations.json", "adversary.json"):
        path = DATA / name
        if not path.is_file():
            continue
        for item in json.loads(path.read_text(encoding="utf-8")):
            where = f"{name} {item.get('obsId')} ({item.get('observer')})"
            if item.get("observer") not in profiles:
                mismatches.append(f"{where}: gözlemci politikada yok")
                continue
            profile, _, modality = profiles[item["observer"]]
            for key, expected in (("profile", profile), ("modality", modality)):
                if key in item and item[key] != expected:
                    mismatches.append(f"{where}: {key} {item[key]!r}, politikada {expected!r}")
    assert not mismatches, f"{len(mismatches)} uyumsuzluk:\n" + "\n".join(mismatches[:12])


def test_real_writer_output_satisfies_replay_contract(tmp_path):
    """WP02'nin gerçek yazıcısıyla modülsüz mini run: her satır şemaya uymalı."""
    _optional("engine.sim.runner")
    from engine.sim.inputs import load_inputs
    from engine.sim.ports import Modules
    from engine.sim.runner import run

    mini = ROOT / "tests" / "sim" / "mini"
    if not (mini / "scenario.json").is_file():
        pytest.skip("WP02 mini senaryosu yok")
    result = run(load_inputs(mini, allow_missing=True), Modules(), tmp_path / "out")
    lines = result.replay_path.read_text(encoding="utf-8").splitlines()
    events = [json.loads(line) for line in lines]
    for event in events:
        validate_replay_event(event)
    assert [e["seq"] for e in events] == list(range(len(events)))
    assert events[-1]["type"] == "RunEnd"


def test_real_writer_covers_command_and_lsc_events(tmp_path):
    """Test karşılıklarıyla görev aşamasına kadar giden mini run: komut ve LSC olayları da şemaya uymalı."""
    _optional("engine.sim.runner")
    from engine.sim.inputs import load_inputs
    from engine.sim.ports import Modules
    from engine.sim.runner import run

    mini = ROOT / "tests" / "sim" / "mini" / "scenario.json"
    if not mini.is_file():
        pytest.skip("WP02 mini senaryosu yok")
    data = tmp_path / "data"
    data.mkdir()
    shutil.copyfile(mini, data / "scenario.json")
    (data / "operator_cards.json").write_text(
        json.dumps([{"commandId": "CMD-1", "t": 10_000, "recipients": ["UAV-1"]}]), encoding="utf-8")

    verified = VerificationResult(True, command_id="CMD-1", events=(
        {"type": "CommandVerified", "subject": "CMD-1", "payload": {"command_id": "CMD-1",
                                                                   "signers": ["OP-1", "OP-2"]}},))
    nothing = SimpleNamespace(state=None, events=())

    def evaluate_mission(context, commands, prior):
        requests = []
        if commands:
            x, y, z = context.home_cm
            requests = [{"request_id": "R-1", "platform_id": context.observer,
                         "waypoint": {"x_cm": x, "y_cm": y, "z_cm": z}, "speed_cmps": 500}]
        return SimpleNamespace(state=prior, lsc_requests=requests, events=())

    modules = Modules(
        crypto=SimpleNamespace(verify_command=lambda card, ctx: verified, verify_record=None),
        evidence=SimpleNamespace(snapshot=lambda o, w: EvidenceSnapshot(o, w, "d", ()),
                                 reconcile=lambda o, p, d, r: EvidenceDelta(o), ingest=None),
        security=SimpleNamespace(assess_observation=lambda s, p, pol: nothing,
                                 assess_security=lambda s, o, p, pol: nothing, reassess=None),
        mission=SimpleNamespace(evaluate_mission=evaluate_mission,
                                apply_lsc_result=lambda state, result: SimpleNamespace(
                                    state=state, lsc_requests=(), events=())))
    result = run(load_inputs(data, allow_missing=True), modules, tmp_path / "out")
    events = [json.loads(line) for line in result.replay_path.read_text(encoding="utf-8").splitlines()]
    for event in events:
        validate_replay_event(event)
    assert {"CommandIssued", "CommandDelivered", "CommandVerified", "LscDecision"} <= {
        e["type"] for e in events}
