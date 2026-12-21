"""Demo anahtarlarının üretimi ve girdilerin imzalanması (yalnız tools/make_keys.py ve testler).

Kayıt, kaynağı (`observer`) adına imzalanır. Saldırgan senaryosu bir kayda
`signedBy` yazarsa imza o kimliğin anahtarıyla atılır ama kaynak adına eklenir:
bu bir sahte imzadır ve doğrulamada gerçekten reddedilir. Doğrulama `signedBy`
alanını okumaz. Komut kartını, kartta beyan edilen her operatör imzalar; yalnız
engine.types.OPERATORS komut imzalayabilir.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from engine.types import OPERATORS

from ._liboqs import oqs
from .canonical import CanonicalError, SIGNING_CONTEXT, canonical_bytes, content_id
from .keys import (
    ALGORITHM,
    FORMAT,
    MANIFEST_FILE,
    PUBLIC_FILE,
    SIGNATURE_FILE,
    encode,
    generation_id,
)
from .verify import declared_signers

RECORD_FILES = ("observations.json", "adversary.json")
CARD_FILE = "operator_cards.json"


class SigningError(ValueError):
    """Girdi imzalanamıyor (bilinmeyen kimlik, geçersiz içerik)."""


@dataclass
class Keyring:
    """Bellekteki anahtar çiftleri. Gizli anahtarlar yalnız bu nesnede yaşar."""

    signers: dict[str, Any]
    public_keys: dict[str, bytes]

    @classmethod
    def generate(cls, identities: Iterable[str]) -> "Keyring":
        signers, public = {}, {}
        for identity in sorted(set(identities)):
            signer = oqs.Signature(ALGORITHM)
            public[identity] = signer.generate_keypair()
            signers[identity] = signer
        return cls(signers, public)

    def sign(self, identity: str, kind: str, message: bytes) -> bytes:
        if identity not in self.signers:
            raise SigningError(f"{identity!r} için anahtar yok")
        return self.signers[identity].sign_with_ctx_str(message, SIGNING_CONTEXT[kind])


def identities_for(platforms: Iterable[str]) -> set[str]:
    """Anahtar üretilecek kimlikler: senaryodaki platformlar ve operatörler."""
    names = set(platforms)
    if clash := names & set(OPERATORS):
        raise SigningError(f"platform kimliği operatör adıyla çakışıyor: {sorted(clash)}")
    return names | set(OPERATORS)


def sign_inputs(keyring: Keyring, records: Sequence[Mapping[str, Any]],
                cards: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """İmza tablosu: kayıtlar içerik kimliğiyle, komutlar commandId ile -> eklenmiş imza(lar)."""
    record_table: dict[str, Any] = {}
    for record in records:
        claimed, actual = record.get("observer"), record.get("signedBy", record.get("observer"))
        if not isinstance(claimed, str) or not isinstance(actual, str):
            raise SigningError(f"{record.get('obsId')!r}: observer (ve varsa signedBy) metin olmalı")
        rid = content_id("record", record)
        signature = keyring.sign(actual, "record", canonical_bytes(record))
        record_table.setdefault(rid, {"signer": claimed, "signature": encode(signature)})
    command_table: dict[str, Any] = {}
    command_contents: dict[str, str] = {}
    for card in cards:
        try:
            signers = declared_signers(card)
        except CanonicalError as exc:
            raise SigningError(f"kart {card.get('commandId')!r}: {exc}") from None
        if outsiders := [name for name in signers if name not in OPERATORS]:
            raise SigningError(f"kart {card.get('commandId')!r}: operatör olmayan imzacı {outsiders}; "
                               f"yalnız {list(OPERATORS)} komut imzalayabilir")
        message = canonical_bytes(card)
        command_id = card.get("commandId")
        if not isinstance(command_id, str) or not command_id:
            raise SigningError(f"kartta commandId yok: {card!r}")
        if command_id in command_table:
            if command_contents[command_id] != content_id("command", card):
                raise SigningError(f"aynı commandId {command_id!r} iki farklı kartta")
            continue
        command_contents[command_id] = content_id("command", card)
        command_table[command_id] = [
            {"signer": name, "signature": encode(keyring.sign(name, "command", message))}
            for name in signers]
    return {"records": record_table, "commands": command_table}


def write_key_dir(keys_dir: Path, keyring: Keyring, tables: Mapping[str, Any],
                  manifest: Mapping[str, Any]) -> None:
    """Açık anahtarları, imzaları ve özeti yazar. Gizli anahtar yazılmaz."""
    keys_dir.mkdir(parents=True, exist_ok=True)
    head = {"format": FORMAT, "algorithm": ALGORITHM, "generation": generation_id(keyring.public_keys)}
    files = {
        PUBLIC_FILE: head | {"keys": {k: encode(v) for k, v in sorted(keyring.public_keys.items())}},
        SIGNATURE_FILE: head | dict(tables),
        MANIFEST_FILE: head | dict(manifest),
    }
    for name, content in files.items():
        temporary = keys_dir / f".{name}.tmp"
        temporary.write_text(json.dumps(content, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8", newline="\n")
        os.replace(temporary, keys_dir / name)


def prepare_keys(data_dir: Path, keys_dir: Path) -> dict[str, Any]:
    """data/ girdilerinden yeni anahtarlar üretir, girdileri imzalar ve keys/ klasörünü yazar."""
    data_dir, keys_dir = Path(data_dir), Path(keys_dir)
    scenario = _load(data_dir / "scenario.json", required=True)
    platforms = [p["id"] for p in scenario.get("platforms", []) if isinstance(p, dict)]
    if not platforms:
        raise SigningError(f"{data_dir / 'scenario.json'}: platform listesi yok")
    records = [r for name in RECORD_FILES for r in _load(data_dir / name, default=[])]
    cards = list(_load(data_dir / CARD_FILE, default=[]))
    keyring = Keyring.generate(identities_for(platforms))
    tables = sign_inputs(keyring, records, cards)
    inputs = {name: _sha256(data_dir / name) for name in ("scenario.json", *RECORD_FILES, CARD_FILE)
              if (data_dir / name).is_file()}
    manifest = {"identities": sorted(keyring.public_keys), "inputs_sha256": inputs,
                "records": len(tables["records"]), "commands": len(tables["commands"]),
                "liboqs": oqs.oqs_version(), "python": sys.version.split()[0],
                "secret_keys_written": False}
    write_key_dir(keys_dir, keyring, tables, manifest)
    return manifest


def _load(path: Path, required: bool = False, default: Any = None) -> Any:
    if not path.is_file():
        if required:
            raise SigningError(f"{path} yok")
        return default
    data = json.loads(path.read_text(encoding="utf-8"))
    if default is not None and not isinstance(data, list):
        raise SigningError(f"{path}: liste bekleniyor")
    return data


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
