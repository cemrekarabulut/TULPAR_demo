"""WP04 testleri için sentetik kayıt, komut kartı ve gerçek anahtar bağlamı üreticileri."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from engine.crypto import KeyContext, load_key_context
from engine.crypto.signing import Keyring, identities_for, sign_inputs, write_key_dir

PLATFORMS = ("UAV-1", "USV-1", "USV-3")


def record(obs_id: str, t: int, observer: str, value: str = "D", claim: str = "C-demo",
           **extra: Any) -> dict[str, Any]:
    return {"obsId": obs_id, "t": t, "observer": observer, "claim": claim, "value": value} | extra


def card(command_id: str, t: int, recipients: list[str], **extra: Any) -> dict[str, Any]:
    return {"commandId": command_id, "t": t, "recipients": recipients} | extra


def key_context(tmp_path: Path, records: Sequence[Mapping[str, Any]] = (),
                cards: Sequence[Mapping[str, Any]] = (),
                platforms: Iterable[str] = PLATFORMS) -> KeyContext:
    """Gerçek ML-DSA-87 anahtarları üretir, imzalar, tmp_path/keys'e yazar ve oradan yükler."""
    keyring = Keyring.generate(identities_for(platforms))
    write_key_dir(tmp_path / "keys", keyring, sign_inputs(keyring, records, cards), {"fixture": True})
    return load_key_context(tmp_path / "keys")
