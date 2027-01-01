"""Můj přehled sent to people (petka.ulice.odbery, push, prehled, petka.posta, /admin/upozorneni): what goes at once and what in
the morning, nothing twice, nothing without a confirmation, and no password where it could be read."""

import datetime as dt
import re
import uuid

import pytest
from fastapi.testclient import TestClient

from petka import config, db, posta, tajne
from petka.ulice import feed, odber, odbery, push, streets as st, web
from petka.web.app import app
from smtp_server import Server
from test_ulice import STREETS

RANO = dt.datetime(2027, 1, 11, 7, 12, tzinfo=feed.TZ)
JMENA = {s.slug: s.name for s in STREETS}
WOLK = [("Wolkerova", "wolkerova")]


def vypadek(id="deska-1", od=RANO.replace(day=20, hour=8, minute=0), hodin=2, ulice=WOLK, **kw):
    v = {"id": id, "ids": (id,), "sluzba": "elektrina", "typ": "plánovaná odstávka", "ulice": ulice, "domy": "Domy 12 a 14.", "od": od, "do": od + dt.timedelta(hours=hodin), "cele_dny": False,
         "stav": "chysta", "zdroje": [("Úřední deska", "/radnice/uredni-deska/77")], "vyhlaseno": RANO - dt.timedelta(days=1), "nadpis": "Wolkerova", "sledovane": False, "poznamka": None}
    return {**v, **kw}


def zdroje(cuts=(), notices=(), town=()):
    return feed.Sources(notices=lambda n, since: list(notices) if n == "Wolkerova" else [], resolutions=lambda n: [], cuts=lambda: list(cuts), town=lambda: list(town))


def oznameni(id=77, title="Odstávka elektřiny", den=RANO.date()):
    return {"id": id, "published": den, "title": title, "card": None}


# --- the events -------------------------------------------------------------------------------------------------

def test_a_cut_stands_for_its_notice_and_reminds_the_day_before():
    src = zdroje([vypadek()], [oznameni()])
    evs = feed.events(WOLK, src, RANO, pripominky=True)
    assert [e.kind for e in evs] == ["vypadek"] and evs[0].title == "Wolkerova: nepůjde proud 20. 1. 8:00 – 10:00" and "deska-77" in evs[0].also and not evs[0].now
    assert [e.kind for e in feed.events(WOLK, src, RANO, {"deska"})] == ["deska"]                       # who does not want cuts still gets the notice
    den_predtim = RANO.replace(day=19)
    evs = feed.events(WOLK, src, den_predtim, pripominky=True)
    assert {e.kind for e in evs} == {"vypadek", "pripominka"} and next(e for e in evs if e.kind == "pripominka").title == "Wolkerova: zítra nepůjde proud 8:00 – 10:00"
    assert [e.kind for e in feed.k_odeslani(evs)] == ["pripominka"] and "pripominka" not in {e.kind for e in feed.events(WOLK, src, den_predtim)}      # not in RSS


def test_what_runs_cannot_wait():
    e, = feed.events(WOLK, zdroje([vypadek(stav="ted", od=RANO - dt.timedelta(hours=1))]), RANO)
    assert e.now and "nejde proud" in e.title and e.status == ("teď", "st-no")


def test_town_news_only_when_asked_for():
    town = [{"zdroj": "zpravy", "klic": "1", "druh": "zprava", "titulek": "Knihovna má novou otevírací dobu", "text": "Od ledna i v sobotu.", "url": "https://x.cz/1", "zverejneno": RANO, "zdroj_nazev": "Zprávy města"},
            {"zdroj": "zpravy", "klic": "2", "druh": "oznameni", "titulek": "Doručení písemnosti veřejnou vyhláškou", "text": None, "url": "/x", "zverejneno": RANO, "zdroj_nazev": "Zprávy města"}]
    assert feed.events(WOLK, zdroje(town=town), RANO) == []
    assert [e.title for e in feed.events([], zdroje(town=town), RANO, {"mesto"})] == ["Knihovna má novou otevírací dobu"]


# --- the database -----------------------------------------------------------------------------------------------

