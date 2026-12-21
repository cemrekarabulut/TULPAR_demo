"""Kanonik JSON baytları ve içerik kimliği.

İmzalanan ve kimliği hesaplanan içerik: anahtarları sıralı, boşluksuz, UTF-8 JSON.
Yalnız nesne, liste, metin, tamsayı, bool ve null kabul edilir; ondalık sayı
farklı biçimlerde yazılabildiği için imzalı içerikte reddedilir (plan: tamsayı
aritmetiği). Aynı içerik her makinede aynı baytları ve aynı kimliği verir.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

KINDS = ("record", "command")
_ID_DOMAIN = {kind: f"TULPAR-DEMO/{kind}/v1".encode("ascii") + b"\x00" for kind in KINDS}
SIGNING_CONTEXT = {kind: f"TULPAR-DEMO {kind} v1".encode("ascii") for kind in KINDS}
"""FIPS 204 bağlam dizgisi: kayıt imzası komut imzası yerine (ya da tersi) geçemez."""
ID_HEX_LENGTH = 32  # SHA-256'nın ilk 128 biti


class CanonicalError(ValueError):
    """İçerik kanonik JSON'a çevrilemiyor."""


def canonical_bytes(value: Any) -> bytes:
    plain = _plain(value, "$")
    try:
        text = json.dumps(plain, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                          allow_nan=False)
        return text.encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        raise CanonicalError(f"kanonik JSON üretilemedi: {exc}") from exc


def content_id(kind: str, value: Any) -> str:
    """İçeriğin kimliği. Aynı obsId'yi taşıyan iki farklı kayıt (F3) farklı kimlik alır."""
    return hashlib.sha256(_ID_DOMAIN[kind] + canonical_bytes(value)).hexdigest()[:ID_HEX_LENGTH]


def record_id(record: Mapping[str, Any]) -> str:
    return content_id("record", record)


def _plain(value: Any, where: str) -> Any:
    """Değeri yalnız dict, list, str, int, bool ve None'dan oluşan bir kopyaya çevirir."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        raise CanonicalError(f"{where}: ondalık sayı imzalı içerikte kullanılamaz ({value!r})")
    if isinstance(value, Mapping):
        plain = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise CanonicalError(f"{where}: anahtar metin olmalı ({key!r})")
            plain[key] = _plain(item, f"{where}.{key}")
        return plain
    if isinstance(value, (list, tuple)):
        return [_plain(item, f"{where}[{n}]") for n, item in enumerate(value)]
    raise CanonicalError(f"{where}: desteklenmeyen tür {type(value).__name__}")
