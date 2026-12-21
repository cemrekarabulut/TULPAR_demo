"""Runner ile paketler arasındaki çağrı sözleşmesi, v0.3. Demo sahibi: Çağlar (tek sahip).

Buradaki işlev imzaları ve sonuç alanları, `engine/sim/runner.py` (033f1ee) ile
`engine/security` (4b0755e) arasında zaten kullanılan arayüzden alınmıştır; yeni
bir yükümlülük getirmez. Her paket sonuç sınıfını kendi içinde tanımlar; bu
dosyadaki alanları taşıması yeter. Değişiklik, üretici ve tüketicinin aynı PR'da
birlikte güncellemesiyle yapılır (CONTRIBUTING.md). İnsan okunur özet:
docs/contract.md.
"""
from __future__ import annotations

from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Protocol, Sequence, TypedDict

from engine.types import (
    CONTRACT_VERSION,
    AuditResult,
    CommandCard,
    EvidenceDelta,
    EvidenceSnapshot,
    PlatformId,
    Record,
    ReplayEvent,
    VerificationResult,
    WindowId,
)

__all__ = [
    "protocol_members",
    "CONTRACT_VERSION", "DRAFT_FIELDS", "REPLAY_FIELDS", "EVENT_PRODUCERS", "EVENT_TYPES",
    "REQUIRED_PAYLOAD", "PAYLOAD_VALUES", "PEER_SUBJECT", "TRUST_STATES", "CHANNEL_STATES",
    "CLAIM_CLASSES", "MODULE_FUNCTIONS", "ContractError", "SetupError", "validate_draft",
    "validate_replay_event", "missing_functions",
]

DRAFT_FIELDS = frozenset({"type", "observer", "subject", "payload"})
REPLAY_FIELDS = ("seq", "t", "type", "observer", "subject", "payload")

EVENT_PRODUCERS: Mapping[str, frozenset[str]] = MappingProxyType({
    "sim": frozenset({"PlatformSample", "LinkChange", "SatcomState", "CommandIssued",
                      "CommandDelivered", "LscDecision", "RunEnd"}),
    "evidence": frozenset({"RecordAccepted", "RecordRejected", "DigestMismatch", "PullDone",
                           "CommandVerified", "CommandRejected"}),
    "security": frozenset({"LlrUpdate", "ClaimClass", "ChannelState", "TrustState",
                           "HistoryCorrection"}),
    "mission": frozenset({"CommandApplied", "TaskStatus"}),
})
"""Üretici adı -> yazabileceği olay türleri. Bir paket başka paketin olayını yazamaz.

"evidence" WP04'ün iki paketini kapsar: runner engine.crypto'nun RecordRejected,
CommandVerified ve CommandRejected olaylarını da bu adla yazar.
"""

EVENT_TYPES = frozenset().union(*EVENT_PRODUCERS.values())

REQUIRED_PAYLOAD: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "PlatformSample": ("kind", "group", "x_cm", "y_cm", "z_cm", "lat_deg", "lon_deg", "course_deg"),
    "LinkChange": ("a", "b", "state"),
    "SatcomState": ("state", "endpoint", "one_way_delay_ms", "parameter_source"),
    "CommandIssued": ("command_id", "recipients", "source"),
    "CommandDelivered": ("command_id", "gateway", "issued_ms", "sent_ms"),
    "LscDecision": ("request_id", "window", "accepted", "reasons", "zones", "from_cm", "waypoint_cm"),
    "RunEnd": ("run_id", "scenario_id", "status", "missing", "windows", "undelivered_commands",
               "undelivered_records"),
    # v0.3: WP04 (engine.crypto, engine.evidence)
    "RecordAccepted": ("record_id", "obs_id", "window", "via"),
    "RecordRejected": ("record_id", "obs_id", "reason"),
    "DigestMismatch": ("local_digest", "peer_digest"),
    "PullDone": ("offered", "added", "affected_windows"),
    "CommandVerified": ("command_id", "signers"),
    "CommandRejected": ("command_id", "reason", "signers"),
    # v0.3: WP01 (engine.security)
    "LlrUpdate": ("window", "old", "new", "llr", "class", "thresholds", "positive", "negative",
                  "n_positive", "n_negative", "m_positive", "m_negative", "contributions"),
    "ClaimClass": ("window", "old", "new", "llr", "thresholds", "reason"),
    "ChannelState": ("window", "channel", "old", "new", "reason", "evidence"),
    "TrustState": ("window", "old", "new", "reason", "proof"),
    "HistoryCorrection": ("window", "affected_window", "kind", "old", "new", "reason"),
    # v0.3: WP03 (engine.mission)
    "CommandApplied": ("command_id", "recipient", "window", "stage", "action", "delivered_ms"),
    "TaskStatus": ("task_id", "recipient", "window", "previous", "status", "reason", "command_id"),
})
"""Her olay türünün asgari payload alanları (fazlası serbest).

v0.1'de yalnız WP02'nin türleri dondurulmuştu. v0.3 bütün türleri, 19 platformluk gerçek
koşudaki yüklerden dondurur (docs/contract.md, Kararlar 9). Python ve JSON şeması aynıdır.
"""

