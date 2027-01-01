"""The administration's form for the basic settings, over the text of the configuration (petka.web.admin).

The YAML file stays the only place of truth: a change in the form replaces one value (or adds one
line) in its text, so comments, order, anchors and everything the form doesn't know stay as they
are. The result is read again and must differ from the original in that value alone; what can't
be done so (a value shared through an anchor) is refused and left to the editor.

`radek()` finds the line an error of the validation is about, for the editor beside the form."""

import textwrap

import yaml

from .. import config

OBECNE = "pole"
SEKCE = "sekce"


class NejdeUpravit(ValueError):
    """The form can't make this change in the file; the message says what to do."""


def pole() -> list[dict]:
    """The form's fields: where the value is, its name, its kind and what it does (from the schema)."""
    P, Z = config.Portal.model_fields, config.Znacka.model_fields
    f = lambda kde, nazev, druh, info, popis=None: {"kde": kde, "nazev": nazev, "druh": druh, "popis": popis or info.description or "",
                                                    "vychozi": None if info.is_required() else info.default}
    out = [f("portal.nazev", "Název portálu", "text", P["nazev"], "V hlavičce, titulcích stránek a RSS, např. „Otevřené Ústí“."),
           f("portal.popis", "Popis webu", "dlouhy", P["popis"], "Odstavec na úvodní stránce a popis ve výsledcích vyhledávačů."),
           f("portal.spravce", "Správce osobních údajů", "text", P["spravce"], "Kdo za ně odpovídá: jméno nebo úřad na stránce Soukromí."),
           f("portal.kontakt", "Kontaktní e-mail", "email", P["kontakt"], "V patičce, na stránce Soukromí a v security.txt. Prázdné = web kontakt neuvádí."),
           f("portal.znacka.barva", "Barva webu", "barva", Z["barva"]),
           f("portal.indexovat", "Web smějí ukazovat vyhledávače", "volba", P["indexovat"], "Vypněte u uzavřeného pilotu: Google ani jiní web nenajdou.")]
    return [{**p, "skupina": OBECNE} for p in out]


def sekce_pole() -> list[dict]:
    """A switch for every section the portal can have, own sections included."""
    from ..sections import ALL
    return [{"kde": f"sekce.{s.slug}.zapnuto", "nazev": s.title, "druh": "volba", "popis": s.question or "", "vychozi": True,
             "skupina": SEKCE} for s in ALL if s.slug != "zdroje"]


def _nacti(text: str):
    return yaml.load(text, Loader=config._Loader)


def _v(data, cesta: list[str]):
    for k in cesta:
        if not isinstance(data, dict) or k not in data:
            return None
        data = data[k]
    return data


def hodnoty(text: str) -> dict[str, object]:
    """What the form shows: the value of every field as the file has it (${…} as written), else the
    default. {} for a text that is not YAML."""
    try:
        data = _nacti(text)
    except yaml.YAMLError:
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for p in [*pole(), *sekce_pole()]:
        v = _v(data, p["kde"].split("."))
        out[p["kde"]] = p["vychozi"] if v is None else v
        if out[p["kde"]] is None:
            out[p["kde"]] = ""
    return out


# --- editing the text ------------------------------------------------------------------------

def _skalar(v, styl: str | None = None) -> str:
    """A value as one line of YAML that means the same in a block and inside {…}."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if v is None:
        return "null"
    v = str(v)
    if styl is None and v:
        try:
            if yaml.safe_load(f"k: {v}") == {"k": v} == yaml.safe_load(f"{{k: {v}}}") and "\n" not in v:
                return v
        except yaml.YAMLError:
            pass
    if styl == "'" and "\n" not in v:
        return "'" + v.replace("'", "''") + "'"
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t") + '"'


def _slozeny(v: str, odsazeni: int) -> str | None:
    """A long text as a folded block (`>-`), the way the examples write it; None = it wouldn't mean the same."""
    if not v or v != " ".join(v.split()):
        return None
    pad = " " * odsazeni
    return ">-\n" + "\n".join(pad + line for line in textwrap.wrap(v, 96 - odsazeni, break_long_words=False, break_on_hyphens=False))


def _dite(node, klic: str):
    if isinstance(node, yaml.MappingNode):
        for k, v in node.value:
            if k.value == klic:
                return k, v
    return None


