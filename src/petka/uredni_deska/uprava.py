"""A person corrects the text of a card (/admin/deska/<id>/upravit, docs/ZLEPSENI.md, 33).

Only what people read is in the form; the map, signs and pictures stay as they are. The card remembers
that a person edited it: readers see it, and the language model no longer rewrites it
(digest.improve leaves cards with a green light, digest.auto those that were scored)."""

import datetime as dt
import hashlib
import json

from . import digest as digests
from .cards import CardStore

FAKTU = 8                        # digest.SCHEMA: at most so many facts on a card
MEZE = {"headline": 160, "summary": 1500, "where": 300, "affects": 500, "period_text": 200, "action_what": 200, "action_how": 500}
NAZVY = {"headline": "Nadpis", "summary": "Shrnutí", "where": "Kde", "affects": "Koho se to týká", "period_text": "Kdy slovy",
         "action_what": "Co se dá udělat", "action_how": "Jak na to"}


class Chyba(ValueError):
    """What is wrong with the form: [(field, sentence)]."""

    def __init__(self, chyby: list[tuple[str, str]]):
        super().__init__("; ".join(t for _, t in chyby))
        self.chyby = chyby


class Zmeneno(Exception):
    """Somebody else (or a task) changed the card meanwhile."""


def najdi(nid: str, store: CardStore | None = None) -> dict | None:
    """The card to edit: the published one, else a waiting draft; never a delivery (its text is fixed)."""
    store = store or CardStore()
    d = store.read(nid, published=True) or store.read(nid)
    return d if d and d.get("status") in ("published", "draft") and d.get("cluster") != "doruceni" else None


def otisk(d: dict) -> str:
    return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def hodnoty(d: dict) -> dict:
    """The form's values of a card."""
    p, a = d.get("period") or {}, d.get("action") or {}
    return {**{k: d.get(k) or "" for k in ("headline", "summary", "where", "affects")},
            "period_from": p.get("from") or "", "period_to": p.get("to") or "", "period_text": p.get("text") or "",
            "action_what": a.get("what") or "", "action_deadline": a.get("deadline") or "", "action_how": a.get("how") or "",
            "facts": [(f["label"], f["value"]) for f in d.get("facts") or []]}


def z_formulare(form) -> dict:
    """The form's values as sent (starlette FormData), tidied."""
    v = {k: " ".join(str(form.get(k) or "").split()) for k in (*MEZE, "period_from", "period_to", "action_deadline")}
    v["facts"] = [(" ".join(a.split()), " ".join(b.split())) for a, b in zip(form.getlist("fakt_nazev"), form.getlist("fakt_hodnota"))]
    return v


def _zkontroluj(v: dict) -> None:
    chyby = [(k, f"{NAZVY[k]}: nejvýš {n} znaků, teď jich je {len(v[k])}.") for k, n in MEZE.items() if len(v[k]) > n]
    chyby += [(k, f"{NAZVY[k]}: tohle pole nesmí být prázdné.") for k in ("headline", "summary") if not v[k]]
    dny = {}
    for k, nazev in (("period_from", "Platí od"), ("period_to", "Platí do"), ("action_deadline", "Lhůta")):
        try:
            dny[k] = dt.date.fromisoformat(v[k]) if v[k] else None
        except ValueError:
            chyby.append((k, f"{nazev}: tohle není datum."))
    if dny.get("period_from") and dny.get("period_to") and dny["period_from"] > dny["period_to"]:
        chyby.append(("period_to", "Platí do: konec je dřív než začátek."))
    if not v["action_what"] and (v["action_deadline"] or v["action_how"]):
        chyby.append(("action_what", "Co se dá udělat: doplňte, nebo smažte i lhůtu a postup."))
    if any(bool(a) != bool(b) for a, b in v["facts"]):
        chyby.append(("facts", "Další údaje: každý potřebuje název i hodnotu."))
    if len([1 for a, _ in v["facts"] if a]) > FAKTU or any(len(a) > 60 or len(b) > 400 for a, b in v["facts"]):
        chyby.append(("facts", f"Další údaje: nejvýš {FAKTU}, název do 60 a hodnota do 400 znaků."))
    if chyby:
        raise Chyba(chyby)


def uprav(d: dict, v: dict) -> dict:
    """The card with the form's values."""
    _zkontroluj(v)
    stare = hodnoty(d)
    kdy = v["period_text"]
    if kdy == stare["period_text"] and (v["period_from"], v["period_to"]) != (stare["period_from"], stare["period_to"]):
        kdy = ""                 # the words said the old dates, and the page prefers the words
    out = {**d, "headline": v["headline"], "summary": v["summary"], "where": v["where"] or None, "affects": v["affects"] or None,
           "period": {"from": v["period_from"] or None, "to": v["period_to"] or None, "text": kdy or None},
           "action": {"what": v["action_what"], "deadline": v["action_deadline"] or None, "how": v["action_how"] or None}
           if v["action_what"] else None,
           "facts": [{"label": a, "value": b} for a, b in v["facts"] if a]}
    return out


def uloz(nid: str, v: dict, otisk_: str, kdo: str, vydat: bool = False, store: CardStore | None = None) -> str:
    """Store the edited card; returns its status. A published one is changed on the web at once."""
    store = store or CardStore()
    d = najdi(nid, store)
    if d is None or otisk(d) != otisk_:
        raise Zmeneno
    novy = uprav(d, v)
    q = {**(novy.get("quality") or {}), "edited_by_person": True}
    if d["status"] == "published":
        q |= {"level": "spolehlive", "issues": [], "approved_by_person": True}
        novy["approved_by"], novy["reviewed_by"] = kdo, "clovek"
    elif not q.get("level"):     # not scored yet: without a level the task would write the card anew
        q |= {"level": "pozor", "issues": ["Text upravil člověk, karta čeká na vydání."]}
    novy["quality"] = q
    novy["edited_at"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    store.write(novy)
    if vydat and novy["status"] == "draft":
        store.publish(nid, None, "clovek", kdo)
        return "published"
    return novy["status"]


def nacti() -> None:
    """The database in line with the cards at once."""
    from .. import db
    with db.pool().connection() as conn, conn.transaction():
        digests.load(conn)