TRUST_STATES = ("Trusted", "Watch", "Restricted", "Quarantined")
"""Platform güveni. Demoda yalnız Trusted -> Quarantined (F3) üretilir; Probation yok (karar 1)."""
CHANNEL_STATES = ("Normal", "Flagged", "Limited")
"""Kanal durumu. Normal, RSD'deki OK'nin karşılığıdır (karar 1)."""
CLAIM_CLASSES = ("Reported", "Corroborated", "Confirmed", "Refuted", "Contested", "Retracted",
                 "Unknown")
"""İddia sınıfları (engine/security/fusion.py)."""

PAYLOAD_VALUES: Mapping[str, Mapping[str, tuple[str | None, ...]]] = MappingProxyType({
    "TrustState": {"old": TRUST_STATES, "new": TRUST_STATES},
    "ChannelState": {"old": CHANNEL_STATES, "new": CHANNEL_STATES},
    "ClaimClass": {"old": (None, *CLAIM_CLASSES), "new": CLAIM_CLASSES},
    "LlrUpdate": {"class": CLAIM_CLASSES},
    "HistoryCorrection": {"kind": ("claim", "channel", "trust")},
    "RecordAccepted": {"via": ("push", "pull")},
})
"""Değeri sabit bir kümeden gelen payload alanları. Panelin renkleri bu adlara bağlıdır."""

PEER_SUBJECT = frozenset({"DigestMismatch", "PullDone"})
"""`subject` alanı uzlaştırmadaki eşin kimliği olan, null olamayan türler (karar 7)."""

MODULE_FUNCTIONS: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "crypto": ("load_key_context", "verify_record", "verify_command"),
    "evidence": ("ingest", "snapshot", "reconcile"),
    "security": ("assess_observation", "assess_security", "reassess"),
    "mission": ("evaluate_mission", "apply_lsc_result"),
    "audit": ("write_audit",),
})
"""`engine.<paket>` düzeyinde sunulan işlevler (ör. `from engine.crypto import verify_record`)."""


class ContractError(ValueError):
    """Bir olay taslağı veya replay satırı sözleşmeye uymuyor."""


class SetupError(RuntimeError):
    """Paket gerçek run'a hazır değil; ör. anahtar klasörü yok veya bozuk.

    Runner bunu eksik modül gibi ele alır: `--allow-incomplete` ile paket atlanır ve
    eksikler listesine yazılır; aksi halde run başlamaz (MissingModuleError).
    """


# --- Özgür (WP04): crypto, evidence, audit --------------------------------------------


class CryptoModule(Protocol):
    def load_key_context(self, keys_dir: Path) -> Any:
        """keys/ altındaki demo anahtarlarını yükler. Eksik veya bozuk anahtar SetupError verir."""

    def verify_record(self, record: Record, key_context: Any) -> VerificationResult:
        """Kaydın imzasını gerçekten doğrular. `events` yalnız geçersiz kayıtta RecordRejected içerir;
        kabul olayı kaydı depoya ekleyen ingest/reconcile'dan gelir."""

    def verify_command(self, card: CommandCard, key_context: Any) -> VerificationResult:
        """Komut kartını doğrular. `events` her zaman tam olarak bir CommandVerified veya
        CommandRejected içerir."""


class EvidenceModule(Protocol):
    def ingest(self, observer: PlatformId,
               verified_records: Sequence[tuple[Record, VerificationResult]]) -> EvidenceDelta:
        """Gözlemciye doğrudan teslim edilen kayıtlar. Geçersiz sonuçlu kayıt depoya girmez.
        `affected_windows`, eklenen kayıtların kendi zamanının (`t`) penceresidir, varış zamanının değil."""

    def snapshot(self, observer: PlatformId, window: WindowId) -> EvidenceSnapshot:
        """O ana kadar depoya giren kayıtların görünümü. Depoyu değiştirmez; sonraki görünümü sabitlemez."""

    def reconcile(self, observer: PlatformId, peer: PlatformId, peer_digest: str,
                  eligible_records: Sequence[tuple[Record, VerificationResult]]) -> EvidenceDelta:
        """Birleşmede `peer` eşinin sunduğu kayıtlar (v0.3: eşin deposundaki her kayıt). Özetler eşit
        olsa da her kayıt işlenir. DigestMismatch ve PullDone olaylarının `subject` alanı eştir."""


