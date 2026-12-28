"""Rozpočet of a whole town from Monitor státní pokladny (petka.rozpocet.monitor): public pages at
/finance/rozpocet and /api/v1/rozpocet.

Only what the state's statement knows: příjmy and výdaje by účel (paragraf) and druh (položka), approved,
after changes, really paid. It has no kapitoly, invoices nor suppliers, so the pages don't speak of them.
Grouping, charts and trends are petka.rozpocet.queries, as for the gordic adapter.
"""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from .. import config, db
from ..spolecne import cas
from ..web.render import tpl
from . import monitor, names, queries as q

pages = APIRouter(prefix="/finance/rozpocet", include_in_schema=False)
api = APIRouter(prefix="/api/v1", tags=["Rozpočet"])
BASE = "/finance/rozpocet"

# účely: oddíly of the odvětvové třídění (vyhláška č. 412/2021 Sb.), (our name, official name)
ODDIL = {
    "10": ("Lesy a zemědělství", "Zemědělství, lesní hospodářství a rybářství"),
    "21": ("Podnikání a cestovní ruch", "Průmysl, stavebnictví, obchod a služby"),
    "22": ("Silnice a veřejná doprava", "Doprava"),
    "23": ("Voda a kanalizace", "Vodní hospodářství"),
    "24": ("Spoje", "Spoje"),
    "25": ("Všeobecné hospodářské záležitosti", "Všeobecné hospodářské záležitosti a ostatní ekonomické funkce"),
    "31": ("Školy a školky", "Vzdělávání a školské služby"),
    "32": ("Další vzdělávání", "Vzdělávání a školské služby"),
    "33": ("Kultura a památky", "Kultura, církve a sdělovací prostředky"),
    "34": ("Sport a volný čas", "Sport a zájmová činnost"),
    "35": ("Zdravotnictví", "Zdravotnictví"),
    "36": ("Bydlení, osvětlení a územní rozvoj", "Bydlení, komunální služby a územní rozvoj"),
    "37": ("Odpady, zeleň a životní prostředí", "Ochrana životního prostředí"),
    "38": ("Výzkum a vývoj", "Ostatní výzkum a vývoj"),
    "39": ("Služby pro obyvatele", "Ostatní činnosti související se službami pro fyzické osoby"),
    "41": ("Sociální dávky", "Dávky a podpory v sociálním zabezpečení"),
    "42": ("Zaměstnanost", "Politika zaměstnanosti"),
    "43": ("Sociální služby", "Sociální služby a společné činnosti v sociálním zabezpečení"),
    "51": ("Obrana", "Obrana"),
    "52": ("Krizová připravenost", "Civilní připravenost na krizové stavy"),
    "53": ("Městská policie a bezpečnost", "Bezpečnost a veřejný pořádek"),
    "54": ("Právní ochrana", "Právní ochrana"),
    "55": ("Hasiči", "Požární ochrana a integrovaný záchranný systém"),
    "61": ("Chod úřadu a zastupitelstva", "Státní moc, státní správa, územní samospráva a politické strany"),
    "62": ("Jiné veřejné služby", "Jiné veřejné služby a činnosti"),
    "63": ("Finanční operace", "Finanční operace"),
    "64": ("Ostatní činnosti", "Ostatní činnosti"),
}
TRIDA = {
    "1": ("Daně a poplatky", "daňové příjmy"),
    "2": ("Vlastní příjmy: nájmy, služby, pokuty", "nedaňové příjmy"),
    "3": ("Prodej majetku", "kapitálové příjmy"),
    "4": ("Dotace a příspěvky", "přijaté transfery"),
}
PRIJEM = {
    "1111": "Daň z příjmů zaměstnanců", "1112": "Daň z příjmů podnikatelů", "1113": "Daň z kapitálových výnosů",
    "1121": "Daň z příjmů firem", "1122": "Daň z příjmů, kterou platí samo město", "1211": "DPH",
    "1340": "Poplatek za odpad", "1345": "Poplatek za odpad", "1341": "Poplatek ze psů", "1361": "Správní poplatky",
    "1511": "Daň z nemovitostí", "2132": "Nájmy nemovitostí", "2212": "Pokuty",
    "4112": "Příspěvek státu na výkon státní správy", "4116": "Neinvestiční dotace ze státního rozpočtu",
    "4122": "Neinvestiční dotace od kraje", "4216": "Investiční dotace ze státního rozpočtu",
    "4222": "Investiční dotace od kraje",
}
# the plain names of petka.rozpocet.names that fit any town (the others speak of one obvod's use)
UCEL = {k: v for k, v in names.PARAGRAF.items() if k not in ("6409", "6330", "odvod", "3723", "3729", "3639")}
UCEL["6409"] = "Rezervy a nezařazené výdaje"
KIND = {"vydaje": "item >= 5000", "prijmy": "item < 5000"}


def _years() -> dict[int, object]:
    return {y["year"]: y["as_of"] for y in q.years(monitor.UNIT)}


