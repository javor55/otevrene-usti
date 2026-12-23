"""deploy/ (what runs when) and docs/DATA-SOURCES.md (section Joby) describe the same jobs."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy"
DOC = ROOT / "docs" / "DATA-SOURCES.md"


def _manifests():
    kust = yaml.safe_load((DEPLOY / "kustomization.yaml").read_text())
    for name in kust["resources"]:
        yield from (d for d in yaml.safe_load_all((DEPLOY / name).read_text()) if d)


def _cronjobs() -> dict[str, dict]:
    return {d["metadata"]["name"]: d for d in _manifests() if d["kind"] == "CronJob"}


def _raw_command(cronjob: dict) -> str:
    cmd = cronjob["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]["command"]
    line = cmd[-1] if cmd[0] == "sh" else " ".join(cmd)
    return re.sub(r"^(sleep \d+; )?(exec )?usneseni ", "", line)


def _command(cronjob: dict) -> str:
    """The command the job runs in the end: `beh <task>` runs the task's command (petka.beh)."""
    from petka.beh.ulohy import BY_NAME
    line = _raw_command(cronjob)
    if line.startswith("beh "):
        return " ".join(BY_NAME[line.split()[1]].prikaz)
    return line


def _doc_rows() -> dict[str, tuple[str, str]]:
    """CronJob -> (schedule, command) from the table under „## Joby“."""
    text = DOC.read_text()
    section = text.split("\n## Joby\n", 1)[1].split("\n## ", 1)[0]
    rows = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4 or not cells[0].startswith("`"):
            continue
        rows[cells[0].strip("`")] = (cells[1].strip("`"), cells[3].strip("`"))
    return rows


def test_every_cronjob_is_documented_and_every_row_exists():
    assert set(_cronjobs()) == set(_doc_rows())


def test_documented_schedule_and_command_match():
    rows = _doc_rows()
    for name, cj in _cronjobs().items():
        assert rows[name] == (cj["spec"]["schedule"], _command(cj)), name


def test_base_is_cluster_neutral():
    for d in _manifests():
        assert "namespace" not in d["metadata"], d["metadata"]["name"]
        assert d["kind"] != "Secret"
        spec = d["spec"]
        pod = spec["jobTemplate"]["spec"]["template"]["spec"] if d["kind"] == "CronJob" else spec["template"]["spec"]
        if d["kind"] == "CronJob":
            assert spec["timeZone"] == "Europe/Prague"
            assert spec["concurrencyPolicy"] == "Forbid"
        for c in pod["containers"]:
            assert c["image"] == "app-image", "the overlay pins the image"
            for e in c.get("env", []):
                assert "value" not in e or "$(" in e["value"], f"{c['name']}: {e['name']} hard-coded"


def test_every_task_runs_through_beh_and_is_registered():
    """One way for all: each CronJob but the watchdog is `usneseni beh <its own name>`, and the
    registry (petka/beh/ulohy.py: gap, notification rule) knows exactly these tasks, besides the
    configured sources (`zdroj-<id>`), which `petka scheduler --jen-zdroje` runs."""
    from petka.beh.ulohy import BY_NAME
    jobs = {n: cj for n, cj in _cronjobs().items() if n != "hlidac"}
    for name, cj in jobs.items():
        assert _raw_command(cj) == f"beh {name}", name
        env = {e["name"] for e in cj["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]["env"]}
        assert {"DATABASE_URL", "SENTRY_DSN", "NTFY_URL"} <= env, name
    assert set(jobs) == {n for n in BY_NAME if not n.startswith("zdroj-")}
    assert _raw_command(_cronjobs()["hlidac"]) == "hlidac"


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