@pytest.fixture
def conn():
    try:
        db.migrate()
    except Exception:
        pytest.skip("no local database")
    with db.connect() as c, c.transaction(force_rollback=True):
        c.execute("DELETE FROM odbery")
        c.execute("DELETE FROM push_subscriptions")
        yield c


def test_notifications_at_once_and_in_the_morning(conn):
    cuts, notices, poslane = [], [], []
    src = zdroje()
    src = feed.Sources(notices=lambda n, since: list(notices), resolutions=src.resolutions, cuts=lambda: list(cuts))
    sub = {"endpoint": f"https://fcm.googleapis.com/fcm/send/{uuid.uuid4()}", "keys": {"p256dh": "k", "auth": "a"}}
    posli = lambda now: push.deliver(conn, lambda i, m: poslane.append(m["title"]), lambda o: src, lambda o: JMENA, "https://p.cz", now)          # noqa: E731
    poledne = RANO.replace(hour=12)
    push.save(conn, sub, "mo5", WOLK, ["vypadky", "deska"], src, poledne)
    notices.append(oznameni(5, "Kácení stromů"))
    assert posli(poledne)["messages"] == 0                                                  # waits for the morning
    cuts.append(vypadek("voda-1", poledne, stav="ted", sluzba="voda", zdroje=[("SčVK", "https://x.cz")]))
    assert posli(poledne)["messages"] == 1 and "neteče voda" in poslane[-1]                 # a burst pipe doesn't
    zitra = RANO + dt.timedelta(days=1)
    assert posli(zitra)["messages"] == 1 and "Kácení stromů" in poslane[-1]
    assert posli(zitra)["messages"] == 0 and posli(zitra + dt.timedelta(days=1))["messages"] == 0


def test_an_address_follows_only_what_its_owner_confirmed(conn):
    src = zdroje()
    t = odbery.zadej(conn, "a@example.org", "mo5", ["wolkerova"], ["deska"], RANO)
    assert odbery.zadej(conn, "a@example.org", "mo5", ["lexova"], ["deska"], RANO) is None              # not another mail right away
    dopisy = []
    posli = lambda *a: dopisy.append(a)                                                                 # noqa: E731
    beh = lambda src, now: odbery.rozesli(conn, posli, lambda o: src, lambda o: JMENA, "https://p.cz", now)          # noqa: E731
    assert beh(zdroje(notices=[oznameni()]), RANO)["odberu"] == 0
    r = odbery.najdi(conn, t, RANO)
    assert r["k_potvrzeni"] and odbery.najdi(conn, t, RANO + dt.timedelta(days=3)) is None
    odbery.nastav(conn, r["id"], "mo5", WOLK, ["deska"], src, RANO)
    r = odbery.najdi(conn, t, RANO)
    assert not r["k_potvrzeni"] and r["streets"] == ["wolkerova"]                                       # the same link opens the settings later
    # somebody else types the address: nothing changes until it is confirmed, and the old links work
    cizi = odbery.zadej(conn, "a@example.org", "mo5", ["lexova"], ["usneseni"], RANO + dt.timedelta(hours=1))
    assert odbery.najdi(conn, t, RANO)["streets"] == ["wolkerova"] and odbery.najdi(conn, cizi, RANO)["k_potvrzeni"] and not odbery.zrus(conn, cizi)
    novy = zdroje(notices=[oznameni(78, "Oprava chodníku")])
    assert beh(novy, RANO + dt.timedelta(days=1))["poslano"] == 1 and beh(novy, RANO + dt.timedelta(days=2))["poslano"] == 0
    komu, predmet, text, telo, odhlasit = dopisy[0]
    assert (komu, odhlasit) == ("a@example.org", f"https://p.cz/muj-prehled/e/{t}/zrusit") and "Oprava chodníku" in predmet + text and odhlasit in text and odhlasit in telo
    assert odbery.zrus(conn, t) and not conn.execute("SELECT 1 FROM odbery").fetchall() and not conn.execute("SELECT 1 FROM odbery_poslane").fetchall()


