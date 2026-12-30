"""The front page and the street pages. The obvod is the request's (petka.obvody).

    /                    a street search, „Aktuálně“ (closures and the board's notices that name
                         a street, on one map), the newest records of the sources, the sections
    /verejny-prostor/ulice?q=<name>   the search: one street goes straight to its page, more are listed
    /verejny-prostor/ulice/<slug>     one street: decisions, notices, closures, records, map, everything dated
"""

import datetime as dt
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from .. import config, db, nav, obvody
from ..sections import enabled as SECTION_ON
from ..spolecne import slova as cw
from ..usneseni import queries as uq
from ..uredni_deska import queries as dq
from ..web.render import tpl
from .. import akce
from ..spolecne import cas
from ..vypadky import nastaveni as vypadky_n, polozky as vypadky_p
from ..terminy import nejblizsi
from . import feed, push, queries as q, streets as st

pages = APIRouter(include_in_schema=False)
TZ = ZoneInfo(config.get().portal.casove_pasmo)


def _now() -> dt.datetime:
    """Local time without a zone."""
    return dt.datetime.now(TZ).replace(tzinfo=None)


def _today() -> dt.date:
    return _now().date()


def _names(obvod: str) -> dict[str, str]:
    return {s.slug: s.name for s in st.streets(obvod).values()}


# --- the front page ---------------------------------------------------------------------------

def every_name(request: Request, slug: str) -> str:
    return _names(request.state.obvod.id).get(slug, "")


def _street_closures(obvod: str, name: str, today: dt.date) -> list[dict]:
    """The closures naming the street that go on now or start within a week (_closures' marks)."""
    from ..uzavirky import queries as uzq
    return [m for m in _closures(obvod, today) if uzq.names(m["closure"], name)]


def _closures_known() -> bool:
    """Has the portal ever downloaded the closures? If not, a page mustn't say there are none."""
    from ..uzavirky import queries as uzq
    try:
        return uzq.checked() is not None
    except Exception:
        return False


def _closures(obvod: str, today: dt.date) -> list[dict]:
    """The obvod's closures from NDIC (petka.uzavirky) as the front page's traffic marks: those
    going on and those starting within a week, each on the middle of its stretch, linked to its
    place on the Uzavírky page. A database without them (a test, a new obvod) is no closures."""
    from shapely.geometry import shape
    from ..obvody import ObvodFilter
    from ..uzavirky import queries as uzq
    try:
        now = dt.datetime.now(TZ)
        cs = uzq.closures(uzq.rows(ObvodFilter.only(obvod), now), now)
    except Exception:
        return []
    out = []
    for c in cs:
        if not c.geometry or (c.starts and c.starts.astimezone(TZ).date() > today + dt.timedelta(days=q.WEEK)):
            continue
        g = shape(c.geometry)
        p = g.interpolate(0.5, normalized=True) if g.geom_type in ("LineString", "MultiLineString") else g.representative_point()
        a = c.starts.astimezone(TZ).date() if c.starts else None
        b = c.ends.astimezone(TZ).date() if c.ends else None
        when = q.period(a, b) if a or b else ""
        out.append({"id": f"uz{len(out)}", "nid": None, "href": f"/verejny-prostor/uzavirky#uz-{c.id}", "kind": "doprava",
                    "traffic": True, "street": c.place, "what": c.what, "when": when, "closure": c, "closed": c.closed,
                    "source": "Uzavírka" if c.closed else "Dopravní omezení",
                    "label": f"{'Uzavírka' if c.closed else 'Dopravní omezení'}: {c.place}, {c.what}" + (f", {when}" if when else ""),
                    "box": q.short_until(a, b, today) if b else "", "lng": round(p.x, 6), "lat": round(p.y, 6), "date": a,
                    "order": (bool(a and a > today), a if a and a > today else (b or dt.date.max))})
    return out


def _seats(unit: str) -> int:
    """The seats of the unit's largest body (its zastupitelstvo; the rada is smaller)."""
    return max((o.mandatu for o in config.get().organy if o.jednotka == unit), default=0)


NEWS = 6                # the front page's newest records of the sources


def _news(request: Request) -> list[dict]:
    """The newest records of the configured sources (petka.zdroje, /novinky); none without them."""
    if not any(z.zapnuto for z in config.get().zdroje):
        return []
    from ..zdroje.web import novinky
    try:
        return novinky(obvody.ObvodFilter.only(request.state.obvod.id), deska=False)[:NEWS]
    except Exception:
        return []


