"""WP05 panelini tek dosyalı, çevrimdışı HTML olarak paketler (Berkan).

`panel/index.html` içindeki yerel stil (`<link rel="stylesheet">`) ve betik (`<script src>`)
etiketleri dosya içerikleriyle değiştirilir. Başka hiçbir kaynak eklenmez; paket ağ, sunucu
veya ek dosya gerektirmez ve diskten doğrudan açılır. Çıktı bayt düzeyinde tekrarlanabilirdir:
zaman damgası yoktur, kaynak dosyaların SHA-256 özeti yorum satırına yazılır.

Kullanım (repo kökünden):
    python tools/package_panel.py                      # out/panel/replay_viewer.html
    python tools/package_panel.py --out <dosya.html>
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PANEL_DIR = ROOT / "panel"
DEFAULT_OUT = ROOT / "out" / "panel" / "replay_viewer.html"
GENERATOR = "tulpar-wp05-package-panel"
MARKER = f'<meta name="generator" content="{GENERATOR}">'

_LINK = re.compile(r'<link\s+rel="stylesheet"\s+href="([^"]+)"\s*/?>')
_SCRIPT = re.compile(r'<script\s+src="([^"]+)"\s*>\s*</script>')
_LOCAL_NAME = re.compile(r"^[A-Za-z0-9_-]+\.(css|js)$")
_CSP_META = re.compile(r'<meta\s+http-equiv="Content-Security-Policy"\s+content="[^"]*"\s*/?>')
PACKAGE_CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
               "form-action 'none'; base-uri 'none'")
"""Pakette her şey satır içidir: dış betik, stil, görsel, yazı tipi, çerçeve ve bağlantı engellenir."""
PACKAGE_CSP_META = f'<meta http-equiv="Content-Security-Policy" content="{PACKAGE_CSP}">'


class PackageError(RuntimeError):
    """Panel paketlenemedi; çıktı yazılmadı."""


class _RefCollector(HTMLParser):
    """Paketlenmiş sayfada dış kaynağa işaret edebilecek bütün öznitelikleri toplar."""

    ATTRS = {"src", "href", "action", "formaction", "poster", "data", "srcset"}

    def __init__(self) -> None:
        super().__init__()
        self.refs: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.refs += [f"<{tag} {name}={value!r}>" for name, value in attrs
                      if name in self.ATTRS and value is not None]


def _read_text(path: Path) -> str:
    """UTF-8 okur ve satır sonlarını LF yapar: Windows (CRLF) ve Linux checkout'u aynı paketi verir."""
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")


def _read_local(name: str, panel_dir: Path) -> str:
    if not _LOCAL_NAME.match(name):
        raise PackageError(f"yalnız panel klasöründeki .css/.js dosyaları paketlenir: {name!r}")
    path = panel_dir / name
    if not path.is_file():
        raise PackageError(f"panel dosyası yok: {name}")
    return _read_text(path)


def _guard(text: str, closing: str, name: str) -> str:
    """Satır içine alınan içerik, kendi etiketini erken kapatamasın."""
    if re.search(rf"</{closing}", text, re.IGNORECASE) or "<!--" in text:
        raise PackageError(f"{name}: satır içine alınamayan '</{closing}' veya '<!--' içeriyor")
    return text


def build(panel_dir: Path = PANEL_DIR) -> str:
    """Tek dosyalık HTML metnini döndürür. Diske yazmaz."""
    html = _read_text(panel_dir / "index.html")
    sources: list[str] = []

    def inline_style(match: re.Match[str]) -> str:
        css = _guard(_read_local(match.group(1), panel_dir), "style", match.group(1))
        if re.search(r"@import|url\s*\(", css, re.IGNORECASE):
            raise PackageError(f"{match.group(1)}: @import veya url() ek dosya ister; paketlenmez")
        sources.append(match.group(1))
        return f"<style>\n/* {match.group(1)} */\n{css}</style>"

    def inline_script(match: re.Match[str]) -> str:
        js = _guard(_read_local(match.group(1), panel_dir), "script", match.group(1))
        sources.append(match.group(1))
        return f"<script>\n// {match.group(1)}\n{js}</script>"

    html = _LINK.sub(inline_style, html)
    html = _SCRIPT.sub(inline_script, html)
    if not sources:
        raise PackageError("index.html içinde paketlenecek stil veya betik bulunamadı")

    collector = _RefCollector()
    collector.feed(html)
    if collector.refs:
        raise PackageError("pakette dış kaynak bağlantısı kaldı: " + ", ".join(collector.refs))

    digest = hashlib.sha256()
    for name in ["index.html", *sources]:
        digest.update(name.encode() + b"\0" + _read_text(panel_dir / name).encode("utf-8") + b"\0")
    header = (f"{MARKER}\n  <!-- Tek dosyalık çevrimdışı paket. Kaynak: panel/ "
              f"({', '.join(['index.html', *sources])}); sha256 {digest.hexdigest()}. "
              f"Elle düzenlemeyin; tools/package_panel.py ile yeniden üretin. -->")
    csp = _CSP_META.findall(html)
    if len(csp) != 1:
        raise PackageError("index.html tek bir Content-Security-Policy meta etiketi içermeli")
    html = _CSP_META.sub(lambda _: PACKAGE_CSP_META, html, count=1)
    if html.count('<meta charset="utf-8">') != 1:
        raise PackageError("index.html tek bir <meta charset=\"utf-8\"> içermeli")
    return html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n  ' + header, 1)


def write(html: str, out: Path) -> None:
    """Paketi atomik yazar. Var olan dosya bu araçla üretilmemişse üzerine yazmaz."""
    out = Path(out)
    if out.exists():
        if not out.is_file() or MARKER not in out.read_text(encoding="utf-8", errors="replace"):
            raise PackageError(f"{out} bu araçla üretilmemiş; üzerine yazılmadı")
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".package-", suffix=".html", dir=out.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(html)
        os.replace(tmp, out)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="WP05 panelini tek dosyalı HTML olarak paketler.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="çıktı dosyası")
    args = parser.parse_args(argv)
    try:
        html = build()
        write(html, args.out)
    except PackageError as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 1
    size = len(html.encode("utf-8"))
    print(f"{args.out} yazıldı ({size} bayt)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
