"""What the example configuration of this town (config/priklady) has and the portal's own doesn't, and adding it
at a click (/admin/konfigurace/vzor, docs/ZLEPSENI.md, 46).

An update brings new sections and sources only as text in the example; the portal's configuration is the
administrator's and nobody changes it. Compared are whole parts – a source, a section, a setting of an organ – never
values: what the administrator wrote stays. A source both have but not the same is offered apart and never chosen
beforehand: an update may have repaired it, or the administrator changed it on purpose. A part is copied as the example's own text with its comments, and the
result must read exactly as the old configuration plus that part, or nothing is saved."""

import logging
import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import config
from . import admin
from .formular import NejdeUpravit, _dite, _nacti
from .render import tpl

log = logging.getLogger("petka.admin")
router = APIRouter(prefix="/admin", include_in_schema=False)
VZORY = config.ROOT / "config" / "priklady"


@dataclass(frozen=True)
class Cast:
    id: str                      # „zdroje.akce-mesto“, „sekce.okoli“, „organy.zm.clenove“, „x-deska“
    nazev: str
    popis: str                   # the comment above it in the example
    text: str                    # as it stands in the example, without its indentation
    potrebuje: tuple[str, ...] = ()       # x-… blocks its aliases come from
    rozdily: tuple[tuple[str, str, str], ...] = ()       # of a source both have: (where, mine, the example's)


def soubor(cfg: config.Config) -> Path | None:
    """The example of the same town, by its RÚIAN code."""
    for p in sorted(VZORY.glob("*.yaml")):
        try:
            if config.parse(p.read_text(encoding="utf-8"), str(p)).uzemi.obec.ruian == cfg.uzemi.obec.ruian:
                return p
        except config.ConfigError:
            log.warning("vzor %s není platná konfigurace", p.name)
    return None


# --- the text of a part ---------------------------------------------------------------------------------

def _komentar(radky: list[str], od: int, sloupec: int) -> int:
    """The first line of the comment that stands right above line `od`, indented the same."""
    while od and re.match(rf" {{{sloupec}}}#", radky[od - 1]):
        od -= 1
    return od


def _konec(radky: list[str], od: int, do: int) -> int:
    """The line after the last one with content (a node's end mark is the start of the next one)."""
    while do > od and (not radky[do - 1].strip() or radky[do - 1].lstrip().startswith("#")):
        do -= 1
    return do


def _blok(radky: list[str], od: int, konec: int, sloupec: int) -> tuple[str, str]:
    """(text without the indentation, the comment above it as one sentence)."""
    a, b = _komentar(radky, od, sloupec), _konec(radky, od, max(konec, od + 1))
    popis = " ".join(r.strip().lstrip("#").strip() for r in radky[a:od] if not re.search(r"-{3,}", r)).strip()
    popis = re.sub(r"\s*\(docs/[^)]*\)", "", popis) or " ".join(re.findall(r"#\s*-{3,}\s*(.*?)\s*-{3,}", "\n".join(radky[a:od])))
    return "\n".join(r[sloupec:].rstrip() for r in radky[a:b]), popis


def _konec_uzlu(node, radky: list[str]) -> int:
    """The line after a node. A block ends where the next thing starts, anything else on its last line."""
    blok = not isinstance(node, yaml.ScalarNode) and not node.flow_style
    return min(node.end_mark.line + (0 if blok else 1), len(radky))


def _kotvy(text: str) -> set[str]:
    return set(re.findall(r"(?:^|[\s:\[{,])\*([\w-]+)", re.sub(r"'[^']*'|\"[^\"]*\"|#.*", "", text)))


