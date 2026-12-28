"""Úřední deska section: page under /radnice/uredni-deska, data files under /radnice/uredni-deska/data,
API under /api/v1/uredni-deska."""

import csv
import hmac
import io
import json
import os
from urllib.parse import urlencode, urlparse

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response

from ..web.render import tpl
from . import digest as digests, queries, source, uprava
from .cards import CardStore

pages = APIRouter(prefix="/radnice/uredni-deska", include_in_schema=False)
api = APIRouter(prefix="/api/v1/uredni-deska", tags=["úřední deska"])

PER_PAGE = 20


@pages.get("", response_class=HTMLResponse)
def home(request: Request, q: str = "", kde: str = "", sejmute: str = "", dlouhodobe: str = "", druh: str = "",
         zneni: str = "", strana: str = "1"):
    jen_jednotka = kde != "mesto"   # default: only what concerns the web's own unit
    active = sejmute != "1"
    long_term = active and dlouhodobe == "1"   # posted long ago, still on the board (queries.FRESH_DAYS)
    druh = druh if druh in queries.KIND_LABEL else ""
    official = zneni == "uredni"   # default: our plain-language card where there is one
    strana = max(1, int(strana)) if strana.strip().isdecimal() else 1
    split = long_term if active else None
    rows, total = queries.search(q, jen_jednotka, active, druh or None, limit=PER_PAGE, offset=(strana - 1) * PER_PAGE,
                                 long_term=split)
    state = {"q": q.strip(), "kde": "" if jen_jednotka else "mesto", "sejmute": "" if active else "1",
             "dlouhodobe": "1" if long_term else "", "druh": druh, "zneni": "uredni" if official else ""}
    # the fresh list says how many more hang there (search: of those that match)
    more = 0
    if active and not long_term and (strana >= -(-total // PER_PAGE)):
        more = queries.search(q, jen_jednotka, True, druh or None, limit=1, long_term=True)[1]

    def url(**change) -> str:
        """This page with some parameters changed; empty ones dropped, back to page 1."""
        params = {k: v for k, v in {**state, **change}.items() if v}
        return "/radnice/uredni-deska" + ("?" + urlencode(params) if params else "")

    return tpl.TemplateResponse(request, "uredni_deska/home.html", {
        **state, "jen_jednotka": jen_jednotka, "active": active, "long_term": long_term, "official": official, "url": url,
        "karty": queries.has_cards(),
        "more_long_term": more, "fresh_days": queries.FRESH_DAYS,
        "rows": rows, "total": total, "strana": strana, "pages": -(-total // PER_PAGE),
        "kinds": queries.kinds(jen_jednotka, active, split), "druh_label": queries.KIND_LABEL.get(druh, ""),
        "stats": queries.stats(), "boards": source.BOARDS, "board_hosts": source.hosts(),
        "canonical": "/radnice/uredni-deska",
    })


# --- open data: generated from the database on request (a few hundred rows) -----------------

def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def _csv(k, v):
    if k == "attachments":
        return json.dumps(v, ensure_ascii=False)
    if k == "agenda":
        return "; ".join(v)
    if isinstance(v, bool):
        return "true" if v else "false"
    return _iso(v)


@pages.get("/data/notices.json")
def data_json():
    rows = [{k: _iso(v) for k, v in r.items()} for r in queries.export_rows()]
    return JSONResponse(rows, headers={"Content-Disposition": 'inline; filename="notices.json"'})


@pages.get("/data/notices.csv")
def data_csv():
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=queries.EXPORT_FIELDS)
    w.writeheader()
    for r in queries.export_rows():
        w.writerow({k: _csv(k, v) for k, v in r.items()})
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'inline; filename="notices.csv"'})


