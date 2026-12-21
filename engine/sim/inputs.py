"""Diğer sahiplerin girdi dosyaları. Yalnız taşıma alanları okunur, içerik yorumlanmaz."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .scenario import InputError, Scenario, load_scenario, read_json, require_ms


@dataclass(frozen=True)
class Transmission:
    """Gönderilecek bir kayıt veya komut; body sahibinin yazdığı nesnedir."""

    t_ms: int
    sender: str | None  # komutta None (HQ)
    recipients: tuple[str, ...]
    body: Mapping[str, Any]


@dataclass(frozen=True)
class RunInputs:
    scenario: Scenario
    records: tuple[Transmission, ...]
    commands: tuple[Transmission, ...]
    policy: Mapping[str, Any]
    files: tuple[Path, ...]
    missing: tuple[str, ...] = ()


def load_inputs(data_dir: Path, allow_missing: bool = False) -> RunInputs:
    """Beş girdi dosyasını okur. allow_missing yalnız OLMAYAN dosyaya izin verir, bozuk olana değil."""
    scenario_path = data_dir / "scenario.json"
    scenario = load_scenario(scenario_path)
    files, missing = [scenario_path], []

    def present(name: str) -> Path | None:
        path = data_dir / name
        (files if path.is_file() else missing).append(path if path.is_file() else name)
        return path if path.is_file() else None

    records = []
    for name in ("observations.json", "adversary.json"):
        path = present(name)
        for n, body in enumerate(_items(path) if path else []):
            where = f"{name}[{n}]"
            sender = body.get("sender", body.get("observer"))
            if not isinstance(body.get("obsId"), str) or sender not in scenario.ids:
                raise InputError(f"{where}: obsId ve bilinen bir observer/sender gerekli")
            records.append(Transmission(require_ms(body.get("t"), f"{where}.t"), sender,
                                        _recipients(scenario, body, where, ["ALL"]), body))

    commands = []
    path = present("operator_cards.json")
    for n, body in enumerate(_items(path) if path else []):
        where = f"operator_cards.json[{n}]"
        if not isinstance(body.get("commandId"), str):
            raise InputError(f"{where}: commandId gerekli")
        commands.append(Transmission(require_ms(body.get("t"), f"{where}.t"), None,
                                     _recipients(scenario, body, where), body))

    path = present("policy.json")
    policy = read_json(path) if path else {}
    if not isinstance(policy, dict):
        raise InputError("policy.json: nesne bekleniyor")
    for item in (*records, *commands):
        if item.t_ms >= scenario.clock.end_ms:
            raise InputError(f"koşu sonundan sonraki girdi: t={item.t_ms}")
    if missing and not allow_missing:
        raise InputError(f"eksik girdi dosyaları ({data_dir}): {', '.join(missing)}")
    return RunInputs(scenario, tuple(records), tuple(commands), policy, tuple(files), tuple(missing))


def _items(path: Path) -> list[Mapping[str, Any]]:
    items = read_json(path)
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise InputError(f"{path}: nesne listesi bekleniyor")
    return items


def _recipients(scenario: Scenario, body: Mapping[str, Any], where: str,
                default: list[str] | None = None) -> tuple[str, ...]:
    names = body.get("recipients", default)
    if not isinstance(names, list) or not names:
        raise InputError(f"{where}: recipients boş olmayan liste olmalı")
    return scenario.expand(names, where)