def chybi(muj: str, vzor: str) -> list[Cast]:
    """The parts of the example the configuration doesn't have, in the example's order."""
    m, v = _nacti(muj) or {}, _nacti(vzor) or {}
    radky, koren = vzor.split("\n"), yaml.compose(vzor, Loader=yaml.SafeLoader)
    out: list[Cast] = []
    zdroj_kotvy = {a: k for k in v if str(k).startswith("x-") for a in re.findall(rf"^{re.escape(k)}:\s*&([\w-]+)", vzor, re.M)}

    def pridej(cid, nazev, node_od, sloupec, konec):
        text, popis = _blok(radky, node_od, konec, sloupec)
        potreba = tuple(k for a in sorted(_kotvy(text)) if (k := zdroj_kotvy.get(a)) and k not in m)
        out.append(Cast(cid, nazev, popis, text, potreba))

    if hit := _dite(koren, "organy"):
        moje = {o.get("id"): o for o in m.get("organy") or []}
        for n in hit[1].value:
            oid = _dite(n, "id")[1].value
            if oid not in moje:
                continue                      # an organ left out is a decision, not a novelty
            for k, val in n.value:
                if k.value not in moje[oid] and k.value in ("clenove", "zapisy"):
                    co = {"clenove": "složení a hlasování", "zapisy": "zápisy a usnesení"}[k.value]
                    pridej(f"organy.{oid}.{k.value}", f"{_dite(n, 'nazev')[1].value}: {co}", k.start_mark.line, k.start_mark.column, _konec_uzlu(val, radky))
    if hit := _dite(koren, "sekce"):
        from ..sections import ALL_BY_SLUG
        for k, val in hit[1].value:
            if k.value not in (m.get("sekce") or {}):
                s = ALL_BY_SLUG.get(k.value)
                nazev = (_dite(val, "nazev") or (None, None))[1]
                pridej(f"sekce.{k.value}", f"Sekce {s.title if s else nazev.value if nazev is not None else k.value}", k.start_mark.line, k.start_mark.column, _konec_uzlu(val, radky))
    if hit := _dite(koren, "zdroje"):
        moje_ids = {z.get("id") for z in m.get("zdroje") or []}
        for n in hit[1].value:
            zid = _dite(n, "id")[1].value
            if zid not in moje_ids:
                pridej(f"zdroje.{zid}", f"Zdroj {_dite(n, 'nazev')[1].value}", n.start_mark.line, hit[1].start_mark.column, _konec_uzlu(n, radky))
    return out