@pages.get("/rss.xml")
def rss(zneni: str = ""):
    """RSS 2.0 of what is posted for the web's unit now, newest first. Our plain-language card where there
    is one (`?zneni=uredni`: the office's titles only). A delivery never carries the addressee's
    name: readers keep items for good, and we drop the name once the notice is taken down."""
    import os
    from email.utils import format_datetime
    from datetime import datetime, time, timezone
    from xml.sax.saxutils import escape
    from .. import config, obvody
    base = os.environ.get("PUBLIC_URL", config.get().portal.url).rstrip("/")
    unit = obvody.DEFAULT
    official = zneni == "uredni"
    rows, _ = queries.search("", True, True, None, limit=50)
    items = []
    for n in rows:
        d = None if official else n["digest"]
        link = f"{base}/radnice/uredni-deska/{n['id']}"
        guid = f"{base}/uredni-deska/{n['id']}"    # the URL before 13. 11. 2026: readers know items by it
        if n["kind"] == "doruceni":
            title, text = "Doručení písemnosti veřejnou vyhláškou", "Úřad doručuje písemnost vyvěšením na úřední desce."
        elif d:
            title, text = d["headline"], d["summary"] + f"\n\nÚředně: {n['title']}"
        else:
            title, text = n["title"], f"{n['kind_label']} – {n['board_name']}"
        if n["reference"] and n["kind"] != "doruceni":
            text += f" (č. j. {n['reference']})"
        when = format_datetime(datetime.combine(n["published"], time(8), timezone.utc)) if n["published"] else ""
        items.append(f"""<item><title>{escape(title)}</title><link>{link}</link><guid isPermaLink="false">{guid}</guid>
<description>{escape(text)}</description><category>{escape(n['kind_label'])}</category>{f'<pubDate>{when}</pubDate>' if when else ''}</item>""")
    name = f"Úřední deska – {unit.short} (úřední znění)" if official else f"Úřední deska pro lidi – {unit.short}"
    about = ("se týká " + ("města " if unit.whole_town else "") + unit.gen)
    where = ", ".join(sorted({b.page.split("/")[2].removeprefix("www.") for b in source.BOARDS})) or "webu úřadu"
    xml = f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>
<title>{name}</title><link>{base}/radnice/uredni-deska</link>
<atom:link href="{base}/radnice/uredni-deska/rss.xml{'?zneni=uredni' if official else ''}" rel="self" type="application/rss+xml"/>
<description>Co právě visí na úřední desce a {escape(about)}. Závazné jsou dokumenty na {escape(where)}.</description>
<language>cs</language>
{chr(10).join(items)}
</channel></rss>"""
    return Response(xml, media_type="application/rss+xml; charset=utf-8")


# --- REST API -------------------------------------------------------------------------------

@api.get("/notices")
def api_notices(q: str = "", jen_jednotka: bool = True, active: bool = True, kind: str | None = None,
                limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
                mo5: bool | None = Query(None, deprecated=True, description="Dřívější název `jen_jednotka`.")):
    """Oznámení z úřední desky, nejnovější první. `jen_jednotka=true` (výchozí) = jen to, co se týká
    obvodu webu (vše z jeho desky + oznámení z desky města, která obvod jmenují nebo jeho ulici;
    web celého města: vše); `jen_jednotka=false` = i celá deska města. `active=false` = sejmutá oznámení (archiv).
    `q` hledá v názvu, čísle jednacím a odboru (bez diakritiky, předpony slov).
    U dopravních opatření obvodu je `measure`: platnost (`valid_from`, `valid_to`), důvod, kódy
    značek a jedna věta, co opatření dělá, přečtené z přiloženého PDF (jinak null).
    `vlastni` = týká se jednotky tohoto webu; `is_mo5` je dřívější název téhož, nové programy ať čtou `vlastni`."""
    rows, total = queries.search(q, jen_jednotka if mo5 is None else mo5, active, kind, limit=limit, offset=offset)
    return {"total": total, "results": [queries.se_starymi_nazvy(r) for r in rows]}


@api.get("/notices/{nid}")
def api_notice(nid: str):
    r = queries.notice(nid)
    if not r:
        raise HTTPException(404)
    return queries.se_starymi_nazvy(r)


@api.get("/boards")
def api_boards():
    """Zdrojové desky (podle konfigurace), kdy jsme je naposledy stáhli a počty
    (`posted_mo5` a `removed_mo5` jsou dřívější názvy `posted_vlastni` a `removed_vlastni`)."""
    return queries.se_starymi_nazvy(queries.stats())


@api.get("/kinds")
def api_kinds():
    """Druhy oznámení (odvozené z názvu, ne údaj města)."""
    return queries.KIND_LABEL


# --- "pro lidi": the reviewers' preview, card images, one notice (keep /{nid} last) --------

def _reviewer(request: Request) -> str:
    """Who reviews: the user signed in at a proxy in front of the web (basic auth), passed on as
    X-Auth-User. Anybody can send that header, so it counts only together with X-Review-Secret equal
    to REVIEW_PROXY_SECRET, which only the proxy knows. Without the variable (the default) or with
    anything missing the page doesn't exist – whatever path spelling got the request here."""
    secret = os.environ.get("REVIEW_PROXY_SECRET", "").strip()
    sent = request.headers.get("x-review-secret", "").strip()
    who = request.headers.get("x-auth-user", "").strip()
    # bytes: compare_digest refuses text outside ASCII (headers are latin-1)
    if not (secret and who and hmac.compare_digest(secret.encode(), sent.encode("latin-1"))):
        raise HTTPException(404)
    return who