def _source_links() -> list[tuple[str, str | None]]:
    """What the portal draws from, for the front page: (name, link) of the live sections and of the
    configured sources. A name behind which are more places leads to their part of /zdroje, one with
    a single place to its original page."""
    from ..sections import BY_SLUG
    from ..uzavirky.source import settings as ndic
    from ..zdroje.prehled import stranka
    names = {"usneseni": ("Zápisy z jednání", "/zdroje#usneseni"), "uredni-deska": ("Úřední deska", "/zdroje#uredni-desky"),
             "uzavirky": ("Dopravní informace", None), "rozpocet": ("Rozpočet", None),
             "mista": ("OpenStreetMap", None), "ulice": ("RÚIAN", None)}
    out = []
    for slug, (label, url) in names.items():
        s = BY_SLUG.get(slug)
        if s is None or s.status != "live" or (slug == "uzavirky" and not ndic()):     # no access, no data
            continue
        if url and not SECTION_ON("zdroje"):
            url = s.path
        out.append((label, url or (s.sources[0][1] if s.sources else None)))
    return out + [(z.nazev, stranka(z)) for z in config.get().zdroje if z.zapnuto]


def _info(obvod: str, names: dict, closures: list[dict]) -> dict:
    """The right side of each link row: one number and what it counts, the same shape everywhere."""
    out = {"/verejny-prostor/ulice": (q.thousands(len(names)), "ulic obvodu" if obvod in obvody.TOWN_BY_ID else "ulic")}
    try:
        ustats = uq.stats()
        out["/radnice/usneseni"] = (q.thousands(ustats["resolutions"]), "usnesení")
    except Exception:
        pass
    if seats := _seats(obvod):
        out["/radnice/zastupitele"] = (str(seats), "zastupitelů")
    try:
        out["/radnice/uredni-deska"] = (q.thousands(dq.stats()["posted_vlastni"]), "oznámení visí")
    except Exception:
        pass
    n = sum(1 for m in closures if not m["order"][0])
    out["/verejny-prostor/uzavirky"] = (str(n), cw.plural(n, "uzavírka platí", "uzavírky platí", "uzavírek platí"))
    return out


def home(request: Request):
    today = _today()
    obvod = request.state.obvod.id
    every = st.streets(obvod)
    names = {s.slug: s.name for s in every.values()}
    try:
        marks = q.board_marks(q.place_notices(), every, today)
    except Exception:
        marks = []
    closures = _closures(obvod, today)
    marks += closures
    traffic = sorted((m for m in marks if m["traffic"]), key=lambda m: m["order"])
    board = [m for m in marks if not m["traffic"]][:12]
    areas = [(g.label, g.items) for g in nav.SHOWN if g.items]
    data = {"marks": [{k: m.get(k) for k in ("id", "nid", "href", "kind", "traffic", "street", "what", "when", "label", "lng", "lat")}
                      for m in marks]}
    return tpl.TemplateResponse(request, "ulice/home.html", {
        "today": today, "names": names, "miss": request.query_params.get("ulice", "").strip()[:80],
        "areas": areas, "info": _info(obvod, names, closures), "sources": _source_links(),
        "traffic": traffic, "board": board, "has_other": bool(board), "news": _news(request),
        "terminy": nejblizsi(obvody.ObvodFilter.only(obvod)) if SECTION_ON("uredni-deska") else [],
        "akce": akce.nejblizsi(obvody.ObvodFilter.only(obvod)) if SECTION_ON("zdroje") else [], "akt": data,
        "vypadek": vypadky_p.pruh(_vypadky(obvod), cas.dnes()),
    })


# --- streets ----------------------------------------------------------------------------------

@pages.get("/verejny-prostor/ulice", response_class=HTMLResponse)
def search(request: Request, q: str = "", z: str = ""):
    """The Ulice page: the search and every street of the obvod. A search from the front page
    (z=uvod) that finds nothing goes back there with the hint under its field."""
    names = _names(request.state.obvod.id)
    query = q.strip()
    found = st.find(query, names) if query else []
    if len(found) == 1:
        return RedirectResponse(f"/verejny-prostor/ulice/{found[0]}", status_code=303)
    if query and not found and z == "uvod":
        return RedirectResponse(f"/?ulice={quote_plus(query)}#hledat", status_code=303)
    every = sorted(names.items(), key=lambda kv: st.fold(kv[1]))
    return tpl.TemplateResponse(request, "ulice/hledat.html", {
        "query": query, "found": [(s, names[s]) for s in found], "names": names, "every": every,
        "miss": query if query and not found else ""})