def _lines(kind: str) -> dict[int, dict]:
    """{year: {code: (rozpočet, skutečnost, official name, our name, link)}} as queries.group reads it; a
    code is the paragraf for výdaje and the položka for příjmy."""
    code, name = ("paragraph", "paragraph_name") if kind == "vydaje" else ("item", "item_name")
    with db.pool().connection() as conn:
        rows = conn.execute(f"""SELECT year, {code} AS code, max({name}) AS name, sum(revised)::float AS r, sum(actual)::float AS a
                                FROM budget_lines WHERE unit = %s AND {KIND[kind]} GROUP BY 1, 2""", (monitor.UNIT,)).fetchall()
    out: dict = {}
    for x in rows:
        c = str(x["code"] or "")
        plain = (UCEL if kind == "vydaje" else PRIJEM).get(c) or x["name"] or "Bez zařazení"
        official = f"{'paragraf' if kind == 'vydaje' else 'položka'} {c}" + (f" {x['name']}" if x["name"] and plain != x["name"] else "")
        out.setdefault(x["year"], {})[c] = (x["r"], x["a"], official if c else "", plain, f"/vydaje/{c}?" if kind == "vydaje" and c else "")
    return out


def _heading(kind: str):
    table, word = (ODDIL, "oddíl") if kind == "vydaje" else (TRIDA, "třída")

    def heading(k: str) -> tuple[str, str]:
        name, official = table.get(k, (f"{word.capitalize()} {k}" if k else "Bez zařazení", ""))
        return name, f"{word} {k} {official}".strip() if k else ""
    return heading


def _key(kind: str):
    return (lambda c: c[:2]) if kind == "vydaje" else (lambda c: c[:1])


def _groups(kind: str, year: int, view: str, share: bool = False) -> dict:
    by = _lines(kind)
    groups, axis = q.group(by.get(year, {}), by.get(year - 1, {}), view, key=_key(kind), heading=_heading(kind), merge=False)
    trends = q.trends(groups, by, year, key=_key(kind), share=share, transfers=()) if view == "vyvoj" else []
    return {"groups": groups, "axis": axis, "trends": trends, "total": sum(g["plan"] for g in groups)}


def _ctx(request: Request, tab: str, rok: str, **kw) -> dict:
    as_of = _years()
    if not as_of:
        raise HTTPException(404)
    ys = sorted(as_of)
    year = int(rok) if rok.isdecimal() and int(rok) in ys else ys[-1]
    end = as_of[year]
    running = (end.month, end.day) != (12, 31)
    return {"base": BASE, "tab": tab, "years": ys, "year": year, "as_of": as_of, "running": running,
            "zatim": " zatím" if running else "", "cq": "", "clen": "", "marks": [], "mil": q.mil, "tis": q.tis, "pc1": q.pc1,
            "today": cas.dnes(), "source_url": monitor.page_url(), "obec": config.get().uzemi.obec,
            "obvody_v_cislech": bool(config.get().uzemi.obvody), **kw}


def _columns(rows: list[dict], years: list[int], height: int, fmt=q.mil) -> tuple[list[dict], list[dict]]:
    """queries.columns with whole numbers on the axis: a town has thousands of millions there."""
    series, ticks = q.columns(rows, years, height, fmt)
    for t in ticks:
        t["label"] = t["label"].removesuffix(",0")
    return series, ticks


def _render(request: Request, name: str, ctx: dict):
    return tpl.TemplateResponse(request, f"rozpocet/obec/{name}", ctx)


@pages.get("", response_class=HTMLResponse)
def overview(request: Request, rok: str = ""):
    if not _years():
        return _render(request, "zatim.html", {"source_url": monitor.page_url()})
    c = _ctx(request, "prehled", rok)
    tot, year = q.totals(monitor.UNIT), c["year"]
    chart = _columns([{"year": y, "r": t["vydaje"]["revised"], "a": t["vydaje"]["actual"]} for y, t in sorted(tot.items())],
                      c["years"], 240)
    with db.pool().connection() as conn:
        invest = conn.execute("SELECT coalesce(sum(actual), 0)::float AS a FROM budget_lines WHERE unit = %s AND year = %s "
                              "AND item >= 6000", (monitor.UNIT, year)).fetchone()["a"]
    closed = [y for y in c["years"] if (c["as_of"][y].month, c["as_of"][y].day) == (12, 31)]
    return _render(request, "prehled.html", c | {
        "t": tot[year], "chart": chart, "invest": invest, "closed": closed, "tot": tot,
        "vydaje": _groups("vydaje", year, "plan")["groups"], "prijmy": _groups("prijmy", year, "plan")["groups"]})


def _breakdown(request: Request, kind: str, rok: str, pohled: str, mira: str):
    c = _ctx(request, kind, rok)
    view = pohled if pohled in ("zmena", "vyvoj") else "plan"
    if view == "zmena" and c["year"] - 1 not in c["years"]:
        view = "plan"
    share = view == "vyvoj" and mira == "podil"
    return _render(request, "cleneni.html", c | {"kind": kind, "view": view, "share": share} | _groups(kind, c["year"], view, share))