def _rozdil(a, b, kde: str = "") -> list[tuple[str, str, str]]:
    """Where two values differ: („mapovani.url“, mine, the example's); „–“ is nothing."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [x for k in [*b, *(k for k in a if k not in b)] for x in _rozdil(a.get(k), b.get(k), f"{kde}.{k}".strip("."))]
    s = lambda v: "–" if v is None else v if isinstance(v, str) else yaml.safe_dump(v, allow_unicode=True, default_flow_style=True, width=10**6).removesuffix("\n...\n").strip()    # noqa: E731
    return [] if a == b else [(kde, s(a), s(b))]


def zmenene(muj: str, vzor: str) -> list[Cast]:
    """Sources the configuration has in another form than the example."""
    m, v = _nacti(muj) or {}, _nacti(vzor) or {}
    moje, radky = {z.get("id"): z for z in m.get("zdroje") or []}, vzor.split("\n")
    hit, out = _dite(yaml.compose(vzor, Loader=yaml.SafeLoader), "zdroje"), []
    for z, n in zip(v.get("zdroje") or [], hit[1].value if hit else []):
        if z["id"] in moje and (r := _rozdil({k: x for k, x in moje[z["id"]].items() if k != "zapnuto"}, {k: x for k, x in z.items() if k != "zapnuto"})):
            text, popis = _blok(radky, n.start_mark.line, _konec_uzlu(n, radky), hit[1].start_mark.column)
            kotvy = tuple(k for a in sorted(_kotvy(text)) for k in v if str(k).startswith("x-") and k not in m and re.search(rf"^{re.escape(k)}:\s*&{re.escape(a)}\b", vzor, re.M))
            out.append(Cast(f"zdroje.{z['id']}", f"Zdroj {z['nazev']}", popis, text, kotvy, tuple(r)))
    return out


# --- adding ------------------------------------------------------------------------------------------------

def _odsad(text: str, n: int) -> str:
    return "\n".join(" " * n + r if r else r for r in text.split("\n"))


def _za(text: str, konec: int, blok: str) -> str:
    radky = text.split("\n")
    konec = _konec(radky, 0, konec)
    return "\n".join([*radky[:konec], blok, *radky[konec:]])


def _vloz(text: str, c: Cast) -> str:
    """The text with the part at the end of what it belongs to."""
    kam = c.id.split(".")
    koren, radky = yaml.compose(text, Loader=yaml.SafeLoader), text.split("\n")
    if len(kam) == 1:                                     # an x-… block: before everything that may use it
        i = _komentar(radky, koren.value[0][0].start_mark.line, 0)
        return "\n".join([*radky[:i], c.text, "", *radky[i:]])
    hit = _dite(koren, kam[0])
    prazdne = hit is None or (isinstance(hit[1], yaml.ScalarNode) and not hit[1].value) or (not isinstance(hit[1], yaml.ScalarNode) and not hit[1].value)
    if hit is None:
        return text.rstrip("\n") + f"\n\n{kam[0]}:\n" + _odsad(c.text, 2) + "\n"
    if prazdne:                                           # `zdroje:` or `zdroje: []`
        r = hit[0].start_mark.line
        return "\n".join([*radky[:r], f"{kam[0]}:", _odsad(c.text, 2), *radky[r + 1:]])
    node = hit[1]
    if kam[0] == "organy":
        node = next(n for n in node.value if _dite(n, "id")[1].value == kam[1])
    if node.flow_style:
        raise NejdeUpravit(f"{c.nazev}: tahle část má ve vašem souboru jiný tvar, vložte ji v editoru.")
    return _za(text, _konec_uzlu(node, radky), _odsad(c.text, node.start_mark.column))


def _vymen(text: str, c: Cast) -> str:
    """The text with the source of the same id replaced; its comment above it too."""
    zid, radky = c.id.split(".", 1)[1], text.split("\n")
    node = _dite(yaml.compose(text, Loader=yaml.SafeLoader), "zdroje")[1]
    if node.flow_style:
        raise NejdeUpravit(f"{c.nazev}: tahle část má ve vašem souboru jiný tvar, upravte ji v editoru.")
    n, sloupec = next(n for n in node.value if _dite(n, "id")[1].value == zid), node.start_mark.column
    od, do = _komentar(radky, n.start_mark.line, sloupec), _konec(radky, n.start_mark.line, _konec_uzlu(n, radky))
    return "\n".join([*radky[:od], _odsad(c.text, sloupec), *radky[do:]])


def _ocekavane(data: dict, c: Cast, vzor: dict) -> dict:
    kam, data = c.id.split("."), dict(data)
    if len(kam) == 1:
        return {**data, kam[0]: vzor[kam[0]]}
    if kam[0] == "sekce":
        return {**data, "sekce": {**(data.get("sekce") or {}), kam[1]: vzor["sekce"][kam[1]]}}
    if kam[0] == "zdroje" and c.rozdily:
        return {**data, "zdroje": [next(x for x in vzor["zdroje"] if x["id"] == kam[1]) if z["id"] == kam[1] else z for z in data["zdroje"]]}
    if kam[0] == "zdroje":
        return {**data, "zdroje": [*(data.get("zdroje") or []), next(z for z in vzor["zdroje"] if z["id"] == kam[1])]}
    novy = next(o for o in vzor["organy"] if o["id"] == kam[1])[kam[2]]
    return {**data, "organy": [{**o, kam[2]: novy} if o["id"] == kam[1] else o for o in data["organy"]]}


def dopln(muj: str, vzor: str, ids: list[str]) -> str:
    """The configuration with the chosen parts; raises NejdeUpravit. Parts that are not missing are ignored."""
    v, text = _nacti(vzor), muj
    vybrane = [c for c in [*chybi(muj, vzor), *zmenene(muj, vzor)] if c.id in ids]
    radky, koren = vzor.split("\n"), yaml.compose(vzor, Loader=yaml.SafeLoader)
    bloky = []
    for k in dict.fromkeys(x for c in vybrane for x in c.potrebuje):
        klic, val = _dite(koren, k)
        bloky.append(Cast(k, k, "", _blok(radky, klic.start_mark.line, _konec_uzlu(val, radky), 0)[0]))
    for c in [*bloky, *vybrane]:
        try:
            novy = (_vymen if c.rozdily else _vloz)(text, c)
            if _nacti(novy) != _ocekavane(_nacti(text), c, v):
                raise NejdeUpravit
        except (yaml.YAMLError, NejdeUpravit, TypeError, AttributeError, KeyError, StopIteration) as e:
            raise NejdeUpravit(str(e) if isinstance(e, NejdeUpravit) and str(e) else
                               f"{c.nazev}: do vašeho souboru to nejde vložit tlačítkem, vložte to v editoru.") from None
        text = novy
    return text


# --- pages ---------------------------------------------------------------------------------------------------

def _texty() -> tuple[bytes, str] | None:
    """(the configuration's bytes, the example's text); None without an example of this town."""
    data = config.path().read_bytes()
    p = soubor(config.parse(data.decode("utf-8")))
    return (data, p.read_text(encoding="utf-8")) if p else None


def pocet() -> tuple[int, int]:
    """How many parts the example has more and how many otherwise, for the page of the configuration."""
    try:
        t = _texty()
        return (len(chybi(t[0].decode("utf-8"), t[1])), len(zmenene(t[0].decode("utf-8"), t[1]))) if t else (0, 0)
    except Exception:
        log.exception("porovnání se vzorem")
        return 0, 0


def _page(request: Request, chyba: str | None = None, vybrano: list[str] | None = None, status: int = 200) -> HTMLResponse:
    try:
        t = _texty()
        casti = [*chybi(t[0].decode("utf-8"), t[1]), *zmenene(t[0].decode("utf-8"), t[1])] if t else []
    except (config.ConfigError, OSError) as e:
        t, casti, chyba = None, [], chyba or f"Vaši konfiguraci nejde přečíst: {e}"
    return tpl.TemplateResponse(request, "admin/vzor.html", {
        "nove": [c for c in casti if not c.rozdily], "jine": [c for c in casti if c.rozdily], "je_vzor": bool(t), "chyba": chyba, "vybrano": vybrano, "otisk": config.otisk_dat(t[0]) if t else ""},
        status_code=status, headers={"Cache-Control": "no-store"})


@router.get("/konfigurace/vzor", response_class=HTMLResponse)
def vzor_page(request: Request):
    admin.prihlaseny(request)
    return _page(request)


async def _form(request: Request):
    return await request.form()


@router.post("/konfigurace/vzor", response_class=HTMLResponse)
def vzor_dopln(request: Request, form=Depends(_form)):
    kdo = admin.prihlaseny(request)
    admin._own_origin(request)
    t = _texty()
    if not t:
        raise HTTPException(404)
    ids = [str(x) for x in form.getlist("cast")]
    if not ids:
        return _page(request, "Vyberte aspoň jednu část.", [], 422)
    if str(form.get("otisk")) != config.otisk_dat(t[0]):
        return _page(request, "Konfiguraci mezitím někdo změnil. Zkontrolujte výběr a zkuste to znovu.", ids, 409)
    try:
        admin.save(dopln(t[0].decode("utf-8"), t[1], ids), config.otisk_dat(t[0]))
    except NejdeUpravit as e:
        return _page(request, str(e), ids, 422)
    except config.ConfigError as e:
        return _page(request, "Bez některé další části by konfigurace nebyla platná: " + "; ".join(f"{k}: {x}" for k, x in e.errors), ids, 422)
    except admin.Zmeneno:
        return _page(request, "Konfiguraci mezitím někdo změnil, zkuste to znovu.", ids, 409)
    except OSError as e:
        return _page(request, f"Do konfigurace nejde zapsat: {e}", ids, 500)
    log.info("administrace: %s doplnil(a) ze vzoru %s", kdo, ", ".join(ids))
    return RedirectResponse("/admin/konfigurace?stav=vzor", status_code=303)
