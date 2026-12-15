"""Tek replay yazıcısı: sıra numarası, mantıksal zaman ve zarf denetimi burada verilir."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

# Ortak sözleşme, bölüm 5. Bir üretici yalnız kendi olay türlerini yazabilir.
EVENT_TYPES = {
    "sim": {"PlatformSample", "LinkChange", "SatcomState", "CommandIssued", "CommandDelivered",
            "LscDecision", "RunEnd"},
    "evidence": {"RecordAccepted", "RecordRejected", "DigestMismatch", "PullDone",
                 "CommandVerified", "CommandRejected"},
    "security": {"LlrUpdate", "ClaimClass", "ChannelState", "TrustState", "HistoryCorrection"},
    "mission": {"CommandApplied", "TaskStatus"},
}
_DRAFT_KEYS = {"type", "observer", "subject", "payload"}


class ReplayWriter:
    def __init__(self, path: Path) -> None:
        self._file = path.open("x", encoding="utf-8", newline="\n")  # var olanın üzerine yazmaz
        self._last_t = 0
        self.events: list[dict[str, Any]] = []

    def emit(self, producer: str, t_ms: int, draft: Mapping[str, Any],
             observer: str | None = None) -> None:
        """Olay taslağını yazar. Taslakta observer yoksa verilen gözlemci kullanılır."""
        if not set(draft) <= _DRAFT_KEYS or "type" not in draft:
            raise ValueError(f"{producer}: geçersiz olay taslağı alanları {sorted(draft)}")
        if draft["type"] not in EVENT_TYPES[producer]:
            raise ValueError(f"{producer} modülü {draft['type']!r} olayını üretemez")
        if t_ms < self._last_t:
            raise ValueError(f"mantıksal zaman geriye gidiyor: {t_ms} < {self._last_t}")
        own = draft.get("observer")
        event = {"seq": len(self.events), "t": t_ms, "type": draft["type"],
                 "observer": observer if own is None else own, "subject": draft.get("subject"),
                 "payload": draft.get("payload", {})}
        if not isinstance(event["payload"], dict) or any(
                not isinstance(event[k], (str, type(None))) for k in ("observer", "subject")):
            raise ValueError(f"{producer}: {draft['type']} zarfının alan tipleri hatalı")
        line = json.dumps(event, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        self._file.write(line + "\n")
        self._last_t = t_ms
        self.events.append(json.loads(line))  # modül sonradan değiştirse de bozulmayan kopya

    def close(self) -> None:
        self._file.close()
