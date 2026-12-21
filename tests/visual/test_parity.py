"""Python okuyucusunu ortak eşlik vakalarıyla (tests/visual/parity_cases.js) çalıştırır.

Aynı vakalar tarayıcıda tests/visual/parity.html ile panel/replay.js üzerinde çalışır. Repoda
JavaScript test çalıştırıcısı olmadığından tarayıcı tarafı ayrı bir el denetimidir.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from viewer import ReplayError, load_replay

HERE = Path(__file__).parent
CASES_JS = HERE / "parity_cases.js"
PREFIX = "window.TULPAR_PARITY_CASES = "


def load_cases() -> list[dict]:
    text = CASES_JS.read_text(encoding="utf-8")
    start = text.index(PREFIX) + len(PREFIX)
    return json.loads(text[start:].rstrip().removesuffix(";"))


CASES = load_cases()


def case_bytes(case: dict) -> bytes:
    return bytes.fromhex(case["hex"]) if "hex" in case else case["text"].encode("utf-8")


def check(case: dict, ok: bool, count: int, problems: tuple[str, ...], test_only: bool) -> None:
    """parity.html içindeki check() ile aynı karşılaştırma."""
    if "test_only" in case:
        assert test_only == case["test_only"]
    if "count" in case:
        assert ok and count == case["count"], problems
        return
    assert not ok
    if "problems" in case:
        assert list(problems) == case["problems"]
    if "problem_prefixes" in case:
        assert len(problems) == len(case["problem_prefixes"]), problems
        for problem, prefix in zip(problems, case["problem_prefixes"]):
            assert problem.startswith(prefix), problem
    if "problem_count" in case:
        assert len(problems) == case["problem_count"], problems
    if "last_problem" in case:
        assert problems[-1] == case["last_problem"]
    if "last_problem_prefix" in case:
        assert problems[-1].startswith(case["last_problem_prefix"])


def test_cases_are_neutral_test_only_data():
    assert "TEST ONLY" in CASES_JS.read_text(encoding="utf-8").splitlines()[0]
    assert len({c["name"] for c in CASES}) == len(CASES) >= 20
    for case in CASES:
        if "test_only" not in case:
            assert "TEST_ONLY" in case.get("file_name", "case.TEST_ONLY.jsonl")
        text = case_bytes(case).decode("utf-8", errors="replace")
        assert "UAV-" not in text and "USV-" not in text


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_python_reader_matches_parity_case(tmp_path, case):
    path = tmp_path / case.get("file_name", "case.TEST_ONLY.jsonl")
    path.write_bytes(case_bytes(case))
    try:
        view = load_replay(path)
    except ReplayError as exc:
        check(case, False, 0, exc.problems, False)
    else:
        check(case, True, len(view.events), (), view.test_only)