def test_unconfirmed_addresses_do_not_stay_and_refused_ones_go(conn):
    odbery.zadej(conn, "a@example.org", "mo5", ["wolkerova"], ["deska"], RANO)
    odbery.uklid(conn, RANO + dt.timedelta(days=2, hours=1))
    assert not conn.execute("SELECT 1 FROM odbery").fetchall()
    t = odbery.zadej(conn, "b@example.org", "mo5", ["wolkerova"], ["deska"], RANO)
    odbery.nastav(conn, odbery.najdi(conn, t, RANO)["id"], "mo5", WOLK, ["deska"], zdroje(), RANO)

    def odmitni(*a):
        raise posta.Odmitnuto("550")
    vysledky = [odbery.rozesli(conn, odmitni, lambda o: zdroje(notices=[oznameni(90)]), lambda o: JMENA, "https://p.cz", RANO + dt.timedelta(days=1)) for _ in range(odbery.ODMITNUTI)]
    assert [v["smazano"] for v in vysledky] == [0, 0, 0, 0, 1]


def test_three_confirmations_a_day_at_most(conn):
    t = [odbery.zadej(conn, "a@example.org", "mo5", ["wolkerova"], ["deska"], RANO + dt.timedelta(minutes=10 * i)) for i in range(5)]
    assert [x is not None for x in t] == [True, True, True, False, False]


def test_a_street_is_looked_up_once_however_many_follow_it(monkeypatch):
    """A round for hundreds of people must not ask the database for the same street hundreds of times."""
    from petka.uzavirky import queries as uq
    dotazy = []
    monkeypatch.setattr(st, "streets", lambda obvod: {s.slug: s for s in STREETS})
    monkeypatch.setattr(uq, "seen_since", lambda *a: [])
    monkeypatch.setattr(feed.q, "resolutions", lambda n, names: (dotazy.append(("usneseni", n)) or [], 0))
    monkeypatch.setattr(feed.q, "street_notices", lambda n, since, names: dotazy.append(("deska", n)) or [oznameni()])
    monkeypatch.setattr(feed, "_records", lambda n, since, names: dotazy.append(("zaznamy", n)) or [])
    monkeypatch.setattr(feed, "_cuts", lambda o: dotazy.append(("vypadky", o)) or [])
    src = feed.sources("mo5")
    vysledky = [feed.events([*WOLK, ("Lexova", "lexova")], src, RANO) for _ in range(5)]
    assert all(v == vysledky[0] and v for v in vysledky) and len(dotazy) == len(set(dotazy)) == 7


# --- the message ------------------------------------------------------------------------------------------------

def test_the_summary_says_what_is_tomorrow_first():
    evs = feed.events(WOLK, zdroje([vypadek(od=RANO.replace(day=12, hour=8, minute=0))], [oznameni(5, "Kácení <b>stromů</b>")]), RANO, pripominky=True)
    predmet, text, telo = odbery.souhrn(evs, "https://p.cz", "t" * 24)
    assert predmet == "Wolkerova: zítra nepůjde proud 8:00 – 10:00 a 1 další novinka"
    assert text.index("DNES A ZÍTRA") < text.index("WOLKEROVA") and "zdroj: Úřední deska" in text and "&lt;b&gt;stromů" in telo and "<b>stromů" not in telo
    assert "https://p.cz/radnice/uredni-deska/5" in text and 'src="' not in telo                      # nothing that would tell it was opened


@pytest.mark.parametrize("s, je", [("Jan.Novak@Example.cz ", "jan.novak@example.cz"), ("a@b", None), ("a b@x.cz", None), ("a@x.cz\nBcc: b@x.cz", None), ("<a@x.cz>", None), ("a..b@x.cz", None), ("", None), ("x" * 250 + "@x.cz", None)])
def test_an_address(s, je):
    assert posta.adresa(s) == je