DETAILS = ("usneseni", "deska", "uzavirky", "zadny")     # the tiles' panels; zadny: all closed
RECORD_DAYS = 365       # how far back a street's records of the sources reach


@pages.get("/verejny-prostor/ulice/{slug}", response_class=HTMLResponse)
def street(request: Request, slug: str, radky: str = "", detail: str = "", cp: str = ""):
    """One street: three tiles (the decisions, the board, the closures) over one panel (?detail=
    the open one, without JS), „Na mapě“ (the map of the street and what is known about it, the
    list beside it; ?radky=vse everything), „Služby u vás“ (petka.okoli; ?cp= a house number) and links to the rest."""
    today = _today()
    obvod = request.state.obvod.id
    every = st.streets(obvod)
    s = every.get(slug)
    if not s:
        raise HTTPException(404)
    names = {x.slug: x.name for x in every.values()}
    res, n_res = _safe(q.resolutions, s.name, names.values()) or ([], 0)
    marks = _safe(lambda: q.board_marks(q.place_notices(), {slug: s}, today, names=names.values())) or []
    closures = _street_closures(obvod, s.name, today)
    for m in closures:
        m["id"] = f"u{m['id']}"
        lng, lat = q.point_on(s.geometry) if s.geometry else (m["lng"], m["lat"])
        if not _near(m, s.geometry):
            m["lng"], m["lat"] = lng, lat
    records = _safe(_records, s.name, today, names.values()) or []
    udalosti = _safe(akce.v_ulici, s.name, obvody.ObvodFilter.only(obvod)) or []
    mista = _mista(s.geometry)
    notice_rows = [q.notice_row(m, today) for m in marks]
    closure_rows = [q.closure_row(m, today) for m in closures]
    rows = q.rows([q.resolution_row(r, today) for r in res], notice_rows, closure_rows,
                  [q.record_row(r, today) for r in records], [q.event_row(a, today) for a in udalosti])
    radky = radky if radky in {k for k, _, _ in q.VIEWS} else ""
    shown = q.view(rows, radky, today)
    keys = {r["key"] for r in shown}
    shown_marks = [m for m in marks + closures if f"d{m['id']}" in keys]
    mapped = {f"d{m['id']}" for m in shown_marks}
    for r in rows:
        r["on_map"] = r["key"] in mapped
    znacky_akci = [{"kind": "akce", "what": a["nazev"], "label": f"Akce: {a['nazev']}", "source": "Akce", "when": f"{q.dm(a['od'].date())}" + (f" v {a['cas']}" if a["cas"] else ""),
                    "href": f"/akce/{a['id']}", "lng": a["lon"], "lat": a["lat"], "row": f"a{a['id']}"} for a in udalosti
                   if a["lat"] and a["lon"] and _near({"lng": a["lon"], "lat": a["lat"]}, s.geometry)]
    s_akci = {m["row"] for m in znacky_akci}
    for r in rows:
        r["on_map"] = r["on_map"] or r["key"] in s_akci
    data = {"street": s.geometry,
            "marks": [{k: m.get(k) for k in ("id", "nid", "kind", "traffic", "what", "when", "label", "lng", "lat", "source")}
                      | {"row": f"d{m['id']}"} for m in shown_marks] + znacky_akci
            + [{"kind": "misto", "what": m["titulek"], "label": f"{m['titulek']} ({m['zdroj_nazev']})", "source": m["zdroj_nazev"],
                "lng": m["lon"], "lat": m["lat"], "row": f"m{i}"} for i, m in enumerate(mista)]}
    return tpl.TemplateResponse(request, "ulice/ulice.html", {
        "today": today, "s": s, "names": names,
        "n_res": n_res, "res_years": q.resolution_years(res, today), "res_last": [q.resolution_row(r, today) for r in res[:3]],
        "notices": notice_rows, "closures": closure_rows, "uz_checked": _closures_known(),
        "n_records": len(records), "record_days": RECORD_DAYS,
        "detail": detail if detail in DETAILS else "usneseni", "detail_vychozi": detail not in DETAILS,
        "q_url": f"/verejny-prostor/ulice/{slug}?radky=vse#aktualne",
        "deska_url": "/radnice/uredni-deska?q=" + quote_plus(s.name), "n_notices": _safe(q.notices_posted, s.name, names.values()) or 0,
        "vypadky": [v for v in _vypadky(obvod) if slug in {x for _, x in v["ulice"]}], "VY_SLUZBY": vypadky_n.SLUZBY, "vy_kdy": vypadky_p.kdy, "dnes": cas.dnes(),
        "rows": shown, "data": data,
        "views": [{"label": label, "hint": hint, "n": q.count(q.view(rows, k, today)), "on": k == radky,
                   "href": f"/verejny-prostor/ulice/{slug}" + (f"?radky={k}" if k else "") + "#aktualne"}
                  for k, label, hint in q.VIEWS],
        "has": {"traffic": any(m["traffic"] for m in shown_marks), "other": any(not m["traffic"] for m in shown_marks), "akce": bool(znacky_akci)},
        "mista": list(dict.fromkeys(m["titulek"] for m in mista if m["titulek"])),
        "around": st.around(slug, every), "short_title": q.short_title,
        "okoli": _okoli(s, cp), "loc": cw.locative(s.name), "acc": cw.accusative(s.name),
    })