@pages.get("/vydaje", response_class=HTMLResponse)
def spending(request: Request, rok: str = "", pohled: str = "", mira: str = ""):
    return _breakdown(request, "vydaje", rok, pohled, mira)


@pages.get("/prijmy", response_class=HTMLResponse)
def income(request: Request, rok: str = "", pohled: str = "", mira: str = ""):
    return _breakdown(request, "prijmy", rok, pohled, mira)


@pages.get("/vydaje/{par}", response_class=HTMLResponse)
def purpose(request: Request, par: str, rok: str = ""):
    """One účel (paragraf) over the years and what kind of spending it was."""
    c = _ctx(request, "vydaje", rok)
    if not (par.isdigit() and len(par) == 4):
        raise HTTPException(404)
    by = _lines("vydaje")
    rows = [{"year": y, "r": d[par][0], "a": d[par][1]} for y, d in sorted(by.items()) if par in d]
    if not rows:
        raise HTTPException(404)
    official, label = next((d[par][2:4] for y, d in sorted(by.items(), reverse=True) if par in d))
    big = max(max(x["r"], x["a"]) for x in rows) >= 2000
    unit, fmt = ("mil. Kč", q.mil) if big else ("tis. Kč", q.tis)
    series, ticks = _columns(rows, [y for y in c["years"] if y >= rows[0]["year"]], 220, fmt)
    with db.pool().connection() as conn:
        items = conn.execute(f"""SELECT item, item_name AS name, revised::float AS r, actual::float AS a FROM budget_lines
                                 WHERE unit = %s AND year = %s AND paragraph = %s AND {KIND['vydaje']}
                                 ORDER BY revised DESC, actual DESC""", (monitor.UNIT, c["year"], int(par))).fetchall()
    for i in items:
        i["label"] = names.POLOZKA.get(str(i["item"])) or i["name"] or f"položka {i['item']}"
    now = by.get(c["year"], {}).get(par, (0.0, 0.0))
    total = sum(x[0] for x in by.get(c["year"], {}).values())
    return _render(request, "ucel.html", c | {
        "par": par, "label": label, "official": official, "oddil": _heading("vydaje")(par[:2])[0], "oddil_code": par[:2],
        "series": series, "ticks": ticks, "unit": unit, "fmt": fmt, "items": items, "now": now, "share": q.share(now[0], total),
        "pct": q.pct(now[1], now[0])})


@api.get("/rozpocet", summary="Rozpočet obce za rok po paragrafech a položkách")
def budget(rok: int | None = None) -> dict:
    """Příjmy a výdaje obce v Kč z výkazu FIN 2-12 M (Monitor státní pokladny), bez převodů mezi vlastními
    účty: schválený rozpočet, rozpočet po změnách a skutečnost. Bez `rok` poslední rok."""
    ys = _years()
    if not ys or (rok is not None and rok not in ys):
        raise HTTPException(404, f"Rozpočet máme za roky: {', '.join(map(str, sorted(ys))) or 'zatím žádný'}")
    year = rok or max(ys)
    kc = lambda v: round(float(v) * 1000, 2)
    three = lambda x: {"schvaleny": kc(x["approved"]), "upraveny": kc(x["revised"]), "skutecnost": kc(x["actual"])}
    with db.pool().connection() as conn:
        rows = conn.execute("SELECT * FROM budget_lines WHERE unit = %s AND year = %s ORDER BY n", (monitor.UNIT, year)).fetchall()
    t = q.totals(monitor.UNIT)[year]
    return {"rok": year, "stav_ke_dni": ys[year], "roky": sorted(ys), "ico": monitor.ico(), "mena": "Kč",
            "prijmy": three(t["prijmy"]), "vydaje": three(t["vydaje"]),
            "polozky": [{"druh": "vydaj" if x["item"] >= 5000 else "prijem", "paragraf": x["paragraph"],
                         "paragraf_nazev": x["paragraph_name"] or None, "polozka": x["item"], "polozka_nazev": x["item_name"] or None,
                         **three(x)} for x in rows],
            "zdroj": "Ministerstvo financí, Monitor státní pokladny, výkaz FIN 2-12 M", "zdroj_url": monitor.page_url()}


def sitemap(conn) -> list[tuple[str, object]]:
    last = conn.execute("SELECT max(changed_at)::date AS d FROM budget_years WHERE unit = %s", (monitor.UNIT,)).fetchone()["d"]
    if not last:
        return []
    pars = conn.execute(f"SELECT DISTINCT paragraph FROM budget_lines WHERE unit = %s AND {KIND['vydaje']} "
                        "AND paragraph IS NOT NULL ORDER BY 1", (monitor.UNIT,)).fetchall()
    return [(BASE, last), (f"{BASE}/vydaje", last), (f"{BASE}/prijmy", last), *((f"{BASE}/vydaje/{x['paragraph']}", last) for x in pars)]