def test_the_mail_goes_through_the_server():
    with Server(odmitni=["neni@example.org"]) as srv, posta.Schranka(config.Posta(server="127.0.0.1", port=srv.port, sifrovani="bez", odesilatel="p@example.cz")) as s:
        with pytest.raises(posta.Odmitnuto) as e:
            s.posli("neni@example.org", "x", "x", "<p>x")
        assert "neni@example.org" not in str(e.value)                                                   # a log keeps no address
        s.posli("je@example.org", "Předmět\nBcc: x@x.cz", "Příliš žluťoučký", "<p>kůň", "https://p.cz/zrusit")
    (komu, m), = srv.dopisy
    assert komu == ["je@example.org"] and m["Subject"] == "Předmět Bcc: x@x.cz" and m["Bcc"] is None and m["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert "žluťoučký" in m.get_body(("plain",)).get_content() and "kůň" in m.get_body(("html",)).get_content()


def test_a_server_that_is_not_there_is_said_plainly():
    with pytest.raises(posta.Chyba, match="nejde připojit"):
        with posta.Schranka(config.Posta(server="127.0.0.1", port=1, odesilatel="p@example.cz")):
            pass


@pytest.mark.parametrize("p", [{"zapnuto": True}, {"odesilatel": "nic"}, {"sifrovani": "bez", "uzivatel": "a"}, {"port": 0}])
def test_mail_settings_that_cannot_work(p):
    with pytest.raises(ValueError):
        config.Posta(**p)


# --- the web ----------------------------------------------------------------------------------------------------

@pytest.fixture
def stranka(monkeypatch):
    """The page and its e-mail form, with a database that is thrown away."""
    try:
        db.migrate()
    except Exception:
        pytest.skip("no local database")
    monkeypatch.setattr(st, "streets", lambda obvod: {s.slug: s for s in STREETS})
    monkeypatch.setattr(web, "_sources", lambda obvod: zdroje())
    monkeypatch.setattr(odber, "limit", type(odber.limit)(na_adresu=50, celkem=50))
    with Server() as srv:
        p = config.get().portal.model_copy(update={"posta": config.Posta(zapnuto=True, server="127.0.0.1", port=srv.port, sifrovani="bez", odesilatel="p@example.cz")})
        cfg = config.get().model_copy(update={"portal": p})
        monkeypatch.setattr(posta.config, "get", lambda: cfg)
        c = TestClient(app, follow_redirects=False)
        c.srv, c.mail = srv, f"zkouska-{uuid.uuid4().hex[:10]}@example.org"
        yield c
    with db.connect() as x:
        x.execute("DELETE FROM odbery WHERE email = %s", (c.mail,))
        x.commit()


def test_from_the_form_to_leaving(stranka):
    c = stranka
    assert 'action="/muj-prehled/email"' in c.get("/muj-prehled?ulice=wolkerova").text
    zadej = lambda **kw: c.post("/muj-prehled/email", data={"email": c.mail, "ulice": "wolkerova", "co": ["deska", "vypadky"], **kw})          # noqa: E731
    assert "stav=adresa" in zadej(email="nic").headers["location"] and "stav=vyber" in zadej(ulice="").headers["location"]
    assert "stav=potvrdit" in zadej(web="robot").headers["location"] and not c.srv.dopisy
    r = zadej()
    assert r.status_code == 303 and "stav=potvrdit" in r.headers["location"] and c.mail not in r.headers["location"]
    assert zadej().headers["location"] == r.headers["location"] and len(c.srv.dopisy) == 1                # the second time looks the same, no mail
    url = re.search(r"/muj-prehled/e/[\w-]+", c.srv.dopisy[0][1].get_body(("plain",)).get_content())[0]
    s = c.get(url)
    assert "Potvrdit odběr" in s.text and s.headers["referrer-policy"] == "no-referrer" and s.headers["cache-control"] == "no-store" and "noindex" in s.text
    assert "Potvrdit odběr" in c.get(url).text                                                          # opening it confirms nothing
    assert "Hotovo" in c.post(url + "/potvrdit").text and "Změnit výběr" in c.get(url).text
    r = c.post(url + "/zmenit", data={"ulice": "lexova", "co": "deska"})
    assert r.status_code == 303 and "Lexova" in c.get(url).text
    assert "Odhlásit a smazat" in c.get(url + "/zrusit").text and "Lexova" in c.get(url).text             # nor does opening this one
    assert "Odhlášeno" in c.post(url + "/zrusit", data={"List-Unsubscribe": "One-Click"}).text and c.get(url).status_code == 410 and c.post(url + "/zrusit").status_code == 200


def test_the_form_is_not_for_other_sites_nor_when_mail_is_off(stranka, monkeypatch):
    assert stranka.post("/muj-prehled/email", data={"email": stranka.mail}, headers={"origin": "https://jinde.cz"}).status_code == 403
    monkeypatch.setattr(posta, "zapnuto", lambda: False)
    assert stranka.post("/muj-prehled/email", data={"email": stranka.mail, "ulice": "wolkerova"}).status_code == 404
    assert "/muj-prehled/email" not in stranka.get("/muj-prehled?ulice=wolkerova").text


def test_the_page_has_now_ahead_and_new(monkeypatch):
    from petka.ulice import prehled
    ted = dt.datetime.now(feed.TZ).replace(microsecond=0)
    bezi, bude = vypadek("voda-1", ted - dt.timedelta(hours=1), 5, stav="ted", sluzba="voda", vyhlaseno=ted, zdroje=[("SčVK", "https://x.cz")]), vypadek("deska-2", ted + dt.timedelta(days=3), vyhlaseno=ted)
    for v in (bezi, bude):
        v |= {"cast": None, "overeno": None}
    monkeypatch.setattr(st, "streets", lambda obvod: {s.slug: s for s in STREETS})
    monkeypatch.setattr(web, "_sources", lambda obvod: zdroje([bezi, bude]))
    from petka.kalendar import polozky as kal
    monkeypatch.setattr(prehled, "_polozky", lambda o, d: [kal.polozka("vypadek-deska-2", "vypadky", bude["od"].date(), "Nepůjde proud: Wolkerova", cas="8:00"), kal.polozka("vypadek-jinde", "vypadky", d, "Nepůjde proud: Jinde"),
                                                           kal.polozka("a1", "akce", d + dt.timedelta(days=1), "Trhy v ulici Wolkerova"), kal.polozka("v", "volno", d, "Nový rok")])
    m = TestClient(app).get("/muj-prehled?ulice=wolkerova").text.split("<main", 1)[1]
    ted_, ceka, nove = m.index("Právě teď"), m.index("Co vás čeká"), m.index("Co je nového")
    assert ted_ < m.index("Neteče voda") < ceka < m.index("Trhy v ulici Wolkerova") < m.index("Nepůjde proud: Wolkerova") < nove < m.index("Elektřina</b>") and "Jinde" not in m and "Nový rok" not in m
    prazdno = TestClient(app).get("/muj-prehled").text
    assert "Začněte svou ulicí" in prazdno and "Právě teď" not in prazdno


# --- keys and the administration ----------------------------------------------------------------------------------

def test_new_keys_sign_and_encrypt_a_message(monkeypatch):
    """What the button makes is what the push services take; the message itself is not readable on the way."""
    import base64
    import os

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    import requests
    k, videl = push.nove_klice(), {}
    pub = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")                                    # noqa: E731

    def post(self, url, data=None, headers=None, **kw):
        videl.update(url=url, data=data, headers={a.lower(): b for a, b in headers.items()})
        r = requests.Response()
        r.status_code = 201
        return r
    monkeypatch.setattr(requests.Session, "post", post)
    sub = {"endpoint": "https://fcm.googleapis.com/fcm/send/x", "keys": {"p256dh": b64(pub), "auth": b64(os.urandom(16))}}
    push.webpush_sender(push.Keys(k["vapid_public"], k["vapid_private"], "https://p.cz"))(sub, {"title": "Wolkerova", "body": "tajné"})
    assert videl["url"] == sub["endpoint"] and k["vapid_public"] in videl["headers"]["authorization"] and b"Wolkerova" not in videl["data"]


def test_environment_wins_and_off_is_off(monkeypatch):
    ulozene = {"vapid_public": "db-pub", "vapid_private": "db-priv"}
    monkeypatch.setattr(tajne, "klic", ulozene.get)
    monkeypatch.delenv("VAPID_PUBLIC_KEY", raising=False)
    assert push.keys().private == "db-priv"
    monkeypatch.setenv("VAPID_PUBLIC_KEY", "env-pub")
    assert push.keys() is None                                                                          # half a pair is none
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "env-priv")
    assert (push.keys().public, push.keys().private) == ("env-pub", "env-priv")
    ulozene["push"] = "vypnuto"
    assert push.public_key() is None and push.keys() is None


