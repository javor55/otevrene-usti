"""After the web starts, it opens its own main pages once, so that the first visitor doesn't wait for
templates to compile and lists to load (docs/ZLEPSENI.md, 38). In a thread: the web answers meanwhile,
and nothing here can stop it."""

import logging
import threading
import time

import httpx

log = logging.getLogger("petka.web")


def stranky() -> list[str]:
    """The front page, the live pages of the header and the search."""
    from .. import nav
    return list(dict.fromkeys(["/", *(i.href for g in nav.SHOWN for i in g.items if i.href not in nav.SOON), "/hledat?q=ulice"]))


def zahrej(server, base: str) -> None:
    try:
        while not server.started:
            if server.should_exit:
                return
            time.sleep(0.1)
        # only now: importing the app's modules while the main thread imports them too can end in
        # _DeadlockError and the web doesn't start (28. 12. 2026)
        from .render import tpl
        t = time.monotonic()
        with httpx.Client(base_url=base, trust_env=False, timeout=30) as c:
            for url in stranky():
                if server.should_exit:
                    return
                try:
                    c.get(url)
                except httpx.HTTPError as e:
                    log.info("příprava stránky %s: %s", url, e)
        for name in tpl.env.list_templates(extensions=["html"]):
            tpl.env.get_template(name)
        log.info("hlavní stránky připravené za %.1f s", time.monotonic() - t)
    except Exception:
        log.warning("příprava stránek po startu", exc_info=True)


def spust(server, host: str, port: int) -> None:
    host = {"0.0.0.0": "127.0.0.1", "::": "[::1]"}.get(host, f"[{host}]" if ":" in host else host)
    threading.Thread(target=zahrej, args=(server, f"http://{host}:{port}"), name="zahrati", daemon=True).start()
