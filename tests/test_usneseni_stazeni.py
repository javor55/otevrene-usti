"""`pipeline.fetch` when a town's web is down: every organ on its own, nothing known gets lost."""

import datetime as dt
from types import SimpleNamespace

import httpx
import pytest

from petka import config
from petka.usneseni import pipeline, scrape, store


def _http_chyba(code=502):
    req = httpx.Request("GET", "https://ex.org/")
    return httpx.HTTPStatusError("x", request=req, response=httpx.Response(code, request=req))


@pytest.fixture
def web(tmp_path, monkeypatch):
    """Two organs with four meetings each; `web.dole` are organs whose page fails, `web.pdf` failing PDFs."""
    w = SimpleNamespace(dole=set(), pdf=set(), stazeno=[])
    monkeypatch.setattr(store, "DATA", tmp_path)
    organy = [SimpleNamespace(id=i, body="zmo", zapisy=True) for i in ("zm", "zmo-a")]
    monkeypatch.setattr(config, "get", lambda: SimpleNamespace(organy=organy))
    monkeypatch.setattr(pipeline, "since", lambda: None)
    monkeypatch.setattr(pipeline, "pdf_text", lambda pdf: "usnesení " * 100)

    def index(http, o):
        if o.id in w.dole:
            raise _http_chyba()
        return [scrape.Document(body="zmo", organ=o.id, year=2026, url=f"https://ex.org/{o.id}/{n}.pdf", title=str(n),
                                number=n, kind="radne", date=dt.date(2026, 1, n)) for n in range(1, 5)]

    def download(http, url):
        w.stazeno.append(url)
        if url in w.pdf:
            raise _http_chyba(500)
        return url.encode(), url
    monkeypatch.setattr(scrape, "index_organ", index)
    monkeypatch.setattr(scrape, "download", download)
    return w


def test_an_organ_whose_web_is_down_keeps_its_documents_and_the_others_go_on(web):
    web.dole = {"zm"}
    failures = []
    assert len(pipeline.fetch(failures=failures)) == 4 and len(pipeline.meeting_ids()) == 4
    assert failures == ["zm: stránka s usneseními nejde načíst (HTTP 502), zůstává dosavadních 0 dokumentů"]
    assert set(store.stazeno()) == {"zmo-a"}                 # /zdroje says since when the other one is out
    web.dole = set()
    assert len(pipeline.fetch()) == 4 and len(pipeline.meeting_ids()) == 8
    web.dole, web.stazeno = {"zm", "zmo-a"}, []
    assert pipeline.fetch() == [] and len(pipeline.meeting_ids()) == 8 and web.stazeno == []


def test_a_document_that_does_not_download_waits_for_the_next_run(web):
    web.pdf = {"https://ex.org/zm/2.pdf"}
    failures = []
    assert len(pipeline.fetch(failures=failures)) == 7
    assert failures == ["zm-2026-01-02-2: PDF nejde stáhnout (HTTP 500)"]
    web.pdf, web.stazeno = set(), []
    assert pipeline.fetch() == ["zm-2026-01-02-2"] and web.stazeno == ["https://ex.org/zm/2.pdf"]


def test_a_web_that_stops_answering_is_not_asked_for_hundreds_of_documents(web):
    web.pdf = {f"https://ex.org/zm/{n}.pdf" for n in range(1, 5)}
    failures = []
    assert len(pipeline.fetch(failures=failures)) == 4
    assert len([u for u in web.stazeno if "/zm/" in u]) == pipeline.MAX_DOWNLOAD_FAILS and "počkají" in failures[-1]


def test_nothing_known_and_nothing_found_is_an_error(web):
    """Loading an empty index would delete the meetings the database has."""
    web.dole = {"zm", "zmo-a"}
    with pytest.raises(RuntimeError, match="empty index.*HTTP 502"):
        pipeline.fetch()
