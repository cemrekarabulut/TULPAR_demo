"""WP05 genel replay okuyucusu testleri. Yalnız tests/visual/data altındaki TEST ONLY örnekleri kullanır."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from engine.contracts import REPLAY_FIELDS
from viewer import ReplayError, load_replay
from viewer.replay_reader import CAP_NOTE, EMPTY, MAX_REPORTED_ERRORS, NOT_UTF8, main

DATA = Path(__file__).parent / "data"


def write(tmp_path: Path, text: str | bytes, name: str = "case.TEST_ONLY.jsonl") -> Path:
    path = tmp_path / name
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8", newline="")
    return path


def line(seq=0, t=0, ensure_ascii=True, **overrides) -> str:
    event = {"seq": seq, "t": t, "type": "SampleEvent", "observer": None, "subject": None,
             "payload": {"label": "TEST ONLY"}}
    event.update(overrides)
    return json.dumps(event, ensure_ascii=ensure_ascii)


def problems_of(path: Path) -> tuple[str, ...]:
    with pytest.raises(ReplayError) as info:
        load_replay(path)
    return info.value.problems


# Geçerli dosya

def test_valid_file_opens_in_file_order():
    view = load_replay(DATA / "valid_small.TEST_ONLY.jsonl")
    assert [e["seq"] for e in view.events] == [0, 1, 2, 3, 4]
    assert (view.first_t, view.last_t) == (0, 61250)
    assert dict(view.type_counts()) == {"SampleEnd": 1, "SampleEvent": 3, "SampleNote": 1}
    assert all(tuple(e) == REPLAY_FIELDS for e in view.events)


def test_test_data_is_labelled_test_only():
    view = load_replay(DATA / "valid_small.TEST_ONLY.jsonl")
    assert view.test_only
    assert all(e["payload"]["label"] == "TEST ONLY" for e in view.events)
    for path in DATA.glob("*.jsonl"):
        assert "TEST_ONLY" in path.name


def test_engine_incomplete_name_is_labelled_and_plain_name_is_not(tmp_path):
    assert load_replay(write(tmp_path, line() + "\n", "replay.INCOMPLETE.jsonl")).test_only
    assert not load_replay(write(tmp_path, line() + "\n", "replay.jsonl")).test_only


def test_values_are_shown_unchanged_and_file_is_not_modified():
    path = DATA / "valid_small.TEST_ONLY.jsonl"
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    view = load_replay(path)
    assert view.events[2]["payload"]["text"] == "örnek <b>metin</b>"
    assert view.events[1]["observer"] == "TEST-A" and view.events[0]["observer"] is None
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_view_is_read_only():
    view = load_replay(DATA / "valid_small.TEST_ONLY.jsonl")
    with pytest.raises(TypeError):
        view.events[0]["type"] = "X"  # type: ignore[index]
    with pytest.raises(AttributeError):
        view.events = ()  # type: ignore[misc]


def test_unknown_event_type_is_shown_not_interpreted(tmp_path):
    view = load_replay(write(tmp_path, line(type="AnyOtherName", payload={"x": [1, 2]}) + "\n"))
    assert view.events[0]["type"] == "AnyOtherName"


def test_crlf_bom_and_trailing_blank_lines_are_accepted(tmp_path):
    text = "\ufeff" + line(0, 0) + "\r\n" + line(1, 5) + "\r\n\r\n"
    assert len(load_replay(write(tmp_path, text)).events) == 2


def test_integral_float_matches_json_schema_integer(tmp_path):
    assert load_replay(write(tmp_path, line(seq=0.0, t=5.0) + "\n")).events[0]["t"] == 5.0


# Boş ve okunamayan dosya

@pytest.mark.parametrize("content", ["", "\n\n", "   \r\n", "\ufeff\t\n"])
def test_empty_file_is_reported(tmp_path, content):
    assert problems_of(write(tmp_path, content)) == (EMPTY,)


def test_empty_test_data_file_is_reported():
    assert problems_of(DATA / "empty.TEST_ONLY.jsonl") == (EMPTY,)


def test_missing_file_is_reported(tmp_path):
    problems = problems_of(tmp_path / "yok.jsonl")
    assert problems[0].startswith("dosya açılamadı")


def test_non_utf8_file_is_reported(tmp_path):
    assert problems_of(write(tmp_path, b"\xff\xfe\x00{")) == (NOT_UTF8,)


def test_unicode_line_separators_inside_strings_do_not_split_lines(tmp_path):
    """Bulgu 1: str.splitlines() bu karakterlerde bölüyor ve geçerli satırı reddediyordu."""
    text = "".join(line(i, payload={"label": "TEST ONLY", "text": f"a{ch}b"}, ensure_ascii=False) + "\n"
                   for i, ch in enumerate("\u2028\u2029\u0085"))
    path = write(tmp_path, text)
    assert "\u2028" in path.read_text(encoding="utf-8")  # karakter kaçışsız, ham olarak dosyada
    assert [e["payload"]["text"] for e in load_replay(path).events] == ["a\u2028b", "a\u2029b", "a\u0085b"]


# Bozuk dosya

def test_bad_json_line_is_reported_with_line_number():
    problems = problems_of(DATA / "bad_json.TEST_ONLY.jsonl")
    assert len(problems) == 1 and problems[0].startswith("satır 2: geçersiz JSON")


def test_order_errors_are_reported():
    assert problems_of(DATA / "bad_order.TEST_ONLY.jsonl") == (
        "satır 2: seq 1 bekleniyordu, 2 bulundu",
        "satır 2: t geriye gidiyor (500 -> 100)",
    )


def test_missing_and_extra_fields_are_reported():
    assert problems_of(DATA / "bad_fields.TEST_ONLY.jsonl") == (
        "satır 1: eksik alan subject",
        "satır 1: tanımsız alan extra",
    )


@pytest.mark.parametrize("text, expected", [
    ("[1, 2]\n", "satır 1: JSON nesnesi bekleniyor"),
    (line(seq=1) + "\n", "satır 1: ilk seq 0 olmalı, 1 bulundu"),
    (line(seq=True) + "\n", "satır 1: seq negatif olmayan tamsayı olmalı"),
    (line(t=-1) + "\n", "satır 1: t negatif olmayan tamsayı (ms) olmalı"),
    (line(t=1.5) + "\n", "satır 1: t negatif olmayan tamsayı (ms) olmalı"),
    (line(t=2**53) + "\n", "satır 1: t negatif olmayan tamsayı (ms) olmalı"),
    (line(type="") + "\n", "satır 1: type boş olmayan metin olmalı"),
    (line(observer=7) + "\n", "satır 1: observer metin veya null olmalı"),
    (line(subject=["x"]) + "\n", "satır 1: subject metin veya null olmalı"),
    (line(payload=[]) + "\n", "satır 1: payload JSON nesnesi olmalı"),
    (line(payload=None) + "\n", "satır 1: payload JSON nesnesi olmalı"),
    ('{"seq":0,"t":NaN,"type":"S","observer":null,"subject":null,"payload":{}}\n',
     "satır 1: geçersiz JSON (JSON'da izin verilmeyen değer: NaN)"),
    (line(0) + "\n\n" + line(1) + "\n", "satır 2: boş satır"),
])
def test_invalid_envelope_is_reported(tmp_path, text, expected):
    assert expected in problems_of(write(tmp_path, text))


def test_bad_file_never_yields_partial_events(tmp_path):
    path = write(tmp_path, line(0) + "\n" + line(1) + "\n{bozuk\n")
    with pytest.raises(ReplayError) as info:
        load_replay(path)
    assert info.value.path == path and "case.TEST_ONLY.jsonl" in str(info.value)


def test_error_list_is_capped(tmp_path):
    problems = problems_of(write(tmp_path, "{bozuk\n" * 50))
    assert len(problems) == MAX_REPORTED_ERRORS + 1
    assert problems[-1] == CAP_NOTE == f"ilk {MAX_REPORTED_ERRORS} sorundan sonra denetim durduruldu"


def test_error_cap_holds_when_one_line_has_many_problems(tmp_path):
    """Bulgu 4: sınır satır başında denetlendiği için liste 25 soruna çıkabiliyordu."""
    bad = line(seq=True, t=-1, type="", observer=1, subject=2, payload=[])
    problems = problems_of(write(tmp_path, (bad + "\n") * 6))
    assert len(problems) == MAX_REPORTED_ERRORS + 1 and problems[-1] == CAP_NOTE
    assert problems[MAX_REPORTED_ERRORS - 1].startswith("satır 4:")


# Komut satırı özeti

def test_cli_summary_and_error_exit_codes(capsys):
    assert main([str(DATA / "valid_small.TEST_ONLY.jsonl")]) == 0
    assert "[TEST ONLY]: 5 olay, t 0-61250 ms" in capsys.readouterr().out
    assert main([str(DATA / "bad_json.TEST_ONLY.jsonl")]) == 1
    assert "satır 2: geçersiz JSON" in capsys.readouterr().err
    assert main([]) == 2
