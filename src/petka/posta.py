"""Sending e-mail through the operator's mail server (`portal.posta`, the password in petka.tajne).

`Schranka` is one connection for many messages; every message has a text and an HTML part, a List-Unsubscribe header when
it is one of a series, and says it is automatic, so that nobody's out-of-office answers it."""

import html
import re
import smtplib
import ssl
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid

from . import config, tajne
from .spolecne import cas

HESLO = "smtp_heslo"
LIMIT = 15              # seconds for one answer of the server
_ADRESA = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", re.I)


class Chyba(Exception):
    """Why a message did not go, for the administrator."""


class Odmitnuto(Chyba):
    """The server does not take this address (for good)."""


def adresa(s: str) -> str | None:
    """An address as it is kept: without spaces, the domain and the name in lower case; None when it is not one."""
    s = (s or "").strip().lower()
    return s if len(s) <= 254 and _ADRESA.fullmatch(s) and ".." not in s else None


def zapnuto() -> bool:
    p = config.get().portal.posta
    return bool(p.zapnuto and p.server and p.odesilatel)


def _duvod(e: Exception) -> str:
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return "server nepřijal jméno nebo heslo"
    if isinstance(e, ssl.SSLError):
        return "zabezpečené spojení se nepodařilo, zkontrolujte port a šifrování"
    if isinstance(e, smtplib.SMTPNotSupportedError):
        return "server neumí zvolené šifrování"
    if isinstance(e, smtplib.SMTPSenderRefused):
        return f"server nepřijal adresu odesílatele: {_odpoved(e.smtp_code, e.smtp_error)}"
    if isinstance(e, smtplib.SMTPResponseException):
        return f"server odpověděl: {_odpoved(e.smtp_code, e.smtp_error)}"
    if isinstance(e, TimeoutError):
        return "server neodpověděl včas; port možná blokuje poskytovatel serveru"
    if isinstance(e, OSError):
        return f"k serveru se nejde připojit ({e.strerror or type(e).__name__})"
    return type(e).__name__


def _odpoved(kod, text) -> str:
    text = text.decode("utf-8", "replace") if isinstance(text, bytes) else str(text)
    return f"{kod} {_ADRESA.sub('…', ' '.join(text.split()))[:200]}"          # an answer may quote somebody's address


class Schranka:
    """`with Schranka() as s: s.posli(...)`. `nast`: the settings (default the configuration's), `heslo`: a password to try."""

    def __init__(self, nast=None, heslo: str | None = None):
        self.n, self.heslo, self.smtp = nast or config.get().portal.posta, heslo, None

    def __enter__(self):
        self._pripoj()
        return self

    def __exit__(self, *_):
        self._zavri()

    def _zavri(self) -> None:
        if self.smtp is not None:
            try:
                self.smtp.quit()
            except (OSError, smtplib.SMTPException):
                pass
            self.smtp = None

    def _pripoj(self) -> None:
        n = self.n
        try:
            if n.sifrovani == "tls":
                self.smtp = smtplib.SMTP_SSL(n.server, n.port, timeout=LIMIT, context=ssl.create_default_context())
            else:
                self.smtp = smtplib.SMTP(n.server, n.port, timeout=LIMIT)
                if n.sifrovani == "starttls":
                    self.smtp.starttls(context=ssl.create_default_context())
            if n.uzivatel:
                self.smtp.login(n.uzivatel, self.heslo or tajne.heslo(HESLO) or "")
        except (OSError, smtplib.SMTPException) as e:
            self._zavri()
            raise Chyba(_duvod(e)) from e

    def posli(self, komu: str, predmet: str, text: str, telo: str, odhlasit: str | None = None) -> None:
        m = zprava(self.n.odesilatel, komu, predmet, text, telo, odhlasit)
        for pokus in (1, 2):
            if self.smtp is None:
                self._pripoj()
            try:
                self.smtp.send_message(m)
                return
            except smtplib.SMTPRecipientsRefused as e:
                kod, odp = next(iter(e.recipients.values()))
                self.smtp.rset()
                raise (Odmitnuto if 500 <= kod < 600 else Chyba)(_odpoved(kod, odp)) from e
            except (smtplib.SMTPServerDisconnected, ConnectionError) as e:       # it hung up between two messages: once more
                self.smtp = None
                if pokus == 2:
                    raise Chyba(_duvod(e)) from e
            except (OSError, smtplib.SMTPException) as e:
                self._zavri()
                raise Chyba(_duvod(e)) from e


def zprava(od: str, komu: str, predmet: str, text: str, telo: str, odhlasit: str | None = None) -> EmailMessage:
    m = EmailMessage()
    jmeno, _, domena = od.partition("@")
    m["From"] = Address(config.get().portal.nazev, jmeno, domena)
    m["To"] = komu
    m["Subject"] = " ".join(predmet.split())[:150]
    m["Date"] = format_datetime(cas.ted())
    m["Message-ID"] = make_msgid(domain=domena)
    m["Auto-Submitted"] = "auto-generated"
    if k := config.get().portal.kontakt:
        m["Reply-To"] = k
    if odhlasit:
        m["List-Unsubscribe"] = f"<{odhlasit}>"
        m["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
        m["Precedence"] = "bulk"
    m.set_content(text)
    m.add_alternative(telo, subtype="html")
    return m


# --- the look ---------------------------------------------------------------------------------------------------

def _e(s) -> str:
    return html.escape(str(s or ""), quote=True)


def ramec(nadpis: str, uvod: str, telo: str, paticka: str) -> str:
    """The HTML of a message: plain blocks with their styles in place, which every mail program can show. `telo` and `paticka` are HTML."""
    p = config.get().portal
    z = p.znacka
    text = z.barva_textu or "#191c1f"
    return f"""<!DOCTYPE html><html lang="cs"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{_e(nadpis)}</title></head>
<body style="margin:0;padding:0;background:#ffffff;color:{text};font:16px/1.5 Roboto,Helvetica,Arial,sans-serif">
<div style="display:none;max-height:0;overflow:hidden">{_e(uvod)}</div>
<div style="background:{z.barva};color:#ffffff;padding:14px 20px;font-weight:bold"><div style="max-width:600px;margin:0 auto">{_e(p.nazev)}</div></div>
<div style="max-width:600px;margin:0 auto;padding:22px 20px 8px"><h1 style="margin:0 0 6px;font-size:24px;line-height:1.25">{_e(nadpis)}</h1>
{telo}
<div style="margin:30px 0 0;padding:14px 0 24px;border-top:1px solid #d6dbe0;font-size:14px;color:#555555">{paticka}</div></div></body></html>"""


def tlacitko(url: str, text: str) -> str:
    return (f'<p style="margin:22px 0"><a href="{_e(url)}" style="display:inline-block;background:{config.get().portal.znacka.barva};color:#ffffff;'
            f'padding:13px 22px;border-radius:3px;text-decoration:none;font-weight:bold">{_e(text)}</a></p>')


def odkaz(url: str, text: str) -> str:
    return f'<a href="{_e(url)}" style="color:{config.get().portal.znacka.barva_odkazu or config.get().portal.znacka.barva}">{_e(text)}</a>'
