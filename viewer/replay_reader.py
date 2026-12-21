"""Genel, salt okunur replay JSONL okuyucusu (WP05, Berkan).

Okuyucu yalnız zarfı denetler: her satır `{seq, t, type, observer, subject, payload}`
nesnesidir, `seq` 0'dan başlayıp birer artar, `t` azalmaz. Olay türü ve payload
içeriği yorumlanmaz; karar, sınıf veya durum hesaplanmaz. Dosyaya hiç yazılmaz.

Alan adları ortak sözleşmeden okunur (`engine.contracts.REPLAY_FIELDS`, şema:
`schemas/replay_event.schema.json`). Olay türü listesi ve payload alanları bu
aşamada bilerek denetlenmez; bilinmeyen tür olduğu gibi gösterilir.
"""
from __future__ import annotations

import json
import re
import sys
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from engine.contracts import REPLAY_FIELDS

MAX_REPORTED_ERRORS = 20
CAP_NOTE = f"ilk {MAX_REPORTED_ERRORS} sorundan sonra denetim durduruldu"
NOT_UTF8 = "dosya UTF-8 metin değil"
EMPTY = "dosya boş, hiç olay yok"
_LINE_BREAK = re.compile(r"\r\n|\n|\r")
"""Yalnız JSONL satır sonları. str.splitlines() JSON metninde geçerli olan U+2028, U+0085 gibi
karakterlerde de böler; panel/replay.js ile aynı kural için kullanılmaz."""
_BLANK = re.compile(r"[ \t]*")
"""Boş satır: yalnız boşluk ve sekme (JSON boşluk karakterleri; satır sonları ayrılmış olur)."""
TEST_ONLY_MARKERS = ("TEST_ONLY", "INCOMPLETE")
"""Dosya adında bu işaretlerden biri varsa görünüm TEST ONLY olarak etiketlenir."""


class ReplayError(ValueError):
    """Replay dosyası okunamadı. `problems`, satır numaralı açıklamalardır."""

    def __init__(self, path: Path, problems: list[str]) -> None:
        self.path = Path(path)
        self.problems = tuple(problems)
        super().__init__(f"{self.path.name}: " + "; ".join(self.problems))


@dataclass(frozen=True)
class ReplayView:
    """Tamamlanmış bir replay'in salt okunur görünümü."""

    source_name: str
    events: tuple[Mapping[str, Any], ...]
    test_only: bool

    @property
    def first_t(self) -> int:
        return self.events[0]["t"]

    @property
    def last_t(self) -> int:
        return self.events[-1]["t"]

    def type_counts(self) -> Mapping[str, int]:
        counts: dict[str, int] = {}
        for event in self.events:
            counts[event["type"]] = counts.get(event["type"], 0) + 1
        return MappingProxyType(dict(sorted(counts.items())))

    # Zaman indeksi: olaylar t'ye göre sıralıdır (okuyucu denetler), arama ikili aramadır.

    def index_at(self, t_ms: int) -> int:
        """t_ms anına kadar (dahil) gerçekleşmiş olay sayısı; imleç konumu için."""
        return bisect_right(self.events, t_ms, key=lambda e: e["t"])

    def events_between(self, start_ms: int, end_ms: int) -> tuple[Mapping[str, Any], ...]:
        """start_ms <= t < end_ms aralığındaki olaylar (ör. bir pencere)."""
        lo = bisect_left(self.events, start_ms, key=lambda e: e["t"])
        return self.events[lo:bisect_left(self.events, end_ms, key=lambda e: e["t"])]

    @property
    def run_end(self) -> Mapping[str, Any] | None:
        """Son olay RunEnd ise yükü (sözleşmede dondurulmuş: run_id, scenario_id, status...)."""
        last = self.events[-1]
        return last["payload"] if last["type"] == "RunEnd" else None

    @property
    def run_id(self) -> str | None:
        end = self.run_end
        return end.get("run_id") if end else None


def _reject_constant(name: str) -> Any:
    raise ValueError(f"JSON'da izin verilmeyen değer: {name}")


_MAX_SAFE_INT = 2**53 - 1


def _is_int(value: Any) -> bool:
    """JSON Schema `integer` ve panelin Number.isSafeInteger kuralıyla aynı: 3 ve 3.0 kabul edilir."""
    if isinstance(value, bool):
        return False
    if isinstance(value, float):
        return value.is_integer() and abs(value) <= _MAX_SAFE_INT
    return isinstance(value, int) and abs(value) <= _MAX_SAFE_INT