def _okoli(s, cp: str) -> dict | None:
    if not SECTION_ON("okoli") or not s.geometry:
        return None
    from ..okoli import queries as o
    return o.okoli(s.kod, q.point_on(s.geometry), " ".join(cp.split())[:12])


def _mista(geometry: dict | None) -> list[dict]:
    """Stops, playgrounds and other places of the configured sources by the street, for its map."""
    if not geometry or not any(z.zapnuto and z.druh == "misto" for z in config.get().zdroje):
        return []
    from ..zdroje import queries as zq
    return _safe(zq.mista_u, geometry) or []


def _near(mark: dict, geometry: dict | None, tol: float = 0.003) -> bool:
    """Whether a closure's mark lies by the street (a long closure's middle may be elsewhere)."""
    if not geometry:
        return True
    from shapely.geometry import Point, shape
    return shape(geometry).distance(Point(mark["lng"], mark["lat"])) <= tol


def _vypadky(obvod: str) -> list[dict]:
    return vypadky_p.bezpecne(obvody.ObvodFilter.only(obvod), obvod)


def _records(name: str, today: dt.date, names=()) -> list[dict]:
    """The records of the configured sources that name the street (petka.zdroje)."""
    if not any(z.zapnuto for z in config.get().zdroje):
        return []
    from ..zdroje import queries as zq
    return zq.o_ulici(name, today - dt.timedelta(days=RECORD_DAYS), names=names)


def _safe(f, *args):
    """When a source was last fetched, for „Odkud to víme“; None when it can't be told."""
    try:
        return f(*args)
    except Exception:
        return None


# --- Upozornění: what is new in the streets one follows (RSS now, web push later) --------------

def _sources(obvod: str) -> "feed.Sources":
    return feed.sources(obvod)


def _picked(request: Request, ulice: list[str], co: list[str]) -> tuple[list[tuple[str, str]], list[str]]:
    names = _names(request.state.obvod.id)
    slugs = [s for s in dict.fromkeys(x for v in ulice for x in v.split(",")) if s in names]
    valid = [k for k, _, _ in feed.KINDS]
    kinds = [k for k in dict.fromkeys(x for v in co for x in v.split(",")) if k in valid] or [k for k in valid if k not in feed.OPT_IN]
    return [(names[s], s) for s in slugs], kinds


def _feed_url(streets: list[tuple[str, str]], kinds: list[str]) -> str:
    every = set(kinds) == {k for k, _, _ in feed.KINDS} - feed.OPT_IN
    return (_origin() + "/muj-prehled/rss.xml?ulice=" + ",".join(s for _, s in streets)
            + ("" if every else "&co=" + ",".join(kinds)))


def _origin() -> str:
    import os
    return os.environ.get("PUBLIC_URL", config.get().portal.url).rstrip("/")


def _preview(obvod: str, streets: list[tuple[str, str]], kinds: list[str]) -> dict:
    """The page's preview (the chosen kinds' events of the last PREVIEW days, all of them: the box
    scrolls) and how many events of each kind the streets had in the same days."""
    if not streets:
        return {"rows": [], "counts": {}}
    now = dt.datetime.now(feed.TZ)
    every = feed.events(streets, _sources(obvod), now)
    counts = {k: sum(1 for e in every if feed.GROUP[e.kind] == k and e.at >= now - dt.timedelta(days=feed.PREVIEW))
              for k, _, _ in feed.KINDS}
    since = now - dt.timedelta(days=feed.PREVIEW)
    rows = [{"date": q.dm(e.at.date()), "head": e.head, "sub": e.sub, "status": e.status[0], "cls": e.status[1],
             "href": e.path} for e in every if feed.GROUP[e.kind] in kinds and e.at >= since]
    return {"rows": rows, "counts": counts}