class AuditModule(Protocol):
    def write_audit(self, events: Sequence[ReplayEvent], input_files: Sequence[Path],
                    metadata: Mapping[str, Any], out_dir: Path) -> AuditResult:
        """out_dir'e manifest.json ve decision_digest.txt yazar. Karar özetine run_id, dosya yolu ve
        imza baytları girmez. `metadata`: run_id, scenario_id, status, missing. out_dir run'ın
        geçici klasörüdür; yolu manifest'e yazılmaz. Runner yalnız bu iki dosyayı yayımlar."""


# --- Berra (WP01): security --------------------------------------------------------------


class ObservationResultLike(Protocol):
    @property
    def state(self) -> Any: ...
    @property
    def events(self) -> Sequence[Mapping[str, Any]]: ...


class SecurityResultLike(Protocol):
    @property
    def state(self) -> Any: ...
    @property
    def events(self) -> Sequence[Mapping[str, Any]]: ...


class CorrectionResultLike(Protocol):
    @property
    def observation_state(self) -> Any: ...
    @property
    def security_state(self) -> Any: ...
    @property
    def events(self) -> Sequence[Mapping[str, Any]]: ...


class HistoryEntryLike(Protocol):
    """Runner'ın gözlemci başına tuttuğu geçmiş satırı; düzeltme sona eklenir, eski satır silinmez."""

    @property
    def window(self) -> WindowId: ...
    @property
    def observation(self) -> Any: ...
    @property
    def security(self) -> Any: ...
    @property
    def correction(self) -> Any: ...


class SecurityModule(Protocol):
    def assess_observation(self, snapshot: EvidenceSnapshot, prior_state: Any,
                           policy: Mapping[str, Any]) -> ObservationResultLike:
        """İlk pencerede prior_state None'dır. Kayıt deposuna yazmaz."""

    def assess_security(self, snapshot: EvidenceSnapshot, observation_result: ObservationResultLike,
                        prior_state: Any, policy: Mapping[str, Any]) -> SecurityResultLike: ...

    def reassess(self, snapshot: EvidenceSnapshot, affected_windows: tuple[WindowId, ...],
                 prior_history: tuple[HistoryEntryLike, ...],
                 policy: Mapping[str, Any]) -> CorrectionResultLike:
        """Geç kanıtın etkilediği geçmiş pencereler; eski kararlar silinmez."""


# --- Cemre (WP03): mission ---------------------------------------------------------------


class MissionContextLike(Protocol):
    """evaluate_mission'a verilen yerel, salt okunur bağlam (runner.MissionContext)."""

    @property
    def observer(self) -> PlatformId: ...
    @property
    def group(self) -> str: ...
    @property
    def window(self) -> WindowId: ...
    @property
    def now_ms(self) -> int: ...
    @property
    def position_cm(self) -> tuple[int, int, int]: ...
    @property
    def home_cm(self) -> tuple[int, int, int]: ...
    @property
    def observation(self) -> ObservationResultLike: ...
    @property
    def security(self) -> SecurityResultLike: ...


class DeliveredCommandLike(Protocol):
    @property
    def card(self) -> CommandCard: ...
    @property
    def delivered_ms(self) -> int: ...
    @property
    def gateway(self) -> str: ...


class LscRequest(TypedDict):
    """Görev modülünün istediği hedef nokta. Koordinat ve hız tamsayı (cm, cm/s).

    `platform_id` isteği yapan gözlemcinin kendisidir. Reddedilen isteği runner
    yinelemez; görev modülü sonraki pencerede yeniden ister.
    """

    request_id: str
    platform_id: PlatformId
    waypoint: dict[str, int]  # {"x_cm", "y_cm", "z_cm"}
    speed_cmps: int


class MissionResultLike(Protocol):
    @property
    def state(self) -> Any: ...
    @property
    def lsc_requests(self) -> Sequence[LscRequest]: ...
    @property
    def events(self) -> Sequence[Mapping[str, Any]]: ...


class LscResultLike(Protocol):
    """engine.sim.lsc.LscResult."""

    @property
    def request_id(self) -> str: ...
    @property
    def platform_id(self) -> PlatformId: ...
    @property
    def window(self) -> WindowId: ...
    @property
    def accepted(self) -> bool: ...
    @property
    def reasons(self) -> tuple[str, ...]: ...
    @property
    def zones(self) -> tuple[Any, ...]: ...
    @property
    def waypoint(self) -> tuple[int, int, int]: ...
    @property
    def speed_cmps(self) -> int: ...


class MissionModule(Protocol):
    def evaluate_mission(self, context: MissionContextLike,
                         verified_commands: Sequence[tuple[DeliveredCommandLike, VerificationResult]],
                         prior_task_state: Any) -> MissionResultLike:
        """Yalnız doğrulanmış komutlar gelir; görev modülü doğrulama yapmaz. İlk pencerede
        prior_task_state None'dır. Reddedilen LSC isteğini görev modülü sonraki pencerede yineler."""

    def apply_lsc_result(self, task_state: Any, lsc_result: LscResultLike) -> MissionResultLike:
        """LSC sonucunu görev durumuna uygular; aynı pencerede yeni LSC isteği üretemez."""


