"""WP04 kripto paketi: ML-DSA-87 ile kayıt ve komut doğrulaması (sahibi: Özgür).

Runner'a açılan işlevler (docs/contract.md): load_key_context, verify_record,
verify_command. Anahtar üretimi ve imzalama `engine.crypto.signing` içindedir ve
yalnız tools/make_keys.py ile testlerden çağrılır.
"""
from .canonical import CanonicalError, canonical_bytes, content_id, record_id
from .keys import ALGORITHM, KeyContext, KeyContextError, load_key_context
from .verify import declared_signers, verify_command, verify_record

__all__ = [
    "ALGORITHM", "CanonicalError", "KeyContext", "KeyContextError",
    "canonical_bytes", "content_id", "declared_signers", "load_key_context", "record_id",
    "verify_command", "verify_record",
]