@pages.get("/muj-prehled", response_class=HTMLResponse)
def follow(request: Request, ulice: list[str] = Query(default=[]), co: list[str] = Query(default=[]),
           pridat: str = "", odebrat: str = ""):
    """Upozornění: pick streets and what to hear about; the preview of the feed, and two ways
    to get it (browser notifications with JS, the RSS address). Without
    JS the form comes back here (pridat= adds a street, odebrat= drops one)."""
    obvod = request.state.obvod.id
    names = _names(obvod)
    streets, kinds = _picked(request, ulice, co)
    streets = [x for x in streets if x[1] != odebrat]
    missing = None
    if pridat.strip():
        hits = st.find(pridat, names)
        if len(hits) == 1 and hits[0] not in {s for _, s in streets}:
            streets.append((names[hits[0]], hits[0]))
        elif not hits:
            missing = pridat.strip()
    return tpl.TemplateResponse(request, "ulice/upozorneni.html", {
        "names": names, "streets": streets, "kinds": kinds, "KINDS": feed.KINDS, "OPT_IN": feed.OPT_IN, "missing": missing,
        "preview": _preview(obvod, streets, kinds), "vapid": push.public_key(),
        "feed_url": _feed_url(streets, kinds) if streets else None})


@pages.get("/muj-prehled/nahled.json", include_in_schema=False)
def follow_preview(request: Request, ulice: list[str] = Query(default=[]), co: list[str] = Query(default=[])):
    """The preview and the counts for the page's script, when the choice changes."""
    streets, kinds = _picked(request, ulice, co)
    out = _preview(request.state.obvod.id, streets, kinds)
    return JSONResponse({**out, "feed": _feed_url(streets, kinds) if streets else None})


def _subscription(body: dict) -> dict:
    sub = body.get("subscription") or {}
    keys = sub.get("keys") or {}
    ok = (isinstance(sub.get("endpoint"), str) and push.allowed(sub["endpoint"])
          and all(isinstance(keys.get(k), str) and 0 < len(keys[k]) < 200 for k in ("p256dh", "auth")))
    if not ok:
        raise HTTPException(400, "Neplatný odběr.")
    return sub


@pages.post("/muj-prehled/odber", include_in_schema=False)
def follow_push(request: Request, body: dict = Body(...)):
    """Turn the browser's notifications on, or change what it follows: {subscription, ulice, co}."""
    sub = _subscription(body)
    streets, kinds = _picked(request, [",".join(body.get("ulice") or [])], [",".join(body.get("co") or [])])
    if not streets:
        raise HTTPException(400, "Vyberte aspoň jednu ulici.")
    obvod = request.state.obvod.id
    with db.pool().connection() as conn:
        push.save(conn, sub, obvod, streets, kinds, _sources(obvod), dt.datetime.now(feed.TZ))
    return {"ok": True}


@pages.post("/muj-prehled/odber/obnovit", include_in_schema=False)
def renew_push(body: dict = Body(...)):
    """The service worker's renewed subscription: {old, old_auth, subscription}."""
    sub = _subscription(body)
    with db.pool().connection() as conn:
        push.renew(conn, str(body.get("old") or ""), str(body.get("old_auth") or ""), sub)
    return {"ok": True}


@pages.post("/muj-prehled/odber/zrusit", include_in_schema=False)
def unfollow_push(body: dict = Body(...)):
    """Turn them off: {endpoint, auth}."""
    with db.pool().connection() as conn:
        push.drop(conn, str(body.get("endpoint") or ""), str(body.get("auth") or ""))
    return {"ok": True}


@pages.get("/muj-prehled/rss.xml")
def follow_rss(request: Request, ulice: list[str] = Query(default=[]), co: list[str] = Query(default=[])):
    """RSS of the chosen streets (?ulice=wolkerova,lexova) and kinds (?co=podnety,deska; all by default)."""
    streets, kinds = _picked(request, ulice, co)
    if not streets:
        raise HTTPException(404, "Vyberte aspoň jednu ulici: ?ulice=wolkerova")
    now = dt.datetime.now(feed.TZ)
    evs = feed.events(streets, _sources(request.state.obvod.id), now, set(kinds))
    xml = feed.rss(evs, [n for n, _ in streets], _origin(), _feed_url(streets, kinds))
    return Response(xml, media_type="application/rss+xml; charset=utf-8", headers={"Cache-Control": "public, max-age=900"})