def _uprav(text: str, cesta: list[str], v) -> str:
    """The text with `v` at the path: the value replaced, or the key added to its mapping."""
    node = yaml.compose(text, Loader=yaml.SafeLoader)
    for i, klic in enumerate(cesta):
        hit = _dite(node, klic)
        if hit is None:
            return _pridej(text, node, klic, cesta[i + 1:], v)
        k, node = hit
        if isinstance(node, yaml.ScalarNode) and i < len(cesta) - 1:       # `mista:` with nothing in it
            zbytek = _tok(cesta[i + 1:], v)
            return text[:k.end_mark.index] + ": " + zbytek + text[max(node.end_mark.index, k.end_mark.index + 1):]
    a, b = node.start_mark.index, node.end_mark.index
    if not isinstance(node, yaml.ScalarNode):
        raise NejdeUpravit("hodnota má v souboru jiný tvar, upravte ji v editoru níže")
    if node.style in ("|", ">"):
        konec = len(text[a:b].rstrip())
        novy = _slozeny(str(v), k.start_mark.column + 2) or _skalar(v)
        return text[:a] + novy + text[a + konec:]
    novy = _skalar(v, node.style)
    return text[:a] + (novy if a > k.end_mark.index + 1 else " " + novy) + text[b:]


def _tok(cesta: list[str], v) -> str:
    out = _skalar(v)
    for klic in reversed(cesta):
        out = f"{{{klic}: {out}}}"
    return out


def _pridej(text: str, mapa, klic: str, zbytek: list[str], v) -> str:
    novy = f"{klic}: {_tok(zbytek, v)}"
    if not isinstance(mapa, yaml.MappingNode):
        raise NejdeUpravit("tahle část má v souboru jiný tvar, upravte ji v editoru níže")
    if mapa.flow_style:
        i = mapa.start_mark.index + 1
        return text[:i] + novy + (", " if mapa.value else "") + text[i:]
    # a line of its own after the last key whose value ends on the key's line; else before the first key
    pad = " " * mapa.start_mark.column
    if not pad:                                          # the file's top: a new part at its end
        return text.rstrip("\n") + f"\n\n{klic}: {_tok(zbytek, v)}\n"
    radkove = [val for k, val in mapa.value if k.start_mark.line == val.end_mark.line == val.start_mark.line]
    if radkove:
        i = text.find("\n", radkove[-1].end_mark.index)
        i = len(text) if i < 0 else i
        return text[:i] + f"\n{pad}{novy}" + text[i:]
    i = mapa.value[0][0].start_mark.index
    return text[:i] + f"{novy}\n{pad}" + text[i:]


def odstavce(text: str, cesta: list[str], hodnoty: list[str]) -> str:
    """The text with a list of paragraphs at the path (`portal.o_projektu`), each a folded block; raises NejdeUpravit."""
    from .vzor import _konec_uzlu, _konec
    rodic = yaml.compose(text, Loader=yaml.SafeLoader)
    for klic in cesta[:-1]:
        hit = _dite(rodic, klic)
        rodic = hit[1] if hit else None
    if not isinstance(rodic, yaml.MappingNode) or rodic.flow_style:
        raise NejdeUpravit("tahle část má v souboru jiný tvar, upravte ji v editoru konfigurace")
    sl, radky, hit = rodic.start_mark.column, text.split("\n"), _dite(rodic, cesta[-1])
    pad = " " * sl
    blok = [f"{pad}{cesta[-1]}:"] if hodnoty else [f"{pad}{cesta[-1]}: []"]
    for h in hodnoty:
        blok.append(f"{pad}  - {_slozeny(h, sl + 6) or _skalar(h)}")
    if hit:
        od = hit[0].start_mark.line
        do = max(od + 1, _konec(radky, od, _konec_uzlu(hit[1], radky)))
    else:
        od = do = _konec(radky, 0, _konec_uzlu(rodic, radky))
    novy = "\n".join([*radky[:od], *blok, *radky[do:]])
    try:
        if _nacti(novy) == _s_hodnotou(_nacti(text), cesta, hodnoty):
            return novy
    except yaml.YAMLError:
        pass
    raise NejdeUpravit("odstavce nejde ve vašem souboru změnit formulářem, upravte `o_projektu` v editoru konfigurace")


