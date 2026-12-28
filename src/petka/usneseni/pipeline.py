"""Steps from the published PDF to stored parse/enrich results, and the agent workflow.

`fetch` indexes and downloads; `process` runs parse + enrich through `petka.llm` (API or CLI);
`agent_prepare_*` / `agent_accept_*` let a Claude Code subagent do the LLM part by hand:
it reads the prepared prompt files, writes JSON into work/<id>/, and `accept` validates it
exactly like `process` would before storing it.
"""

import datetime as dt
import json
import logging
import subprocess
import tempfile
from pathlib import Path

import httpx

from . import build as builder
from . import enrich as enricher
from . import parse as parser
from . import scrape, store
from .parse import number_lines

log = logging.getLogger(__name__)
WORK = store.ROOT / "work" / "usneseni"


# --- fetch -------------------------------------------------------------------------------

def pdf_text(pdf: bytes) -> str:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "doc.pdf"
        p.write_bytes(pdf)
        return subprocess.run(["pdftotext", "-layout", str(p), "-"], capture_output=True,
                              text=True, check=True).stdout


def since() -> dt.date | None:
    """`sekce.usneseni.od`: meetings before this date are left out (a new portal needn't take, and
    pay the model for, ten years of history at once). Without it everything the pages list."""
    from .. import config
    v = (getattr(config.get().sekce.get("usneseni"), "model_extra", None) or {}).get("od")
    return dt.date.fromisoformat(str(v)) if v else None


MAX_DOWNLOAD_FAILS = 3      # documents in a row that don't download: the organ's web is down, the rest waits


def fetch(only: str | None = None, force: bool = False, failures: list[str] | None = None) -> list[str]:
    """Index the organs' pages, download new/changed PDFs, extract text. Returns changed ids.

    Every organ on its own: one whose web is down keeps what is known of it and the others go on.
    What failed is added to `failures`. The index is saved after each organ, so a run cut short
    does not download everything again."""
    from .. import config
    failures = failures if failures is not None else []
    known = store.sources()
    by_url = {d["url"]: d for d in known}
    of = lambda organ: [d for d in known if (d.get("organ") or d["body"]) == organ]      # noqa: E731
    organs = [o for o in config.get().organy if o.zapisy]
    changed, done = [], {}
    od = since()
    with scrape.client() as http:
        for o in organs:
            try:
                docs = [d for d in scrape.index_organ(http, o) if not od or d.date is None or d.date >= od]
            except Exception as e:
                log.warning("%s: index failed: %s", o.id, e)
                failures.append(f"{o.id}: stránka s usneseními nejde načíst ({_short(e)}), zůstává dosavadních "
                                f"{len(of(o.id))} dokumentů")
                done[o.id] = of(o.id)
                continue
            out, fails = [], 0
            for d in docs:
                rec = {"id": d.meeting_id, "body": d.body, "organ": d.organ, "year": d.year, "url": d.url,
                       "title": d.title, "number": d.number, "kind": d.kind,
                       "date": d.date.isoformat() if d.date else None,
                       "is_attachment": d.is_attachment}
                old = by_url.get(d.url, {})
                for k in ("sha256", "fetched_at", "needs_transcription"):
                    if k in old:
                        rec[k] = old[k]
                out.append(rec)
                if rec["is_attachment"] or rec["id"] is None or (only and rec["id"] != only) \
                        or fails == MAX_DOWNLOAD_FAILS:
                    continue
                try:
                    if _download(http, rec, force):
                        changed.append(rec["id"])
                    fails = 0
                except (httpx.HTTPError, subprocess.CalledProcessError) as e:    # an error page instead of a PDF too
                    # it stays without a fingerprint: the next run tries again
                    fails += 1
                    failures.append(f"{rec['id']}: PDF nejde stáhnout ({_short(e)})")
                    if fails == MAX_DOWNLOAD_FAILS:
                        failures.append(f"{o.id}: web neodpovídá, zbylé dokumenty počkají na další běh")
            if not fails:
                store.zapis_stazeno(o.id)
            done[o.id] = out
            store.save_sources([d for p in organs for d in done.get(p.id, of(p.id))])
    out = [d for o in organs for d in done[o.id]]
    if not out:
        raise RuntimeError("empty index: " + "; ".join(failures))
    store.save_sources(out)
    return changed


