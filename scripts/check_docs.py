"""Check local Markdown links in the repository's contributor documentation."""

import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
REQUIRED_DOCS = (
    Path("README.md"),
    Path("DEMO_RUNBOOK.md"),
    Path("viewer/README.md"),
    *(Path("engine") / name / "TESLIM.md" for name in ("security", "sim", "mission", "crypto")),
    Path("CONTRIBUTING.md"),
    Path("AGENTS.md"),
    Path("docs/development.md"),
    Path("docs/contract.md"),
    Path(".github/pull_request_template.md"),
)
FENCED_BLOCK = re.compile(r"(?ms)^`{3,}[^\n]*\n.*?^`{3,}\s*$")
INLINE_LINK = re.compile(r"\[[^\]\n]+\]\(([^\s)]+)\)")
HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$", re.MULTILINE)


def markdown_anchors(source):
    anchors = set()
    for heading in HEADING.findall(FENCED_BLOCK.sub("", source)):
        slug = re.sub(r"[^\w\s-]", "", heading.lower()).replace(" ", "-")
        candidate = slug
        index = 1
        while candidate in anchors:
            candidate = f"{slug}-{index}"
            index += 1
        anchors.add(candidate)
    return anchors


def check_document(root, relative_path):
    source = root / relative_path
    if not source.is_file():
        return [f"{relative_path}: file missing"]

    errors = []
    markdown = FENCED_BLOCK.sub("", source.read_text(encoding="utf-8"))
    for link in INLINE_LINK.findall(markdown):
        url = urlsplit(link)
        if url.scheme or url.netloc:
            continue

        target = (source.parent / unquote(url.path)).resolve() if url.path else source.resolve()
        if not target.is_relative_to(root):
            errors.append(f"{relative_path}: link leaves repository: {link}")
        elif not target.exists():
            errors.append(f"{relative_path}: link target missing: {link}")
        elif url.fragment and target.suffix.lower() == ".md":
            target_text = target.read_text(encoding="utf-8")
            if unquote(url.fragment) not in markdown_anchors(target_text):
                errors.append(f"{relative_path}: heading anchor missing: {link}")

    return errors


def main():
    errors = [error for path in REQUIRED_DOCS for error in check_document(ROOT, path)]
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1

    print(f"Documentation checks passed ({len(REQUIRED_DOCS)} files).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
