"""Downloading the schools by address (`sekce.okoli.skoly`): every page of each ArcGIS layer, then one swap
of the tables. A layer that doesn't download, or gives far fewer addresses than last time, changes nothing."""

import hashlib
import json
import logging

import httpx

from .. import config, db
from .nastaveni import nacti

log = logging.getLogger(__name__)
STRANA = 2000
NEJVIC = 400_000        # addresses of a layer; Prague has about 200 thousand


def vrstva(http: httpx.Client, v) -> list[dict]:
    """The features of a layer, page after page: [{properties, geometry}]."""
    pole = ",".join(dict.fromkeys(x for x in (v.kod, v.ulice, v.cisla, v.skola, v.adresa, v.web) if x))
    out: list[dict] = []
    while len(out) < NEJVIC:
        r = http.get(v.url.rstrip("/") + "/query", params={"where": "1=1", "outFields": pole, "outSR": "4326", "f": "geojson",
                                                           "orderByFields": v.kod, "resultOffset": len(out), "resultRecordCount": STRANA})
        r.raise_for_status()
        d = r.json()
        if "features" not in d:
            raise ValueError(f"{v.url}: {json.dumps(d.get('error', d), ensure_ascii=False)[:200]}")
        out += d["features"]
        if len(d["features"]) < STRANA and not (d.get("exceededTransferLimit") or (d.get("properties") or {}).get("exceededTransferLimit")):
            break
        if not d["features"]:
            break
    return out


def sestav(nastaveni, nacteno: dict[str, list[dict]]) -> tuple[dict, dict]:
    """({address code: row}, {school id: row}) from the layers' features by „group.layer“."""
    adresy, skoly = {}, {}
    for i, g in enumerate(nastaveni.skoly):
        for j, v in enumerate(g.vrstvy):
            for f in nacteno[f"{i}.{j}"]:
                p, bod = f.get("properties") or {}, (f.get("geometry") or {}).get("coordinates")
                kod, ulice, nazev = p.get(v.kod), p.get(v.ulice), " ".join(str(p.get(v.skola) or "").split())
                if not (kod and ulice and bod and p.get(v.cisla)):
                    continue
                a = adresy.setdefault(str(kod), {"ulice": int(ulice), "cisla": str(p[v.cisla]).strip(), "lon": bod[0], "lat": bod[1], "skoly": {}})
                if not nazev:
                    continue
                adresa, web = (str(p.get(k) or "").strip() or None if k else None for k in (v.adresa, v.web))
                sid = hashlib.sha1(f"{nazev}|{adresa}".encode()).hexdigest()[:12]
                skoly.setdefault(sid, (nazev, adresa, web if web and web.startswith(("http://", "https://")) else None))
                a["skoly"][f"{i}.{j}"] = sid
    return adresy, skoly


def update() -> dict:
    from ..beh import current
    db.migrate()
    n, nacteno = nacti(), {}
    with httpx.Client(headers={"User-Agent": config.user_agent()}, timeout=60, follow_redirects=True) as http:
        for i, g in enumerate(n.skoly):
            for j, v in enumerate(g.vrstvy):
                nacteno[f"{i}.{j}"] = vrstva(http, v)
    adresy, skoly = sestav(n, nacteno)
    with db.connect() as conn, conn.transaction():
        pred = conn.execute("SELECT count(*) AS n FROM okoli_adresy").fetchone()["n"]
        if len(adresy) < 0.7 * pred or not adresy:
            raise ValueError(f"spádové školy: jen {len(adresy)} adres proti {pred} minule, neuloženo")
        conn.execute("DELETE FROM okoli_adresy")
        conn.execute("DELETE FROM okoli_skoly")
        with conn.cursor() as cur:
            with cur.copy("COPY okoli_skoly (id, nazev, adresa, web) FROM STDIN") as c:
                for sid, r in skoly.items():
                    c.write_row((sid, *r))
            with cur.copy("COPY okoli_adresy (kod, ulice, cisla, lat, lon, skoly) FROM STDIN") as c:
                for kod, a in adresy.items():
                    c.write_row((kod, a["ulice"], a["cisla"], a["lat"], a["lon"], json.dumps(a["skoly"])))
    current().souhrn(f"{len(adresy)} adres, {len(skoly)} škol")
    return {"adres": len(adresy), "skol": len(skoly)}
