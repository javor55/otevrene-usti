"""The documentation stays true: links lead somewhere, the list of commands matches the code."""

import importlib.util
import re
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[1]
# UPSTREAM-README.md is the original project's, kept as it was
DOCS = [p for p in (*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"), *(ROOT / "priklady").glob("*.md"))
        if p.name != "UPSTREAM-README.md"]


def _anchor(heading: str) -> str:
    """GitHub's id of a heading."""
    return re.sub(r"[^\w\- ]", "", re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", heading).strip().lower()).replace(" ", "-")


def _without_code(p: Path) -> str:
    return re.sub(r"^```.*?^```", "", p.read_text(encoding="utf-8"), flags=re.S | re.M)


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: str(p.relative_to(ROOT)))
def test_links_lead_to_files_and_headings(doc):
    bad = []
    for link in re.findall(r"\]\(<?([^)\s>]+)>?\)", re.sub(r"`[^`\n]*`", "", _without_code(doc))):
        if re.match(r"[a-z]+:|/", link):
            continue
        name, _, anchor = unquote(link).partition("#")
        target = (doc.parent / name).resolve() if name else doc
        if not target.exists():
            bad.append(link)
        elif anchor and target.suffix == ".md" and \
                anchor not in map(_anchor, re.findall(r"^#+ (.+)$", _without_code(target), re.M)):
            bad.append(link)
    assert not bad, bad


def test_the_list_of_commands_is_current():
    spec = importlib.util.spec_from_file_location("prikazy", ROOT / "scripts" / "prikazy.py")
    prikazy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prikazy)
    assert (ROOT / "docs" / "PRIKAZY.md").read_text(encoding="utf-8") == prikazy.text(), \
        "uv run python scripts/prikazy.py > docs/PRIKAZY.md"


def test_the_readme_names_every_section_the_portal_has():
    from petka.sections import ALL
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert not [s.title for s in ALL if s.status == "live" and s.slug != "zdroje" and s.title not in readme]


def test_the_code_mentions_only_documents_that_exist():
    files = [p for d in ("src", "scripts", "deploy", "migrations", "config") for p in (ROOT / d).rglob("*")
             if p.suffix in (".py", ".sql", ".yaml", ".yml", ".html", ".sh", ".js", ".css")]
    bad = {(str(p.relative_to(ROOT)), m) for p in [*files, ROOT / "Dockerfile", ROOT / ".env.example"]
           for m in re.findall(r"(?<![\w/-])docs/[\w./-]*\.(?:md|pdf|html)", p.read_text(encoding="utf-8"))
           if not (ROOT / m).exists()}
    assert not bad


def test_every_document_is_in_the_signpost():
    for d in (ROOT / "docs", ROOT / "docs" / "archiv"):
        text = (d / "README.md").read_text(encoding="utf-8")
        assert not [p.name for p in d.iterdir() if p.name != "README.md" and f"]({p.name}" not in text]
