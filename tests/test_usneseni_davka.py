"""`petka update` over many meetings: a service that is down or out of credit must not use up the
attempts of documents that are all right."""

import httpx
import pytest

from petka import llm
from petka.usneseni import jobs, pipeline, store


@pytest.fixture
def davka(tmp_path, monkeypatch):
    """Twelve meetings ready for the model; returns how each run went."""
    monkeypatch.setattr(store, "DATA", tmp_path)
    (tmp_path / "text").mkdir()
    ids = [f"zmo-{i}" for i in range(1, 13)]
    for mid in ids:
        (tmp_path / "text" / f"{mid}.txt").write_text(f"zápis {mid}")
    monkeypatch.setattr(store, "seed", lambda: None)
    monkeypatch.setattr(store, "extracted", lambda mid, stage: None)
    monkeypatch.setattr(pipeline, "fetch", lambda **kw: [])
    monkeypatch.setattr(pipeline, "meeting_ids", lambda: ids)
    monkeypatch.setattr(pipeline, "can_enrich", lambda: False)
    monkeypatch.setattr(pipeline, "summarize", lambda m: str(m))
    from petka.usneseni import geo
    monkeypatch.setattr(geo, "build", lambda: None)
    nahrano = []
    monkeypatch.setattr(jobs, "load", lambda ids: nahrano.append(ids))
    monkeypatch.setattr(jobs, "embed", lambda: None)
    monkeypatch.setattr(jobs, "export", lambda: None)

    class Conn:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, *a): return []
    monkeypatch.setattr(jobs.db, "connect", lambda: Conn())
    zprava = {}
    monkeypatch.setattr(jobs, "_report", lambda changed, done, todo, failures: zprava.update(failures=failures))

    def beh(process):
        tried = []

        def one(mid, **kw):
            tried.append(mid)
            return process(mid)
        monkeypatch.setattr(pipeline, "process", one)
        nahrano.clear()
        try:
            jobs.update()
        except SystemExit:
            pass
        return tried, zprava["failures"], len(nahrano)
    return beh


def test_no_credit_stops_the_run_and_costs_no_attempts(davka):
    def bez_kreditu(mid):
        raise llm.ServiceError("gemini 429: prepayment credits are depleted", 429)
    for _ in range(3):                                       # more runs than MAX_ATTEMPTS
        tried, failures, _n = davka(bez_kreditu)
        assert len(tried) == jobs.FAILS_IN_A_ROW and "zbylých 7 jednání počká" in failures[-1]
    assert jobs._attempts() == {}
    tried, failures, _n = davka(lambda mid: mid)             # credit is back: all of them, none put aside
    assert len(tried) == 12 and failures == []


def test_a_bad_document_is_still_put_aside(davka):
    def jeden_spatny(mid):
        if mid == "zmo-3":
            raise RuntimeError("enrich: chybí usnesení")
        return mid
    assert [len(davka(jeden_spatny)[0]) for _ in range(3)] == [12, 12, 11]


def test_long_runs_show_what_is_ready(davka, monkeypatch):
    monkeypatch.setattr(jobs, "LOAD_EVERY", 5)
    assert davka(lambda mid: mid)[2] == 3                    # after 5 and 10, and at the end


def test_what_counts_as_the_service():
    down = llm.service_down
    assert all(down(llm.ServiceError("x", s)) for s in (401, 402, 403, 429, 500, 503))
    assert down(llm.ServiceError("API key not valid", 400)) and not down(llm.ServiceError("too many states", 400))
    assert down(llm.ServiceError("x", 0)) and not down(httpx.ReadTimeout("x"))
    assert not down(httpx.ConnectError("x"))                 # a town's web, not the model
    assert not down(llm.LLMError("output truncated at max_tokens")) and not down(RuntimeError("x"))


def test_a_run_without_credit_goes_on_by_itself(davka):
    """Only when the service still refused at the end; one bad answer in the middle is not an outage."""
    from petka import beh
    from petka.beh import zivot

    def spust(process):
        ceka = []
        beh.run("update", execute=lambda argv: davka(process) and 0, record=lambda *a: None, notify=lambda *a: None,
                navazat=lambda *a: ceka.append(a[0]))
        return ceka

    def bez_kreditu(mid):
        raise llm.ServiceError("Your prepayment credits are depleted", 402)
    assert spust(bez_kreditu) == ["update"] and "kredit" in zivot.model_vypadek()["duvod"]
    assert "kredit" in davka(bez_kreditu)[1][0]                          # said in Czech, not the service's JSON
    assert spust(lambda mid: bez_kreditu(mid) if mid == "zmo-3" else mid) == []


def test_searching_by_meaning_is_optional(monkeypatch):
    monkeypatch.setattr(jobs.embedder, "URL", "")
    monkeypatch.setattr(jobs.db, "connect", lambda: pytest.fail("nothing to do without EMBED_URL"))
    jobs.embed()
