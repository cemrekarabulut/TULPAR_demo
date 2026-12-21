"""Runner'ın diğer paketlerden beklediği arayüzler (ortak sözleşme v0.1, bölüm 4).

Bu dosya arayüzleri UYGULAMAZ; gerçek modülleri bulur ve eksikse açıkça bildirir.
Runner'ın sonuç nesnelerinden okuduğu alanlar (v0.1 adayı, G1'de onaylanmalı):

  VerificationResult  .valid .events
  EvidenceDelta       .affected_windows .events
  EvidenceSnapshot    .digest .records   (records: (kayıt, VerificationResult) çiftleri)
  ObservationResult   .state .events
  SecurityResult      .state .events
  CorrectionResult    .observation_state .security_state .events
  MissionResult       .state .lsc_requests .events

.events, {type, observer?, subject?, payload?} sözlüklerinden oluşan sıralı dizidir.

Uzlaştırma için gereken davranış (Özgür ile onaylanmalı):
  - snapshot().records, ingest/reconcile'a verilen kaydı içeriği değişmeden döndürür.
    Runner alıcı kapsamını bu içerikten bulur; girdide olmayan kayıt koşuyu durdurur.
  - reconcile'ın eligible_records'ı peer_digest'in birebir karşılığı değildir. Kapsam dışı
    kayıtlar çıkarılmıştır; eşin gönderip ulaştıramadığı, kendi deposunda olmayan kayıtlar
    eklenmiştir. Özetler eşit olsa da verilen kayıtlar işlenmelidir.
  - Aynı kayıt birden fazla eşten gelebilir; ikinci kopya affected_windows üretmez.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from engine.contracts import SetupError

# Sıra bağımlılık sırasıdır: biri eksikse ardından gelenler de çalıştırılamaz.
CHAIN = {
    "crypto": ("load_key_context", "verify_record", "verify_command"),
    "evidence": ("ingest", "snapshot", "reconcile"),
    "security": ("assess_observation", "assess_security", "reassess"),
    "mission": ("evaluate_mission", "apply_lsc_result"),
}
AUDIT = {"audit": ("write_audit",)}


class MissingModuleError(RuntimeError):
    """Gerçek koşu için gereken bir paket henüz teslim edilmemiş."""


@dataclass(frozen=True)
class Modules:
    """Runner'a verilen modüller. real=True yalnız load_modules tarafından konur."""

    crypto: Any = None
    evidence: Any = None
    security: Any = None
    mission: Any = None
    audit: Any = None
    key_context: Any = None
    real: bool = False
    missing: tuple[str, ...] = ()


def load_modules(keys_dir: Path, allow_missing: bool = False) -> Modules:
    found: dict[str, Any] = {}
    missing: list[str] = []
    for name, functions in (CHAIN | AUDIT).items():
        module = _import(f"engine.{name}")
        absent = [f for f in functions if not callable(getattr(module, f, None))]
        if absent:
            missing.append(f"engine.{name}: {', '.join(absent)}")
        else:
            found[name] = module
    if missing and not allow_missing:
        raise MissingModuleError("eksik modül arayüzleri: " + "; ".join(missing))
    context = None
    if "crypto" in found:
        try:
            context = found["crypto"].load_key_context(keys_dir)
        except SetupError as exc:  # sözleşme v0.2: hazır olmayan paket eksik modül sayılır
            problem = f"engine.crypto: {exc}"
            if not allow_missing:
                raise MissingModuleError(f"paket gerçek run'a hazır değil: {problem}") from exc
            del found["crypto"]
            missing.append(problem)
    return Modules(**found, key_context=context, real=True, missing=tuple(missing))


def _import(name: str) -> Any:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name == name:
            return SimpleNamespace()
        raise  # paket var ama kendi bağımlılığı (ör. liboqs) eksik: gizleme