def hodnota(text: str, cesta: list[str], v) -> str:
    """The text with one value at the path, checked that nothing else changed; raises NejdeUpravit."""
    try:
        novy = _uprav(text, cesta, v)
        if _nacti(novy) == _s_hodnotou(_nacti(text), cesta, v):
            return novy
    except (yaml.YAMLError, NejdeUpravit, TypeError, AttributeError):
        pass
    raise NejdeUpravit(f"`{'.'.join(cesta)}` nejde ve vašem souboru změnit formulářem, upravte ho v editoru konfigurace")


def zapis(text: str, zmeny: dict[str, object]) -> str:
    """The text of the configuration with the form's changes; raises NejdeUpravit."""
    zname = {p["kde"]: p for p in [*pole(), *sekce_pole()]}
    for kde, v in zmeny.items():
        if kde not in zname:
            raise NejdeUpravit(f"{kde}: tohle pole formulář nemá")
        if (zname[kde]["druh"] == "volba") != isinstance(v, bool):
            raise NejdeUpravit(f"{kde}: hodnota má jiný typ")
        if isinstance(v, str):
            v = " ".join(v.split())
        cesta = kde.split(".")
        try:
            ma_byt = _s_hodnotou(_nacti(text), cesta, v)
            novy = _uprav(text, cesta, v)
            if _nacti(novy) != ma_byt:
                raise NejdeUpravit
        except (yaml.YAMLError, NejdeUpravit) as e:
            raise NejdeUpravit(f"{zname[kde]['nazev']}: " + (str(e) if isinstance(e, NejdeUpravit) and str(e) else
                               "tuhle hodnotu nejde ve vašem souboru změnit formulářem, upravte ji v editoru níže")) from None
        text = novy
    return text


def prepni_ulohu(text: str, uloha: str, zapnout: bool) -> str:
    """The text with the task switched on or off (`ulohy: {<uloha>: {zapnuto}}`); raises NejdeUpravit."""
    return _uloha_pole(text, uloha, "zapnuto", zapnout)


def rozvrh_ulohy(text: str, uloha: str, rozvrh: str) -> str:
    """The text with the task on and running on `rozvrh` (cron); raises NejdeUpravit."""
    ted = ((_nacti(text) or {}).get("ulohy") or {}).get(uloha) or {}
    if ted.get("zapnuto") is False:
        text = _uloha_pole(text, uloha, "zapnuto", True)
    return _uloha_pole(text, uloha, "rozvrh", rozvrh)


def _uloha_pole(text: str, uloha: str, pole: str, v) -> str:
    cesta = ["ulohy", uloha, pole]
    try:
        novy = _uprav(text, cesta, v)
        if _nacti(novy) == _s_hodnotou(_nacti(text), cesta, v):
            return novy
    except (yaml.YAMLError, TypeError, AttributeError):
        pass
    raise NejdeUpravit("úlohu nejde ve vašem souboru přepnout tlačítkem, upravte `ulohy:` v editoru konfigurace")


def _s_hodnotou(data, cesta: list[str], v):
    data = dict(data or {})
    data[cesta[0]] = v if len(cesta) == 1 else _s_hodnotou(data.get(cesta[0]), cesta[1:], v)
    return data


# --- where an error is -------------------------------------------------------------------------
def radek(text: str, kde: str) -> int | None:
    """The line (from 1) of the deepest part of `kde` („zdroje.3.stahovani.url“) the text has; for a text
    that is not YAML the line where reading stopped."""
    try:
        node = yaml.compose(text, Loader=yaml.SafeLoader)
        _nacti(text)
    except yaml.MarkedYAMLError as e:
        m = e.problem_mark or e.context_mark
        return m.line + 1 if m else None
    except yaml.YAMLError:
        return None
    line = None
    for part in kde.split("."):
        if isinstance(node, yaml.MappingNode) and (hit := _dite(node, part)):
            k, node = hit
            line = k.start_mark.line + 1
        elif isinstance(node, yaml.SequenceNode):
            by_id = [n for n in node.value if (d := _dite(n, "id")) and d[1].value == part]
            hit = by_id or (node.value[int(part):int(part) + 1] if part.isdigit() else [])
            if not hit:
                break
            node = hit[0]
            line = node.start_mark.line + 1
        else:
            break
    return line
