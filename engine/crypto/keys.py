"""Demo anahtar klasörü: açık anahtarlar ve girdilere eklenmiş imzalar.

`tools/make_keys.py` her platform ve operatör için ML-DSA-87 anahtar çifti üretir,
girdideki her kaydı kaynağının, her komut kartını beyan edilen operatörlerin gizli
anahtarıyla imzalar ve yalnız açık anahtarları ve imzaları yazar. Gizli anahtarlar
diske yazılmaz. Run sırasında imza, kaydın içerik kimliğiyle bulunur ve
gerçekten doğrulanır; mesajla birlikte taşınan imzanın yerini tutar.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from engine.contracts import SetupError

from ._liboqs import oqs
from .canonical import SIGNING_CONTEXT

ALGORITHM = "ML-DSA-87"
FORMAT = "tulpar-demo-keys/1"
PUBLIC_FILE = "public_keys.json"
SIGNATURE_FILE = "signatures.json"
MANIFEST_FILE = "manifest.json"
PUBLIC_KEY_BYTES = 2592
SIGNATURE_BYTES = 4627


class KeyContextError(SetupError):
    """Anahtar klasörü eksik, bozuk ya da girdilerle eşleşmiyor. Run başlamamalı."""


@dataclass(frozen=True)
class Attachment:
    """Bir içeriğe eklenmiş tek imza. `signer`, imzacının iddia ettiği kimliktir."""

    signer: str
    signature: bytes


@dataclass(frozen=True, eq=False)
class KeyContext:
    """Bir run'ın doğrulama bağlamı. Sonuç önbelleği yalnız bu bağlama aittir."""

    algorithm: str
    public_keys: Mapping[str, bytes]
    records: Mapping[str, Attachment]  # kayıt içerik kimliği -> imza
    commands: Mapping[str, tuple[Attachment, ...]]  # commandId -> operatör imzaları
    generation: str
    _verifier: Any = field(repr=False, compare=False)
    _cache: dict = field(default_factory=dict, init=False, repr=False, compare=False)

    def verify(self, kind: str, message: bytes, signature: bytes, public_key: bytes) -> bool:
        return bool(self._verifier.verify_with_ctx_str(message, signature, SIGNING_CONTEXT[kind],
                                                       public_key))


def load_key_context(keys_dir: Path) -> KeyContext:
    keys_dir = Path(keys_dir)
    public = _read(keys_dir / PUBLIC_FILE)
    signed = _read(keys_dir / SIGNATURE_FILE)
    for name, data in ((PUBLIC_FILE, public), (SIGNATURE_FILE, signed)):
        if data.get("format") != FORMAT or data.get("algorithm") != ALGORITHM:
            raise KeyContextError(f"{keys_dir / name}: biçim {FORMAT} ve algoritma {ALGORITHM} bekleniyor")
    if ALGORITHM not in oqs.get_enabled_sig_mechanisms():
        raise KeyContextError(f"liboqs {oqs.oqs_version()} {ALGORITHM} desteklemiyor")

    keys = {}
    for identity, encoded in _mapping(public, "keys", PUBLIC_FILE).items():
        keys[identity] = _decode(encoded, PUBLIC_KEY_BYTES, f"{PUBLIC_FILE}: {identity}")
    records = {rid: _attachment(item, f"{SIGNATURE_FILE}: records.{rid}")
               for rid, item in _mapping(signed, "records", SIGNATURE_FILE).items()}
    commands = {}
    for command_id, items in _mapping(signed, "commands", SIGNATURE_FILE).items():
        if not isinstance(items, list):
            raise KeyContextError(f"{SIGNATURE_FILE}: commands.{command_id} liste olmalı")
        commands[command_id] = tuple(_attachment(item, f"{SIGNATURE_FILE}: commands.{command_id}")
                                     for item in items)
    generation = generation_id(keys)
    for name, data in ((PUBLIC_FILE, public), (SIGNATURE_FILE, signed)):
        if data.get("generation") != generation:
            raise KeyContextError(
                f"{keys_dir / name}: başka bir anahtar üretimine ait. Klasörü silip "
                "python tools/make_keys.py ile yeniden üretin")
    return KeyContext(ALGORITHM, MappingProxyType(keys), MappingProxyType(records),
                      MappingProxyType(commands), generation, oqs.Signature(ALGORITHM))


def generation_id(public_keys: Mapping[str, bytes]) -> str:
    """Açık anahtar kümesinin kimliği; imza dosyası yalnız aynı kümeyle birlikte geçerlidir."""
    lines = "".join(f"{name}:{key.hex()}\n" for name, key in sorted(public_keys.items()))
    return hashlib.sha256(lines.encode("ascii")).hexdigest()[:32]


def encode(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _read(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise KeyContextError(
            f"{path} yok. Demo anahtarlarını ve imzalarını üretmek için: python tools/make_keys.py")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise KeyContextError(f"{path}: okunamadı ({exc})") from exc
    if not isinstance(data, dict):
        raise KeyContextError(f"{path}: nesne bekleniyor")
    return data


def _mapping(data: Mapping[str, Any], key: str, where: str) -> Mapping[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise KeyContextError(f"{where}: {key} nesne olmalı")
    return value


def _attachment(item: Any, where: str) -> Attachment:
    if not isinstance(item, dict) or not isinstance(item.get("signer"), str):
        raise KeyContextError(f"{where}: signer ve signature alanları gerekli")
    return Attachment(item["signer"], _decode(item.get("signature"), SIGNATURE_BYTES, where))


def _decode(encoded: Any, length: int, where: str) -> bytes:
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (TypeError, binascii.Error) as exc:
        raise KeyContextError(f"{where}: base64 okunamadı") from exc
    if len(raw) != length:
        raise KeyContextError(f"{where}: {length} bayt bekleniyor, {len(raw)} geldi")
    return raw