def _short(e: Exception) -> str:
    """The reason in a few words: „HTTP 502“, „ConnectTimeout“."""
    r = getattr(e, "response", None)
    return f"HTTP {r.status_code}" if r is not None else (str(e) or type(e).__name__).splitlines()[0][:150]


def _download(http, rec: dict, force: bool) -> bool:
    """The PDF of one meeting and its text, if they are not here yet; True when the document is new."""
    pdf_path = store.DATA / "pdf" / f"{rec['id']}.pdf"
    # also fills in archive copies missing on a fresh volume (no re-extraction then)
    if not (force or "sha256" not in rec or not store.text_path(rec["id"]).exists() or not pdf_path.exists()):
        return False
    pdf, sha = scrape.download(http, rec["url"])
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(pdf)
    if sha == rec.get("sha256") and store.text_path(rec["id"]).exists():
        return False
    txt = pdf_text(pdf)
    rec["needs_transcription"] = len("".join(txt.split())) < 300
    if not rec["needs_transcription"]:
        store._write(store.text_path(rec["id"]), txt)
    rec["sha256"] = sha
    rec["fetched_at"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    log.info("fetched %s", rec["id"])
    return True


def source(mid: str) -> dict:
    for d in store.sources():
        if d["id"] == mid:
            return d
    raise KeyError(mid)


def meeting_ids() -> list[str]:
    return sorted({d["id"] for d in store.sources() if d["id"] and not d["is_attachment"]})


# --- build from stored results -------------------------------------------------------------

def meeting(mid: str) -> builder.Meeting | None:
    p = store.extracted(mid, "parse")
    if not p:
        return None
    ov = store.override(mid)
    m = builder.build(source(mid), store.text(mid), p["result"],
                      accepted_issues=frozenset(ov.get("accept", [])))
    if m.id != mid:
        m.issues.append(builder.Issue("error", "id-mismatch", f"built {m.id} from {mid}"))
    return m


# --- automatic processing (API or claude -p) ------------------------------------------------

def cislo(key: str) -> str | None:
    """The resolution number of an organ whose documents have no votes (`zapisy.cislo`); `key`:
    the organ's id, or its type zmo | rmo for sources indexed before organs had ids."""
    from . import organy
    o = organy.get(key) or organy.organ(key)
    return o.zapisy.cislo if o and o.zapisy and o.zapisy.cislo else None


def can_enrich() -> bool:
    """Is a model at hand for the derived descriptions? (an API key, or the CLI backend)"""
    from .. import llm
    return llm.available()


def prerozdel() -> list[str]:
    """Documents split by an older version of the rules are split again (no model); returns those that came out
    otherwise. Descriptions stay unless a resolution was added or left out: then the next processing asks for them."""
    zmenene = []
    for mid in meeting_ids():
        p = store.extracted(mid, "parse")
        if not p or p.get("via") != "plain" or p["version"] == parser.PLAIN_VERSION:
            continue
        src = source(mid)
        if not (plain := cislo(src.get("organ") or src["body"])):
            continue
        novy = parser.plain(store.text(mid), src, plain)
        store.save_extracted(mid, "parse", parser.PLAIN_VERSION, novy, "plain")
        if novy["resolutions"] != p["result"]["resolutions"]:
            zmenene.append(mid)
        popis = store.extracted(mid, "enrich")
        if popis and sorted(r["number"] for r in popis["result"]["resolutions"]) != sorted(r["number"] for r in novy["resolutions"]):
            (store.DATA / "extracted" / f"{mid}.enrich.json").unlink()
    return zmenene


def process(mid: str, via: str, enrich: bool = True) -> builder.Meeting:
    """Parse (a document without votes: split by its numbers, no model) and enrich one meeting."""
    src = source(mid)
    plain = cislo(src.get("organ") or src["body"])
    if src.get("needs_transcription") and not store.text_path(mid).exists():
        from .. import llm
        store._write(store.text_path(mid), llm.default().transcribe_pdf(store.DATA / "pdf" / f"{mid}.pdf"))
    if not store.extracted(mid, "parse"):
        if plain:
            store.save_extracted(mid, "parse", parser.PLAIN_VERSION, parser.plain(store.text(mid), src, plain), "plain")
        else:
            store.save_extracted(mid, "parse", parser.PROMPT_VERSION, parser.parse(store.text(mid)), via)
    m = meeting(mid)
    if enrich and not store.extracted(mid, "enrich"):
        lines, _ = number_lines(store.text(mid))
        result = enricher.uprav(m, enricher.enrich(m, lines))
        problems = enricher.check(m, result)
        if problems:
            raise RuntimeError(f"{mid} enrich: {problems}")
        store.save_extracted(mid, "enrich", enricher.PROMPT_VERSION, result, via)
    return m


# --- subagent workflow --------------------------------------------------------------------

def agent_prepare_parse(mid: str) -> Path:
    w = WORK / mid
    w.mkdir(parents=True, exist_ok=True)
    _, numbered = number_lines(store.text(mid))
    (w / "numbered.txt").write_text(numbered + "\n")
    (w / "parse-system.md").write_text(parser.SYSTEM)
    (w / "parse-schema.json").write_text(json.dumps(parser.SCHEMA, ensure_ascii=False, indent=1))
    return w


def agent_accept_parse(mid: str) -> tuple[bool, str]:
    w = WORK / mid
    result = json.loads((w / "parse.json").read_text())
    errs = validate_schema(result, parser.SCHEMA)
    if errs:
        return False, "schema errors:\n" + "\n".join(errs[:30])
    ov = store.override(mid)
    m = builder.build(source(mid), store.text(mid), result,
                      accepted_issues=frozenset(ov.get("accept", [])))
    report = summarize(m)
    if m.status != "ok":
        return False, report
    store.save_extracted(mid, "parse", parser.PROMPT_VERSION, result, "agent")
    return True, report


def agent_prepare_enrich(mid: str) -> Path:
    m = meeting(mid)
    if m is None:
        raise RuntimeError("accept the parse first")
    w = WORK / mid
    lines, _ = number_lines(store.text(mid))
    (w / "enrich-system.md").write_text(enricher.system())
    (w / "enrich-schema.json").write_text(json.dumps(enricher.SCHEMA, ensure_ascii=False, indent=1))
    (w / "enrich-input.txt").write_text(enricher.payload(m, lines))
    return w


def agent_accept_enrich(mid: str) -> tuple[bool, str]:
    m = meeting(mid)
    result = json.loads((WORK / mid / "enrich.json").read_text())
    errs = validate_schema(result, enricher.SCHEMA) + enricher.check(m, result)
    if errs:
        return False, "\n".join(errs[:30])
    store.save_extracted(mid, "enrich", enricher.PROMPT_VERSION, result, "agent")
    return True, f"{len(result['resolutions'])} resolutions enriched"


def summarize(m: builder.Meeting) -> str:
    out = [f"{m.id}: {m.status}; {len(m.resolutions)} resolutions, {len(m.votes)} votes"]
    st = {}
    for v in m.votes:
        st[v["ballots_status"]] = st.get(v["ballots_status"], 0) + 1
    out.append(f"ballots: {st}")
    rs = {}
    for r in m.resolutions:
        rs[r["status"]] = rs.get(r["status"], 0) + 1
    out.append(f"resolution status: {rs}")
    for i in m.issues:
        out.append(f"  [{i.severity}] {i.code} (line {i.line}): {i.message}")
    if m.model_notes:
        out.append("model notes: " + " | ".join(m.model_notes))
    return "\n".join(out)


def validate_schema(obj, schema: dict) -> list[str]:
    import jsonschema

    v = jsonschema.Draft202012Validator(schema)
    return [f"{'/'.join(map(str, e.absolute_path))}: {e.message}" for e in v.iter_errors(obj)]