def _check_event(event: Any, line_no: int, previous: Mapping[str, Any] | None) -> list[str]:
    where = f"satır {line_no}"
    if not isinstance(event, dict):
        return [f"{where}: JSON nesnesi bekleniyor"]
    problems = []
    missing = [k for k in REPLAY_FIELDS if k not in event]
    extra = sorted(set(event) - set(REPLAY_FIELDS))
    if missing:
        problems.append(f"{where}: eksik alan {', '.join(missing)}")
    if extra:
        problems.append(f"{where}: tanımsız alan {', '.join(extra)}")
    if missing:
        return problems

    seq, t = event["seq"], event["t"]
    if not _is_int(seq) or seq < 0:
        problems.append(f"{where}: seq negatif olmayan tamsayı olmalı")
    elif previous is None and seq != 0:
        problems.append(f"{where}: ilk seq 0 olmalı, {seq} bulundu")
    elif previous is not None and _is_int(previous["seq"]) and seq != previous["seq"] + 1:
        problems.append(f"{where}: seq {previous['seq'] + 1} bekleniyordu, {seq} bulundu")
    if not _is_int(t) or t < 0:
        problems.append(f"{where}: t negatif olmayan tamsayı (ms) olmalı")
    elif previous is not None and _is_int(previous["t"]) and t < previous["t"]:
        problems.append(f"{where}: t geriye gidiyor ({previous['t']} -> {t})")
    if not isinstance(event["type"], str) or not event["type"]:
        problems.append(f"{where}: type boş olmayan metin olmalı")
    for key in ("observer", "subject"):
        if event[key] is not None and not isinstance(event[key], str):
            problems.append(f"{where}: {key} metin veya null olmalı")
    if not isinstance(event["payload"], dict):
        problems.append(f"{where}: payload JSON nesnesi olmalı")
    return problems


def load_replay(path: str | Path) -> ReplayView:
    """Replay JSONL dosyasını okur. Dosya boş, bozuk veya sırasızsa `ReplayError` fırlatır."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ReplayError(path, [f"dosya açılamadı ({exc.strerror or exc})"]) from exc
    try:
        text = raw.decode("utf-8-sig")  # baştaki tek BOM atılır; panel TextDecoder ile aynı
    except UnicodeDecodeError as exc:
        raise ReplayError(path, [NOT_UTF8]) from exc

    lines = _LINE_BREAK.split(text)
    while lines and _BLANK.fullmatch(lines[-1]):  # yalnız sondaki boş satırlar yok sayılır
        lines.pop()
    if not lines:
        raise ReplayError(path, [EMPTY])
    events: list[dict[str, Any]] = []
    problems: list[str] = []
    previous: dict[str, Any] | None = None
    for line_no, line in enumerate(lines, start=1):
        if _BLANK.fullmatch(line):
            problems.append(f"satır {line_no}: boş satır")
        else:
            try:
                event = json.loads(line, parse_constant=_reject_constant)
            except ValueError as exc:
                problems.append(f"satır {line_no}: geçersiz JSON ({exc})")
            else:
                problems.extend(_check_event(event, line_no, previous))
                if isinstance(event, dict) and all(k in event for k in REPLAY_FIELDS):
                    previous = event
                    events.append(event)
        if len(problems) > MAX_REPORTED_ERRORS:  # liste hiçbir zaman ilk 20 sorunu aşmaz
            problems[MAX_REPORTED_ERRORS:] = [CAP_NOTE]
            break
    if problems:
        raise ReplayError(path, problems)

    frozen = tuple(MappingProxyType(e) for e in events)
    last = frozen[-1]
    status = last["payload"].get("status") if last["type"] == "RunEnd" else None
    test_only = any(marker in path.name.upper() for marker in TEST_ONLY_MARKERS) or (
        isinstance(status, str) and any(m in status.upper() for m in ("INCOMPLETE", "TEST ONLY")))
    return ReplayView(source_name=path.name, events=frozen, test_only=test_only)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("kullanım: python -m viewer <replay.jsonl>", file=sys.stderr)
        return 2
    try:
        view = load_replay(argv[0])
    except ReplayError as exc:
        print(f"HATA: {exc.path.name} okunamadı", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    label = " [TEST ONLY]" if view.test_only else ""
    print(f"{view.source_name}{label}: {len(view.events)} olay, t {view.first_t}-{view.last_t} ms")
    end = view.run_end
    if end:
        print(f"  RunId {end.get('run_id')} · senaryo {end.get('scenario_id')} · {end.get('status')}")
    else:
        print("  RunEnd olayı yok: RunId gösterilemiyor")
    for name, count in view.type_counts().items():
        print(f"  {name}: {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
