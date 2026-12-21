"""WP05 tek dosyalık panel paketi testleri (tools/package_panel.py).

Paket geçici klasöre üretilir; out/ veya repo dosyaları değişmez. Tarayıcıda diskten açılma
ayrı bir el denetimiyle doğrulanır.
"""
from __future__ import annotations

import re
import shutil
from html.parser import HTMLParser
from pathlib import Path

import pytest

from tools import package_panel as pkg

PANEL = pkg.PANEL_DIR
ASSETS = ("styles.css", *sorted(p.name for p in PANEL.glob("*.js")))
SVG_NS = "http://www.w3.org/2000/svg"  # ad alanı kimliği; ağdan yüklenmez


class _Tags(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def tags(html: str):
    parser = _Tags()
    parser.feed(html)
    return parser.tags


def fake_panel(tmp_path: Path) -> Path:
    panel = tmp_path / "panel"
    shutil.copytree(PANEL, panel)
    return panel


# Gerçek panelden üretilen paket

def test_package_is_one_file_without_external_references():
    html = pkg.build()
    for tag, attrs in tags(html):
        assert not {"src", "href", "action", "srcset"} & set(attrs), (tag, attrs)
    assert not re.search(r"https?://|//[a-z0-9.-]+\.[a-z]{2,}/", html.replace(SVG_NS, ""), re.IGNORECASE)
    assert html.count("<style>") == 1 and html.count("<script>") == len(ASSETS) - 1


def test_package_embeds_panel_sources_unchanged():
    html = pkg.build()
    for name in ASSETS:
        assert (PANEL / name).read_text(encoding="utf-8") in html, name


def test_package_keeps_file_picker_filters_and_error_area():
    ids = {a.get("id"): (t, a) for t, a in tags(pkg.build())}
    assert ids["file-input"][0] == "input" and ids["file-input"][1]["type"] == "file"
    for element_id in ("type-filter", "text-filter", "problems", "test-only", "event-rows",
                       "prev-page", "next-page", "summary"):
        assert element_id in ids, element_id
    assert ids["problems"][1].get("role") == "alert"


def test_package_uses_strict_csp_once():
    html = pkg.build()
    csp = [a["content"] for t, a in tags(html)
           if t == "meta" and (a.get("http-equiv") or "").lower() == "content-security-policy"]
    assert csp == [pkg.PACKAGE_CSP]
    assert "default-src 'none'" in csp[0] and "connect-src" not in csp[0]


def test_package_is_reproducible_and_labelled():
    first, second = pkg.build(), pkg.build()
    assert first == second
    assert first.count(pkg.MARKER) == 1
    assert "TEST ONLY" in first  # etiket öğesi pakette kalır


@pytest.mark.parametrize("newline", ["\r\n", "\r"])
def test_package_is_identical_for_windows_and_linux_line_endings(tmp_path, newline):
    lf = fake_panel(tmp_path / "lf")
    other = fake_panel(tmp_path / "other")
    for name in ("index.html", *ASSETS):
        for panel in (lf, other):
            text = (panel / name).read_bytes().replace(b"\r\n", b"\n")
            (panel / name).write_bytes(text if panel is lf else text.replace(b"\n", newline.encode()))
    assert b"\r" in (other / "replay.js").read_bytes()
    lf_html, other_html = pkg.build(lf), pkg.build(other)
    assert "\r" not in other_html
    assert other_html.encode("utf-8") == lf_html.encode("utf-8")


def test_written_package_has_only_lf(tmp_path):
    out = tmp_path / "viewer.html"
    assert pkg.main(["--out", str(out)]) == 0
    assert b"\r" not in out.read_bytes()


def test_inline_content_cannot_close_its_tag_early():
    html = pkg.build()
    for kind in ("script", "style"):
        bodies = re.findall(rf"<{kind}>(.*?)</{kind}>", html, re.DOTALL | re.IGNORECASE)
        assert bodies and all(f"</{kind}" not in b.lower() for b in bodies)


# Yazma

def test_write_creates_and_refreshes_own_output(tmp_path):
    out = tmp_path / "a" / "viewer.html"
    assert pkg.main(["--out", str(out)]) == 0
    first = out.read_bytes()
    assert pkg.main(["--out", str(out)]) == 0
    assert out.read_bytes() == first
    assert [p.name for p in out.parent.iterdir()] == ["viewer.html"]  # geçici dosya kalmaz


def test_write_refuses_to_overwrite_foreign_file(tmp_path, capsys):
    out = tmp_path / "viewer.html"
    out.write_text("<html>başkasının dosyası</html>", encoding="utf-8")
    assert pkg.main(["--out", str(out)]) == 1
    assert "üzerine yazılmadı" in capsys.readouterr().err
    assert out.read_text(encoding="utf-8") == "<html>başkasının dosyası</html>"


def test_write_refuses_directory_target(tmp_path):
    with pytest.raises(pkg.PackageError):
        pkg.write("<html></html>", tmp_path)


# Paketlenemeyen kaynaklar: hata verir, dosya yazmaz

@pytest.mark.parametrize("change, message", [
    (lambda p: (p / "replay.js").unlink(), "panel dosyası yok: replay.js"),
    (lambda p: (p / "replay.js").write_text("var s = '</script>';", encoding="utf-8"), "</script"),
    (lambda p: (p / "event_log.js").write_text("// <!-- x", encoding="utf-8"), "<!--"),
    (lambda p: (p / "styles.css").write_text("body{background:url(x.png)}", encoding="utf-8"), "url()"),
    (lambda p: (p / "styles.css").write_text("@import 'a.css';", encoding="utf-8"), "@import"),
])
def test_unpackable_sources_are_rejected(tmp_path, change, message):
    panel = fake_panel(tmp_path)
    change(panel)
    with pytest.raises(pkg.PackageError, match=re.escape(message)):
        pkg.build(panel)


@pytest.mark.parametrize("old, new, message", [
    ('<script src="replay.js"></script>', '<script src="https://cdn.example/a.js"></script>',
     "yalnız panel klasöründeki"),
    ('<script src="replay.js"></script>', '<script defer src="https://cdn.example/a.js"></script>',
     "dış kaynak"),
    ('<link rel="stylesheet" href="styles.css">', '<link rel="stylesheet" href="../x/a.css">',
     "yalnız panel klasöründeki"),
    ('<link rel="stylesheet" href="styles.css">', '<link rel="icon" href="logo.png">', "dış kaynak"),
])
def test_unsafe_references_in_index_are_rejected(tmp_path, old, new, message):
    panel = fake_panel(tmp_path)
    index = panel / "index.html"
    index.write_text(index.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    with pytest.raises(pkg.PackageError, match=message):
        pkg.build(panel)


def test_missing_csp_is_rejected(tmp_path):
    panel = fake_panel(tmp_path)
    index = panel / "index.html"
    text = re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>', "", index.read_text(encoding="utf-8"))
    index.write_text(text, encoding="utf-8")
    with pytest.raises(pkg.PackageError, match="Content-Security-Policy"):
        pkg.build(panel)
