"""verify_record ve verify_command: gerçek ML-DSA-87 doğrulaması.

Kaydı kaynağı (`observer`) imzalamış olmalıdır. Komut kartını iki farklı operatör
imzalamış olmalıdır (plan T08): tek imza, aynı operatörün iki imzası ve imzadan sonra
değiştirilmiş içerik reddedilir. Yalnız engine.types.OPERATORS komut imzalayabilir.
Komut imzaları kart kimliğiyle (commandId) bulunur; böylece içeriği değişmiş kart
imza tablosunda kaybolmaz, imzası gerçekten düşer.
Sonuç, bağlamın önbelleğinde içerik kimliğiyle saklanır: aynı kayıt başka bir
alıcıda veya pull ile yeniden geldiğinde tekrar doğrulanmaz.
"""
from __future__ import annotations

from typing import Any, Mapping

from engine.types import OPERATORS, EventDraft, VerificationResult

from .canonical import CanonicalError, canonical_bytes, content_id
from .frozen import freeze
from .keys import KeyContext, KeyContextError

REQUIRED_SIGNERS = 2
"""Bir komutu imzalaması gereken farklı operatör sayısı (plan T08)."""


def declared_signers(card: Mapping[str, Any]) -> tuple[str, ...]:
    """Kartın beyan ettiği imzacılar (zorunlu alan). Yineleme burada ayıklanmaz; doğrulama reddeder."""
    names = card.get("signers")
    if not isinstance(names, (list, tuple)) or not names or not all(isinstance(n, str) and n for n in names):
        raise CanonicalError("signers boş olmayan metin listesi olmalı")
    return tuple(names)


def verify_record(record: Mapping[str, Any], key_context: KeyContext) -> VerificationResult:
    ctx = _context(key_context)
    source = record.get("observer")
    try:
        rid = content_id("record", record)
        message = canonical_bytes(record)
    except CanonicalError:
        return _record_result(None, record, "malformed-record")
    if (cached := ctx._cache.get(("record", rid))) is not None:
        return cached
    attachment = ctx.records.get(rid)
    if attachment is None:
        raise KeyContextError(
            f"kayıt {record.get('obsId')!r} imza tablosunda yok; girdiler değişmiş. "
            "python tools/make_keys.py ile anahtarları ve imzaları yeniden üretin")
    if attachment.signer != source:
        reason = "signer-mismatch"
    elif source not in ctx.public_keys:
        reason = "unknown-signer"
    elif not ctx.verify("record", message, attachment.signature, ctx.public_keys[source]):
        reason = "bad-signature"
    else:
        reason = None
    result = _record_result(rid, record, reason)
    ctx._cache["record", rid] = result
    return result


def verify_command(card: Mapping[str, Any], key_context: KeyContext) -> VerificationResult:
    ctx = _context(key_context)
    command_id = card.get("commandId") if isinstance(card.get("commandId"), str) else None
    try:
        if not command_id:
            raise CanonicalError("commandId boş olmayan metin olmalı")
        cid = content_id("command", card)
        message = canonical_bytes(card)
        declared = declared_signers(card)
    except CanonicalError:
        return _command_result(command_id or None, (), "malformed-command")
    if (cached := ctx._cache.get(("command", cid))) is not None:
        return cached
    if any(name not in OPERATORS for name in declared):  # imza tablosuna bakmadan reddet
        result = _command_result(command_id, (), "unknown-signer")
        ctx._cache["command", cid] = result
        return result
    attachments = ctx.commands.get(command_id)
    if attachments is None:
        raise KeyContextError(
            f"komut {command_id!r} imza tablosunda yok; girdiler değişmiş. "
            "python tools/make_keys.py ile anahtarları ve imzaları yeniden üretin")
    valid = set()
    for attachment in attachments:
        key = ctx.public_keys.get(attachment.signer)
        if (attachment.signer in declared and key is not None
                and ctx.verify("command", message, attachment.signature, key)):
            valid.add(attachment.signer)
    if len(set(declared)) != len(declared):
        reason = "duplicate-signer"
    elif any(name not in OPERATORS or name not in ctx.public_keys for name in declared):
        reason = "unknown-signer"
    elif any(name not in valid for name in declared):
        reason = "bad-signature"
    elif len(valid) < REQUIRED_SIGNERS:
        reason = "insufficient-signers"
    else:
        reason = None
    result = _command_result(command_id, tuple(sorted(valid)), reason)
    ctx._cache["command", cid] = result
    return result


def _context(key_context: Any) -> KeyContext:
    if not isinstance(key_context, KeyContext):
        raise KeyContextError("anahtar bağlamı engine.crypto.load_key_context ile yüklenmeli")
    return key_context


def _record_result(rid: str | None, record: Mapping[str, Any], reason: str | None) -> VerificationResult:
    source = record.get("observer")
    signers = (source,) if reason is None else ()
    events: tuple[EventDraft, ...] = ()
    if reason is not None:
        events = (freeze({"type": "RecordRejected", "subject": source if isinstance(source, str) else None,
                          "payload": {"record_id": rid, "obs_id": record.get("obsId"), "reason": reason}}),)
    return VerificationResult(reason is None, record_id=rid, signers=signers, reason=reason,
                              events=events)


def _command_result(command_id: str | None, signers: tuple[str, ...],
                    reason: str | None) -> VerificationResult:
    if reason is None:
        draft: EventDraft = {"type": "CommandVerified", "subject": command_id,
                             "payload": {"command_id": command_id, "signers": list(signers)}}
    else:
        draft = {"type": "CommandRejected", "subject": command_id,
                 "payload": {"command_id": command_id, "reason": reason, "signers": list(signers)}}
    return VerificationResult(reason is None, command_id=command_id, signers=signers, reason=reason,
                              events=(freeze(draft),))
