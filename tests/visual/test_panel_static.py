"""WP05 HTML görüntüleyicisinin çevrimdışı ve salt okunur kalmasını denetleyen statik testler.

Tarayıcıdaki davranış (dosya seçme, hata kutusu, TEST ONLY etiketi) bu testlerle değil, ayrı
bir tarayıcı denemesiyle doğrulanır; repoda tarayıcı/Node test çalıştırıcısı yoktur.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

from engine.contracts import REPLAY_FIELDS

PANEL = Path(__file__).resolve().parents[2] / "panel"
SOURCES = [PANEL / name for name in ("index.html", "styles.css", "replay.js", "event_log.js")]


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def _tags():
    parser = _Collector()
    parser.feed((PANEL / "index.html").read_text(encoding="utf-8"))
    return parser.tags


def test_panel_files_exist():
    for path in SOURCES:
        assert path.is_file(), path


def test_only_local_scripts_and_styles_are_loaded():
    refs = [a.get("src") for t, a in _tags() if t == "script"]
    refs += [a.get("href") for t, a in _tags() if t == "link"]
    assert refs, "index.html yerel betik ve stil yüklemeli"
    for ref in refs:
        assert ref and "://" not in ref and not ref.startswith("//"), ref
        assert (PANEL / ref).is_file(), ref


def test_scripts_are_classic_so_they_load_from_file_urls():
    for tag, attrs in _tags():
        if tag == "script":
            assert attrs.get("type") in (None, "text/javascript"), attrs


def test_no_network_or_live_connection_code():
    forbidden = re.compile(
        r"https?://|\bfetch\s*\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon|"
        r"\bimport\s*\(|RTCPeerConnection|\.innerHTML\b|\beval\s*\(|new\s+Function\b")
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        assert not forbidden.search(text), f"{path.name}: {forbidden.search(text).group(0)}"


def test_csp_blocks_network_connections_and_form_submission():
    csp = [a.get("content", "") for t, a in _tags()
           if t == "meta" and (a.get("http-equiv") or "").lower() == "content-security-policy"]
    assert len(csp) == 1
    assert "connect-src 'none'" in csp[0] and "form-action 'none'" in csp[0]


def test_local_file_picker_and_error_area_exist():
    ids = {a.get("id"): (t, a) for t, a in _tags()}
    assert ids["file-input"][0] == "input" and ids["file-input"][1].get("type") == "file"
    assert ids["problems"][1].get("role") == "alert"
    assert "test-only" in ids
    assert not any(t == "form" for t, _ in _tags())


def test_test_only_badge_text_is_present():
    assert re.search(r'id="test-only"[^>]*>TEST ONLY<', (PANEL / "index.html").read_text(encoding="utf-8"))


def test_panel_decodes_bytes_strictly_and_allows_reopening_same_file():
    """Bulgu 2 ve 5: metin olarak okuma bozuk UTF-8'i sessizce değiştirir; aynı dosya yeniden seçilebilmeli."""
    log = (PANEL / "event_log.js").read_text(encoding="utf-8")
    reader = (PANEL / "replay.js").read_text(encoding="utf-8")
    assert ".readAsText(" not in log and ".readAsArrayBuffer(" in log
    assert "TulparReplay.parseBytes(" in log
    assert re.search(r'new TextDecoder\("utf-8",\s*\{[^}]*\bfatal:\s*true\b[^}]*\}\)', reader)
    assert re.search(r'\.value\s*=\s*""', log), "seçimden sonra dosya alanı sıfırlanmalı"


def test_js_reader_uses_shared_replay_fields():
    text = (PANEL / "replay.js").read_text(encoding="utf-8")
    match = re.search(r"var REPLAY_FIELDS = \[([^\]]*)\]", text)
    assert match
    assert tuple(re.findall(r'"([^"]+)"', match.group(1))) == REPLAY_FIELDS
