"""What the documentation says about running the portal is what the code does: the table of tasks
(docs/PROVOZ.md, section Úlohy) and the environment variables."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "PROVOZ.md"


def _doc_rows() -> dict[str, tuple[str, str]]:
    """Task -> (schedule, command) from the table under „### Úlohy“."""
    section = DOC.read_text(encoding="utf-8").split("\n### Úlohy\n", 1)[1].split("\n##", 1)[0]
    rows = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4 or not cells[0].startswith("`"):
            continue
        rows[cells[0].strip("`")] = (cells[1].strip("`"), cells[3].strip("`"))
    return rows


def test_every_task_is_documented_with_its_schedule_and_command():
    from petka.beh import ulohy
    assert _doc_rows() == {u.name: (u.rozvrh, " ".join(u.prikaz)) for u in ulohy.VSECHNY} \
        | {"hlidac": (ulohy.HLIDAC_ROZVRH, "hlidac")}


# --- the environment -------------------------------------------------------------------------

def _read_variables() -> set[str]:
    """Every environment variable src/ reads: os.environ, `env` of petka.llm, names in a tuple."""
    out = set()
    for f in (ROOT / "src").rglob("*.py"):
        text = f.read_text(encoding="utf-8")
        out |= set(re.findall(r"""\benv(?:iron)?(?:\.(?:get|pop)\(|\[)["']([A-Z][A-Z0-9_]+)["']""", text))
        for names in re.findall(r"environ\.get\(k[^)]*\) for k in \(([^)]*)\)", text):
            out |= set(re.findall(r'"([A-Z_]+)"', names))
    return out


def test_every_variable_is_documented():
    names = _read_variables()
    assert {"PUBLIC_URL", "LLM_MODEL", "NDIC_URL", "ADMIN_TOKEN"} <= names            # the search finds them
    doc = (ROOT / "docs" / "NASAZENI.md").read_text(encoding="utf-8")
    assert not sorted(n for n in names if f"`{n}" not in doc)


def test_the_example_env_has_only_what_something_reads():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    compose = "".join((ROOT / f).read_text(encoding="utf-8") for f in ("docker-compose.yml", "docker-compose.https.yml"))
    offered = set(re.findall(r"^#?\s?([A-Z][A-Z0-9_]+)=", text, re.M))
    assert "DB_PASSWORD" in offered and not offered - _read_variables() - set(re.findall(r"\$\{([A-Z_]+)", compose))