def test_passwords_stay_out_of_a_backup(monkeypatch, tmp_path):
    from petka import zaloha
    videl = []
    monkeypatch.setattr(zaloha.shutil, "which", lambda x: x)
    monkeypatch.setattr(zaloha.subprocess, "run", lambda a, **k: videl.append(a) or type("R", (), {"returncode": 0})())
    zaloha._dump(tmp_path / "x")
    assert "--exclude-table-data=tajne" in videl[0]


@pytest.fixture
def sprava(tmp_path, monkeypatch):
    from pathlib import Path

    from fastapi import FastAPI

    from petka import obvody
    from petka.web import admin, upozorneni as u
    cesta = tmp_path / "portal.yaml"
    cesta.write_text(Path("config/priklady/usti.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("CONFIG_HISTORY", str(tmp_path / "historie"))
    monkeypatch.setattr(config, "path", lambda: cesta)
    monkeypatch.setattr(admin, "prihlaseny", lambda r: "Zkouška")
    monkeypatch.setattr(admin, "_own_origin", lambda r: None)
    monkeypatch.setattr(odbery, "stav", lambda: {"push": 2, "push_kdy": None, "email": 1, "ceka": 0, "email_kdy": None})
    hesla = {}
    monkeypatch.setattr(tajne, "uloz_heslo", lambda n, v, kdo: hesla.update({n: v}))
    monkeypatch.setattr(tajne, "heslo", hesla.get)
    monkeypatch.setattr(tajne, "klic", lambda n: None)
    app_ = FastAPI()

    @app_.middleware("http")
    async def _obvod(request, call_next):
        request.state.obvod = obvody.TOWN_UNIT
        return await call_next(request)
    app_.include_router(u.router)
    c = TestClient(app_, follow_redirects=False)
    c.cesta, c.hesla = cesta, hesla
    c.posli = lambda **kw: c.post("/admin/upozorneni", data={"co": "ulozit", "otisk": config.otisk_dat(cesta.read_bytes()), "server": "smtp.example.cz", "port": "587", "sifrovani": "starttls", "uzivatel": "u",
                                                             "odesilatel": "p@example.cz", "kdo": "poštovní server města", "zapnuto": "1", **kw})
    return c


def test_mail_is_set_in_the_administration(sprava):
    c = sprava
    assert "Odebírá 1 adresa" in c.get("/admin/upozorneni").text
    r = c.posli()
    assert r.status_code == 422 and "správce osobních údajů" in r.text                                   # nobody collects addresses anonymously
    t = c.cesta.read_text(encoding="utf-8")
    c.cesta.write_text(re.sub(r"^(  url: .*)$", r"\1" + "\n  spravce: Jana Nová\n  kontakt: jana@example.cz", re.sub(r"^  (spravce|kontakt):.*\n", "", t, flags=re.M), count=1, flags=re.M), encoding="utf-8")
    assert "kdo e-maily rozesílá" in c.posli(kdo="").text
    r = c.posli(heslo="tajne-heslo-1")
    assert r.status_code == 303 and r.headers["location"] == "/admin/konfigurace?stav=posta"
    p = config.load(c.cesta).portal
    assert p.posta.zapnuto and p.posta.server == "smtp.example.cz" and p.soukromi.posta == "poštovní server města"
    assert c.hesla == {posta.HESLO: "tajne-heslo-1"} and "tajne-heslo-1" not in c.cesta.read_text(encoding="utf-8") and "tajne-heslo-1" not in c.get("/admin/upozorneni").text
    assert c.posli(port="465", sifrovani="tls").status_code == 303 and config.load(c.cesta).portal.posta.port == 465
    assert c.posli(port="abc").status_code == 422 and c.posli(sifrovani="bez").status_code == 422 and c.posli(otisk="x", server="jiny.cz").status_code == 409


def test_a_trial_message_before_saving(sprava):
    predtim = sprava.cesta.read_bytes()
    with Server() as srv:
        r = sprava.posli(co="zkouska", server="127.0.0.1", port=str(srv.port), sifrovani="bez", uzivatel="", komu="spravce@example.org")
    assert r.status_code == 200 and "odešel na spravce@example.org" in r.text and srv.dopisy[0][1]["Subject"].startswith("Zkouška: ") and sprava.cesta.read_bytes() == predtim
    assert "nejde připojit" in sprava.posli(co="zkouska", server="127.0.0.1", port="1", komu="a@example.org").text
