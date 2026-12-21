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
SCRIPTS = sorted(PANEL.glob("*.js"))
SOURCES = [PANEL / "index.html", PANEL / "styles.css", *SCRIPTS]
SVG_NS = "http://www.w3.org/2000/svg"
"""SVG ad alanı kimliği; ağdan yüklenmez. Ağ adresi denetiminde yalnız bu dize hariç tutulur."""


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
        text = path.read_text(encoding="utf-8").replace(SVG_NS, "")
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


# Kartlar (topoloji, komut şeridi, üst şerit, zaman kaydırıcısı)

def test_every_panel_script_is_loaded_once_in_order():
    srcs = [a.get("src") for t, a in _tags() if t == "script"]
    assert sorted(srcs) == sorted(p.name for p in SCRIPTS) and len(srcs) == len(set(srcs))
    assert srcs.index("replay.js") < srcs.index("state.js") < min(
        srcs.index(n) for n in ("event_log.js", "timeline.js", "topology.js", "commands.js", "runs.js"))


def test_card_elements_exist():
    ids = {a.get("id") for _, a in _tags()}
    for element_id in ("run-bar", "cursor", "cursor-label", "to-start", "step-back", "step-fwd", "to-end",
                       "bookmark-add", "bookmark-list", "topology", "topology-legend", "command-strip",
                       "observer-filter", "window-only", "plan-bookmarks", "satcom-band", "command-table",
                       "command-rows", "manifest-input", "ab-badge"):
        assert element_id in ids, element_id


def test_window_length_matches_shared_contract():
    from engine.types import WINDOW_MS
    text = (PANEL / "replay.js").read_text(encoding="utf-8")
    assert re.search(rf"var WINDOW_MS = {WINDOW_MS};", text)


def _payload_fields(name: str) -> set[str]:
    text = (PANEL / name).read_text(encoding="utf-8")
    return set(re.findall(r"\bp\.([A-Za-z_]+)", text))


WP04_RESULT_FIELDS = {
    "RecordAccepted": ("record_id", "obs_id", "window", "via"),
    "RecordRejected": ("record_id", "obs_id", "reason"),
    "CommandVerified": ("command_id", "signers"),
    "CommandRejected": ("command_id", "reason", "signers"),
}
"""WP04 sonuç olaylarının yükü (sözleşme v0.2, engine.crypto ve engine.evidence). REQUIRED_PAYLOAD'da
henüz yoklar; üretici kod değişirse aşağıdaki test bunu yakalar."""


def test_wp04_result_fields_match_the_producer_code():
    root = PANEL.parent / "engine"
    code = (root / "crypto" / "verify.py").read_text(encoding="utf-8") + (
        root / "evidence" / "store.py").read_text(encoding="utf-8")
    for event_type, fields in WP04_RESULT_FIELDS.items():
        start = code.index(f'"type": "{event_type}"')
        draft = code[start:code.index("}", code.index('"payload"', start))]
        for field in fields:
            assert f'"{field}"' in draft, (event_type, field)


def test_cards_read_only_payload_fields_frozen_in_the_contract():
    """Kartlar yalnız sözleşmede dondurulmuş alanları ve WP04 sonuç alanlarını okur; yük şeması uydurulmaz."""
    from engine.contracts import REQUIRED_PAYLOAD as R
    w = WP04_RESULT_FIELDS
    assert _payload_fields("topology.js") <= set(R["PlatformSample"]) | set(R["LinkChange"]) | set(R["SatcomState"])
    assert _payload_fields("commands.js") <= (set(R["CommandIssued"]) | set(R["CommandDelivered"]) | set(R["SatcomState"])
                                              | set(w["CommandVerified"]) | set(w["CommandRejected"]))
    assert _payload_fields("event_log.js") <= set().union(*w.values())
    run_end = set(re.findall(r"\b(?:end|runEnd)\.([A-Za-z_]+)",
                             "".join((PANEL / n).read_text(encoding="utf-8") for n in ("timeline.js", "commands.js", "replay.js"))))
    assert run_end <= set(R["RunEnd"]), run_end - set(R["RunEnd"])


def test_cards_do_not_interpret_unfrozen_event_payloads():
    unfrozen = ("LlrUpdate", "ClaimClass", "TrustState", "ChannelState", "HistoryCorrection",
                "CommandApplied", "TaskStatus", "DigestMismatch", "PullDone")
    for name in ("topology.js", "commands.js", "timeline.js", "event_log.js", "runs.js"):
        code = "\n".join(line for line in (PANEL / name).read_text(encoding="utf-8").splitlines()
                         if not line.lstrip().startswith(("*", "/*", "//")))
        for event_type in unfrozen:
            assert f'"{event_type}"' not in code, (name, event_type)


def test_topology_states_no_interpolation():
    text = (PANEL / "topology.js").read_text(encoding="utf-8")
    assert "ara değer" in text and "lastAtOrBefore" in text


def test_plan_bookmarks_match_the_demo_plan():
    """Demo planı s. 7: K1 05:40, K2 14:00 ve 17:05, K3 23:00, 25:30, 27:00 (SIMDIS ile ortak)."""
    text = (PANEL / "timeline.js").read_text(encoding="utf-8")
    marks = re.findall(r'\{ label: "(K\d)", t: (\d+) \}', text)
    assert [(label, int(ms)) for label, ms in marks] == [
        ("K1", 5 * 60_000 + 40_000), ("K2", 14 * 60_000), ("K2", 17 * 60_000 + 5_000),
        ("K3", 23 * 60_000), ("K3", 25 * 60_000 + 30_000), ("K3", 27 * 60_000)]


def test_event_log_raw_json_is_text_only():
    text = (PANEL / "event_log.js").read_text(encoding="utf-8")
    assert "pre.textContent = JSON.stringify(e, null, 2)" in text


def test_dark_theme_and_drawing_rules_from_the_plan():
    css = (PANEL / "styles.css").read_text(encoding="utf-8")
    assert "color-scheme: dark" in css and "monospace" in css
    assert re.search(r"\.link\.down \{[^}]*var\(--bad\)[^}]*stroke-dasharray", css)
    assert re.search(r"\.link\.up \{[^}]*var\(--ok\)", css)
    assert re.search(r"\.satcom\.down \{[^}]*var\(--off\)", css)


def test_run_comparison_reads_only_the_audit_manifest():
    """Koşu A = B rozeti WP04'ün manifest'ini okur; özeti yeniden hesaplamaz, dosya yazmaz."""
    text = (PANEL / "runs.js").read_text(encoding="utf-8")
    assert '"tulpar-demo-manifest/1"' in text and "decision_digest" in text
    assert re.search(r"fatal:\s*true", text)
    for forbidden in ("crypto.subtle", "localStorage", "download", "createObjectURL"):
        assert forbidden not in text, forbidden
    from engine.audit.writer import MANIFEST_NAME
    assert MANIFEST_NAME == "manifest.json"
