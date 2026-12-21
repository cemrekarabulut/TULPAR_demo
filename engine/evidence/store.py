"""Yerel kanıt deposu: gözlemci başına yalnız büyüyen, içerik kimliğiyle tekilleşen kayıt kümesi.

- Depoya yalnız geçerli doğrulama sonucu olan kayıt girer; ret olayını verify_record üretir.
- Kayıt kimliği içerikten hesaplanır. Aynı obsId'yi taşıyan iki farklı kayıt (F3) ikisi
  de saklanır; aynı kaydın ikinci kopyası (başka eşten gelse de) eklenmez, pencere üretmez.
- Eklenen kayıt hiçbir zaman değişmez veya silinmez. Görünüm salt okunurdur.
- Özet (digest), deponun kayıt kimliklerinin sıra bağımsız SHA-256 özetidir.

Depo süreç içinde tutulur; CLI her run'ı yeni süreçte çalıştırır. Aynı süreçte yeni
run'dan önce `reset()` çağrılmalıdır. Çağrılmazsa, bir gözlemcinin görünüm penceresi
geriye gittiği anda depo hata verir; eski run'ın kayıtlarıyla sessizce devam etmez.
"""
from __future__ import annotations

import hashlib
from typing import Iterable, Sequence

from engine.crypto.canonical import CanonicalError, record_id
from engine.crypto.frozen import FrozenRecord, freeze
from engine.types import (
    EventDraft,
    EvidenceDelta,
    EvidenceSnapshot,
    PlatformId,
    Record,
    RecordId,
    VerificationResult,
    WindowId,
    window_of,
)

_STORES: dict[PlatformId, dict[RecordId, tuple[FrozenRecord, VerificationResult]]] = {}
_LAST_WINDOW: dict[PlatformId, WindowId] = {}


class EvidenceStoreError(RuntimeError):
    """Depo önceki bir run'ın kayıtlarını taşıyor; aynı süreçte yeni run'dan önce reset() gerekli."""


def reset() -> None:
    """Bütün yerel depoları boşaltır. Aynı süreçte yeni run başlatırken çağrılır."""
    _STORES.clear()
    _LAST_WINDOW.clear()


def ingest(observer: PlatformId,
           verified_records: Sequence[tuple[Record, VerificationResult]]) -> EvidenceDelta:
    """Gözlemciye doğrudan (push) teslim edilen kayıtlar."""
    added, windows, events = _admit(observer, verified_records, "push")
    return EvidenceDelta(observer, added, windows, events)


def reconcile(observer: PlatformId, peer: PlatformId, peer_digest: str,
              eligible_records: Sequence[tuple[Record, VerificationResult]]) -> EvidenceDelta:
    """Birleşmede `peer` eşinden gelen kayıtlar. Özetler eşit olsa da her kayıt işlenir.

    Sözleşme v0.3: DigestMismatch ve PullDone olaylarının `subject` alanı eşin kimliğidir.
    """
    local = digest_of(_STORES.get(observer, {}))
    events: list[EventDraft] = []
    if peer_digest != local:
        events.append({"type": "DigestMismatch", "subject": peer,
                       "payload": {"local_digest": local, "peer_digest": peer_digest}})
    added, windows, accepted = _admit(observer, eligible_records, "pull")
    events.extend(accepted)
    events.append({"type": "PullDone", "subject": peer, "payload": {
        "offered": len(eligible_records), "added": len(added),
        "affected_windows": list(windows)}})
    return EvidenceDelta(observer, added, windows, tuple(events))


def snapshot(observer: PlatformId, window: WindowId) -> EvidenceSnapshot:
    """Depodaki bütün kayıtlar, (t, kayıt kimliği) sırasıyla. Depoyu değiştirmez."""
    last = _LAST_WINDOW.get(observer)
    if last is not None and window < last:
        raise EvidenceStoreError(
            f"{observer}: görünüm penceresi {last}'den {window}'e geriye gitti. Aynı süreçte yeni "
            "run'dan önce engine.evidence.reset() çağrılmalı")
    _LAST_WINDOW[observer] = window
    store = _STORES.get(observer, {})
    records = tuple(sorted(store.values(), key=lambda pair: (pair[0]["t"], pair[1].record_id)))
    return EvidenceSnapshot(observer, window, digest_of(store), records)


def digest_of(store: Iterable[RecordId]) -> str:
    return hashlib.sha256("\n".join(sorted(store)).encode("ascii")).hexdigest()


def _admit(observer: PlatformId, pairs: Sequence[tuple[Record, VerificationResult]],
           via: str) -> tuple[tuple[RecordId, ...], tuple[WindowId, ...], tuple[EventDraft, ...]]:
    if not isinstance(observer, str) or not observer:
        raise ValueError(f"gözlemci kimliği metin olmalı: {observer!r}")
    store = _STORES.setdefault(observer, {})
    added: list[RecordId] = []
    windows: set[WindowId] = set()
    events: list[EventDraft] = []
    for body, check in pairs:
        if type(check.valid) is not bool:
            raise TypeError("VerificationResult.valid bool olmalı")
        if not check.valid:
            continue
        rid = check.record_id
        try:
            matches = rid is not None and record_id(body) == rid
        except CanonicalError:
            matches = False
        if not matches:
            raise ValueError(f"{observer}: doğrulama sonucu bu kaydın içerik kimliğini taşımıyor ({rid!r})")
        if rid in store:
            continue
        frozen = freeze(body)
        window = window_of(frozen["t"])
        store[rid] = (frozen, check)
        added.append(rid)
        windows.add(window)
        events.append({"type": "RecordAccepted", "subject": frozen.get("observer"), "payload": {
            "record_id": rid, "obs_id": frozen.get("obsId"), "window": window, "via": via}})
    return tuple(added), tuple(sorted(windows)), tuple(events)