NO_INDEX = {"X-Robots-Tag": "noindex, nofollow", "Cache-Control": "no-store"}


def _same_site(request: Request) -> None:
    """A button on our own page, not a form elsewhere riding the reviewer's session."""
    origin = request.headers.get("origin") or request.headers.get("referer") or ""
    if urlparse(origin).netloc != request.headers.get("host", ""):
        raise HTTPException(403)


ZPRAVY = {"ulozeno": "Karta je upravená a na webu.", "stazeno": "Karta je z webu pryč.",
          "neni": "Tuhle kartu upravit nejde: buď žádná není, nebo jde o doručení písemnosti."}


async def _form(request: Request):
    return await request.form()


def _reviewers_pages(prefix: str, base: str, who) -> APIRouter:
    """The redakce of waiting cards: list, preview, images, Vydat / Zahodit. The same pages for both
    ways in; `base` is their address and `who(request)` names the reviewer or refuses the request."""
    r = APIRouter(prefix=prefix, include_in_schema=False)

    @r.get("", response_class=HTMLResponse)
    def drafts_page(request: Request, stav: str = "", q: str = ""):
        """Proposed cards for a person to review (signed in, not indexed)."""
        who(request)
        return tpl.TemplateResponse(request, "uredni_deska/navrhy.html",
                                    {"rows": queries.drafts(), "base": base, "done": stav == "vyrizeno", "q": q.strip()[:100],
                                     "vydane": queries.issued(q[:100]), "zprava": ZPRAVY.get(stav)},
                                    headers=NO_INDEX)

    @r.get("/obrazky/{nid}/{name}")
    def draft_image(request: Request, nid: str, name: str):
        who(request)
        p = CardStore().asset_path(nid, name, draft=True)
        if not p:
            raise HTTPException(404)
        return FileResponse(p, headers={"Cache-Control": "no-store"})

    @r.get("/{nid}", response_class=HTMLResponse)
    def draft_page(request: Request, nid: str):
        """One proposed card exactly as people would see it, with a slim reviewers' bar."""
        who(request)
        row = queries.draft(nid)
        if not row:
            # a link from an older notification: somebody has dealt with the card already
            return RedirectResponse(f"{base}?stav=vyrizeno", status_code=303)
        d = row["draft"]
        order = [x["id"] for x in queries.drafts()]
        i = order.index(nid) if nid in order else None
        return tpl.TemplateResponse(request, "uredni_deska/notice.html", {
            "n": row, "d": d, "member_rows": queries.members(d.get("members", [])), "preview": base,
            "position": i + 1 if i is not None else None, "total": len(order),
            "prev_id": order[i - 1] if i else None,
            "next_id": order[i + 1] if i is not None and i + 1 < len(order) else None,
        }, headers=NO_INDEX)

    def _formular(request, nid, v=None, chyby=None, zmeneno=False, status=200):
        d, n = uprava.najdi(nid), queries.notice(nid)
        if d is None or n is None:
            return RedirectResponse(f"{base}?stav=neni", status_code=303)
        return tpl.TemplateResponse(request, "uredni_deska/upravit.html", {
            "d": d, "n": n, "base": base, "v": v or uprava.hodnoty(d), "otisk": uprava.otisk(d), "vydana": d["status"] == "published",
            "FAKTU": uprava.FAKTU, "chyby": chyby or {}, "zmeneno": zmeneno}, status_code=status, headers=NO_INDEX)

    @r.get("/{nid}/upravit", response_class=HTMLResponse)
    def edit_page(request: Request, nid: str):
        """The text of a card, waiting or issued, in a form (petka.uredni_deska.uprava)."""
        who(request)
        return _formular(request, nid)

    @r.post("/{nid}/upravit")
    def edit_save(request: Request, nid: str, form=Depends(_form)):
        name = who(request)
        _same_site(request)
        v = uprava.z_formulare(form)
        try:
            stav = uprava.uloz(nid, v, str(form.get("otisk") or ""), name, vydat=bool(form.get("vydat")))
        except uprava.Chyba as e:
            return _formular(request, nid, v, dict(e.chyby), status=422)
        except uprava.Zmeneno:
            return _formular(request, nid, zmeneno=True, status=409)
        uprava.nacti()
        return RedirectResponse(f"{base}?stav=ulozeno" if stav == "published" else f"{base}/{nid}", status_code=303)

    @r.post("/{nid}/stahnout")
    def take_down(request: Request, nid: str):
        """An issued card goes off the web; the notice stays in the office's words."""
        name = who(request)
        _same_site(request)
        d = uprava.najdi(nid)
        if d is None or d["status"] != "published":
            return RedirectResponse(f"{base}?stav=neni", status_code=303)
        digests.reject([nid], note=f"stáhl(a) {name}")
        uprava.nacti()
        return RedirectResponse(f"{base}?stav=stazeno", status_code=303)

    @r.post("/{nid}/{akce}")
    def draft_action(request: Request, nid: str, akce: str):
        """Vydat / zahodit a waiting card from the preview: the volume is changed and the database
        reloaded at once (no restart); then on to the next card."""
        from .. import db
        name = who(request)
        _same_site(request)
        if akce not in ("vydat", "zahodit"):
            raise HTTPException(404)
        order = [x["id"] for x in queries.drafts()]
        if nid not in order:                    # dealt with meanwhile (a second click, another person)
            return RedirectResponse(f"{base}?stav=vyrizeno", status_code=303)
        if akce == "vydat":
            res = digests.publish([nid], reviewed_by="clovek", approved_by=name)
            if res and isinstance(res[0], dict) and res[0].get("error"):
                raise HTTPException(409, res[0]["error"])
        else:
            digests.reject([nid], note=f"zahodil(a) {name}")
        with db.pool().connection() as conn:
            with conn.transaction():
                digests.load(conn)
        rest = [x for x in order if x != nid]
        nxt = rest[min(order.index(nid), len(rest) - 1)] if rest else None
        return RedirectResponse(f"{base}/{nxt}" if nxt else base, status_code=303)

    return r


def _administrator(request: Request) -> str:
    from ..web.admin import prihlaseny
    return prihlaseny(request)


# the administration (ADMIN_TOKEN), and a proxy that signs reviewers in itself (REVIEW_PROXY_SECRET)
redakce = _reviewers_pages("/admin/deska", "/admin/deska", _administrator)
pages.include_router(_reviewers_pages("/navrhy", "/radnice/uredni-deska/navrhy", _reviewer))


@pages.get("/obrazky/{nid}/{name}")
def card_image(nid: str, name: str):
    p = CardStore().asset_path(nid, name)
    if not p:
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "public, max-age=86400"})


@pages.get("/{nid}", response_class=HTMLResponse)
def notice_page(request: Request, nid: str):
    n = queries.notice(nid)
    if not n:
        raise HTTPException(404)
    d = n.get("digest")
    return tpl.TemplateResponse(request, "uredni_deska/notice.html", {
        "n": n, "d": d, "member_rows": queries.members(d.get("members", [])) if d else [],
        "clusters": digests.CLUSTERS})
