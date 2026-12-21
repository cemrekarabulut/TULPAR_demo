"""WP04 kanıt paketi: yerel kanıt deposu ve uzlaştırma (sahibi: Özgür).

Runner'a açılan işlevler (docs/contract.md): ingest, snapshot, reconcile.
`reset`, aynı süreçte yeni run'dan önce depoyu boşaltır.
"""
from engine.crypto.frozen import FrozenList, FrozenRecord

from .store import EvidenceStoreError, digest_of, ingest, reconcile, reset, snapshot

__all__ = ["EvidenceStoreError", "FrozenList", "FrozenRecord", "digest_of", "ingest", "reconcile",
           "reset", "snapshot"]