# --- Denetim yardımcıları ------------------------------------------------------------------


def validate_draft(producer: str, draft: Mapping[str, Any]) -> None:
    """Bir modülün olay taslağını yazıcının kurallarıyla ve dondurulmuş yük alanlarıyla denetler."""
    if producer not in EVENT_PRODUCERS:
        raise ContractError(f"bilinmeyen üretici {producer!r}")
    if "type" not in draft or not set(draft) <= DRAFT_FIELDS:
        raise ContractError(f"{producer}: geçersiz taslak alanları {sorted(draft)}")
    if draft["type"] not in EVENT_PRODUCERS[producer]:
        raise ContractError(f"{producer} modülü {draft['type']!r} olayını üretemez")
    _check_body(draft["type"], draft.get("observer"), draft.get("subject"), draft.get("payload", {}))


def validate_replay_event(event: Mapping[str, Any]) -> None:
    """replay.jsonl'den okunmuş bir satırı denetler (schemas/replay_event.schema.json)."""
    if tuple(sorted(event)) != tuple(sorted(REPLAY_FIELDS)):
        raise ContractError(f"replay satırı alanları {sorted(event)}, beklenen {list(REPLAY_FIELDS)}")
    for key in ("seq", "t"):
        value = event[key]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ContractError(f"{key} negatif olmayan tamsayı olmalı: {value!r}")
    if event["type"] not in EVENT_TYPES:
        raise ContractError(f"bilinmeyen olay türü {event['type']!r}")
    _check_body(event["type"], event["observer"], event["subject"], event["payload"])


def protocol_members(protocol: type) -> tuple[str, ...]:
    """Bir sonuç Protocol'ünün okunan alan adları."""
    return tuple(name for name, value in vars(protocol).items() if isinstance(value, property))


def missing_functions(module: Any, package: str) -> tuple[str, ...]:
    """`module`'de bulunmayan, `engine.<package>` için sözleşmedeki işlevler."""
    return tuple(name for name in MODULE_FUNCTIONS[package]
                 if not callable(getattr(module, name, None)))


def _check_body(type_: str, observer: Any, subject: Any, payload: Any) -> None:
    for name, value in (("observer", observer), ("subject", subject)):
        if value is not None and not isinstance(value, str):
            raise ContractError(f"{type_}: {name} metin veya null olmalı")
    if not isinstance(payload, dict):
        raise ContractError(f"{type_}: payload nesne olmalı")
    if absent := [k for k in REQUIRED_PAYLOAD.get(type_, ()) if k not in payload]:
        raise ContractError(f"{type_}: payload eksik alanlar {absent}")
    for key, allowed in PAYLOAD_VALUES.get(type_, {}).items():
        if payload[key] not in allowed:
            raise ContractError(f"{type_}: payload.{key} = {payload[key]!r}, beklenen {list(allowed)}")
    if type_ in PEER_SUBJECT and not subject:
        raise ContractError(f"{type_}: subject uzlaştırmadaki eşin kimliği olmalı")
    if type_ in {"LlrUpdate", "ClaimClass"}:
        thresholds = payload["thresholds"]
        if not isinstance(thresholds, dict) or not all(
            type(thresholds.get(k)) is int for k in ("corroborated", "confirmed", "refuted")
        ) or type(payload["llr"]) is not int:
            raise ContractError(f"{type_}: geçersiz LLR veya eşikler")
    if type_ == "LlrUpdate":
        _check_claim(payload)
    if type_ == "HistoryCorrection":
        if payload["kind"] == "channel" and "channel" not in payload:
            raise ContractError("HistoryCorrection: kanal kimliği eksik")
        if payload["kind"] == "claim":
            for key in ("old", "new"):
                if payload[key] is not None:
                    _check_claim(payload[key])


def _check_claim(claim: Any) -> None:
    """The producer uses tuples for record IDs and roots before JSON encoding."""
    if (not isinstance(claim, dict) or type(claim.get("llr")) is not int
            or claim.get("class") not in CLAIM_CLASSES or not isinstance(claim.get("contributions"), list)):
        raise ContractError("geçersiz iddia özeti")
    for item in claim["contributions"]:
        if (not isinstance(item, dict) or type(item.get("llr")) is not int
                or "modality" not in item or not isinstance(item["modality"], (str, type(None)))):
            raise ContractError("geçersiz kök katkısı")
        for key in ("root", "records"):
            if not isinstance(item.get(key), (list, tuple)) or not all(isinstance(s, str) for s in item[key]):
                raise ContractError(f"geçersiz kök katkısı alanı: {key}")
