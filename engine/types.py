"""Ortak tipler, sözleşme v0.3. Demo sahibi: Çağlar (tek sahip).

Burada yalnız birden çok paketin paylaştığı kimlikler, olay zarfları ve Özgür'ün
paketlerinin (crypto, evidence, audit) döndürdüğü sonuçlar tanımlıdır. Diğer
paketlerin sonuç sınıfları kendi paketlerinde kalır; runner'ın onlardan okuduğu
alanlar `engine/contracts.py` içindedir.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Required, TypedDict

CONTRACT_VERSION = "0.3"

WINDOW_MS = 5_000
"""Değerlendirme penceresi (plan: 5 s). `data/scenario.json` içindeki `time.window_ms` ve
`data/policy.json` içindeki `windowMs` ile aynıdır."""

OPERATORS: tuple[str, ...] = ("OP-1", "OP-2")
"""Komut kartı imzalayabilen operatörler (WP03'teki OPERATORS ile aynı). Platformlar komut imzalayamaz."""

WindowId = int
"""Pencere numarası, 0'dan başlar. Pencere k = [k*WINDOW_MS, (k+1)*WINDOW_MS)."""
LogicalTimeMs = int
"""Run başından itibaren mantıksal milisaniye; her zaman tamsayı."""
PlatformId = str
"""Senaryodaki platform kimliği, ör. "UAV-1", "USV-7"."""
RecordId = str
"""Kaydın içerik kimliği. engine.crypto üretir; aynı obsId'yi taşıyan iki farklı kayıt (F3) ayrı kimlik alır."""
CommandId = str
"""operator_cards.json içindeki commandId."""

Record = Mapping[str, Any]
"""observations.json veya adversary.json'daki bir kayıt gövdesi. Paketler arasında içeriği değişmeden taşınır."""
CommandCard = Mapping[str, Any]
"""operator_cards.json'daki bir komut kartı."""


class EventDraft(TypedDict, total=False):
    """Bir modülün döndürdüğü olay taslağı. `seq` ve `t` değerlerini yalnız runner'ın yazıcısı verir."""

    type: Required[str]
    observer: str | None
    subject: str | None
    payload: dict[str, Any]


class ReplayEvent(TypedDict):
    """replay.jsonl'deki bir satır. Şema: schemas/replay_event.schema.json."""

    seq: int
    t: LogicalTimeMs
    type: str
    observer: str | None
    subject: str | None
    payload: dict[str, Any]


@dataclass(frozen=True)
class VerificationResult:
    """verify_record / verify_command sonucu.

    Kayıt için `record_id`, komut için `command_id` dolu olur. `signers`, imzası
    gerçekten doğrulanan farklı imzacılardır; aynı imzacı iki kez sayılmaz.
    `reason` yalnız geçersiz sonuçta bulunur.
    """

    valid: bool
    record_id: RecordId | None = None
    command_id: CommandId | None = None
    signers: tuple[str, ...] = ()
    reason: str | None = None
    events: tuple[EventDraft, ...] = ()

    def __post_init__(self) -> None:
        if type(self.valid) is not bool:
            raise TypeError("VerificationResult.valid bool olmalı")
        if self.valid == (self.reason is not None):
            raise ValueError("reason yalnız geçersiz sonuçta ve orada zorunlu")
        if len(set(self.signers)) != len(self.signers):
            raise ValueError("signers yinelenen imzacı içeremez")
        ids = [i for i in (self.record_id, self.command_id) if i is not None]
        if any(not isinstance(i, str) or not i for i in ids):
            raise ValueError("record_id ve command_id boş olmayan metin olmalı")
        if len(ids) > 1 or (self.valid and len(ids) != 1):
            raise ValueError("geçerli sonuç tam olarak bir kimlik taşır: record_id ya da command_id")


@dataclass(frozen=True)
class EvidenceSnapshot:
    """Bir gözlemcinin bir pencere kapanışındaki dondurulmuş, yerel kanıt görünümü.

    `records` sabit sıralı `(kayıt, doğrulama sonucu)` çiftleridir; kayıt gövdesi
    ingest/reconcile'a verildiği içerikle aynıdır. `digest`, uzlaştırmada eşe
    gönderilen özettir.
    """

    observer: PlatformId
    window: WindowId
    digest: str
    records: tuple[tuple[Record, VerificationResult], ...]


@dataclass(frozen=True)
class EvidenceDelta:
    """ingest / reconcile sonucu: depoya gerçekten eklenen kayıtlar.

    `affected_windows`, eklenen kayıtların kendi zamanından hesaplanan pencerelerdir:
    `window_of(kayıt["t"])`, varış zamanı değil (sıralı, tekil). Depoda zaten bulunan
    bir kaydın ikinci kopyası pencere üretmez.
    """

    observer: PlatformId
    added: tuple[RecordId, ...] = ()
    affected_windows: tuple[WindowId, ...] = ()
    events: tuple[EventDraft, ...] = ()


@dataclass(frozen=True)
class AuditResult:
    """write_audit sonucu. `files` bilgi içindir; runner yalnız manifest.json ve
    decision_digest.txt'yi --out klasörüne taşır."""

    decision_digest: str
    files: tuple[str, ...]
    event_count: int


def window_of(t_ms: LogicalTimeMs) -> WindowId:
    """Mantıksal zamanın ait olduğu pencere. Pencere sınırındaki an sonraki pencereye aittir."""
    if isinstance(t_ms, bool) or not isinstance(t_ms, int) or t_ms < 0:
        raise ValueError(f"negatif olmayan tamsayı ms bekleniyor: {t_ms!r}")
    return t_ms // WINDOW_MS
