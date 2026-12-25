"""Other models than Claude: the adapter for OpenAI-compatible services (petka.llm.OpenAICompatible)
with a fake service (httpx.MockTransport); what goes out and how answers are checked."""

import json
from pathlib import Path

import httpx
import pytest

from petka import llm

SCHEMA = {"type": "object", "properties": {"nazev": {"type": "string"}}, "required": ["nazev"],
          "additionalProperties": False}
PDF = min((Path(__file__).parents[1] / "priklady" / "pardubice" / "usneseni" / "pdf").glob("*.pdf"))


def _service(answers: list, seen: list):
    """A fake chat completions endpoint: each request gets the next answer (status, json)."""
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append({"url": str(request.url), "auth": request.headers.get("authorization"),
                     "body": json.loads(request.content)})
        status, body = answers.pop(0)
        return httpx.Response(status, json=body) if isinstance(body, dict) else httpx.Response(status, text=body)
    return httpx.Client(transport=httpx.MockTransport(handler))


def _ok(content: str, finish="stop") -> tuple:
    return 200, {"model": "m", "choices": [{"message": {"content": content}, "finish_reason": finish}],
                 "usage": {"prompt_tokens": 120, "completion_tokens": 30}}


def _adapter(answers, seen, env=None, **kw):
    return llm.OpenAICompatible("model-x", "https://ai.example/v1", "tajne", backend="mistral",
                                env=env or {}, http=_service(answers, seen), **kw)


def test_backends_from_the_environment():
    assert isinstance(llm.from_env({}), llm.AnthropicAPI)
    assert isinstance(llm.from_env({"LLM_BACKEND": "claude-cli"}), llm.ClaudeCLI)
    m = llm.from_env({"LLM_BACKEND": "mistral", "LLM_MODEL": "mistral-x", "LLM_API_KEY": "k"})
    assert isinstance(m, llm.OpenAICompatible) and m.base_url == "https://api.mistral.ai/v1"
    assert m.model_id == "mistral:mistral-x" and m.backend == "mistral"
    o = llm.from_env({"LLM_BACKEND": "ollama", "LLM_MODEL": "qwen", "LLM_BASE_URL": "http://ollama:11434/v1"})
    assert o.base_url == "http://ollama:11434/v1" and o.api_key == ""
    assert llm.from_env({"LLM_BACKEND": "openai", "LLM_MODEL": "a"}, model="b").model == "b"
    with pytest.raises(llm.LLMError, match="LLM_MODEL"):
        llm.from_env({"LLM_BACKEND": "openai"})
    # a typo must not quietly send the documents to another service
    with pytest.raises(llm.LLMError, match="mistrall"):
        llm.from_env({"LLM_BACKEND": "mistrall", "LLM_MODEL": "a", "ANTHROPIC_API_KEY": "k"})
    assert not llm.available({"LLM_BACKEND": "mistrall", "ANTHROPIC_API_KEY": "k"})


def test_when_a_model_is_available():
    assert not llm.available({}) and llm.available({"ANTHROPIC_API_KEY": "k"})
    assert llm.available({"LLM_BACKEND": "claude-cli"})
    assert not llm.available({"LLM_BACKEND": "openai", "LLM_MODEL": "a"})          # no key
    assert llm.available({"LLM_BACKEND": "openai", "LLM_MODEL": "a", "LLM_API_KEY": "k"})
    assert llm.available({"LLM_BACKEND": "ollama", "LLM_MODEL": "qwen"})            # local, no key
    assert not llm.available({"LLM_BACKEND": "ollama"})                              # no model
    assert llm.is_claude({}) and not llm.is_claude({"LLM_BACKEND": "gemini"})


def test_structured_answer_with_the_schema():
    seen = []
    a = _adapter([_ok('{"nazev": "Prodej pozemku"}')], seen)
    totals = llm.track_usage()
    assert a.structured("Systém", "Text", SCHEMA) == {"nazev": "Prodej pozemku"}
    req = seen[0]
    assert req["url"] == "https://ai.example/v1/chat/completions" and req["auth"] == "Bearer tajne"
    assert req["body"]["model"] == "model-x" and req["body"]["max_tokens"] == 64000
    assert req["body"]["messages"][0] == {"role": "system", "content": "Systém"}
    assert req["body"]["response_format"]["json_schema"]["schema"] == SCHEMA
    assert "reasoning_effort" not in req["body"]
    assert (totals["calls"], totals["input"], totals["output"]) == (1, 120, 30)


def test_answers_are_checked_against_the_schema():
    with pytest.raises(llm.LLMError, match="schema"):
        _adapter([_ok('{"jmeno": 1}')], []).structured("S", "U", SCHEMA)
    with pytest.raises(llm.LLMError, match="truncated"):
        _adapter([_ok('{"nazev": "x', finish="length")], []).structured("S", "U", SCHEMA)
    # fenced or with words around it, as some models answer
    assert _adapter([_ok('Tady je:\n```json\n{"nazev": "x"}\n```')], []).structured("S", "U", SCHEMA) == {"nazev": "x"}


def test_a_service_without_json_schema_gets_the_schema_in_the_prompt():
    seen = []
    a = _adapter([(400, '{"error": "response_format json_schema is not supported"}'), _ok('{"nazev": "x"}')], seen)
    assert a.structured("Systém", "U", SCHEMA) == {"nazev": "x"}
    assert seen[1]["body"]["response_format"] == {"type": "json_object"}
    assert "JSON Schema" in seen[1]["body"]["messages"][0]["content"]


def test_newer_openai_models_get_max_completion_tokens():
    seen = []
    a = _adapter([(400, "Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens' instead."),
                  _ok('{"nazev": "x"}')], seen, env={"LLM_REASONING": "1"})
    a.structured("S", "U", SCHEMA, effort="max")
    assert "max_tokens" not in seen[1]["body"] and seen[1]["body"]["max_completion_tokens"] == 64000
    assert seen[1]["body"]["reasoning_effort"] == "high"


def test_other_errors_are_not_retried_into_silence(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    seen = []
    with pytest.raises(llm.LLMError, match="401"):
        _adapter([(401, '{"error": "bad key"}')], seen).structured("S", "U", SCHEMA)
    assert len(seen) == 1
    seen = []
    assert _adapter([(429, "{}"), (503, "{}"), _ok('{"nazev": "x"}')], seen).structured("S", "U", SCHEMA)
    assert len(seen) == 3


def test_gemini_ways(monkeypatch, caplog):
    caplog.set_level("INFO", logger="petka.llm")
    """Gemini names the schema differently when it refuses it, says in the body how long to wait and
    counts its thinking only in the total."""
    slept, seen = [], []
    monkeypatch.setattr(llm.time, "sleep", slept.append)
    busy = '[{"error": {"code": 429, "details": [{"@type": "RetryInfo", "retryDelay": "34.5s"}]}}]'
    ok = _ok('{"nazev": "x"}')
    ok[1]["usage"]["total_tokens"] = 400
    totals = llm.track_usage()
    a = _adapter([(429, busy), (400, '[{"error": {"code": 400, "message": "The specified schema has too many states"}}]'), ok], seen)
    assert a.structured("Systém", "U", SCHEMA) == {"nazev": "x"}
    assert slept == [34.5] and seen[2]["body"]["response_format"] == {"type": "json_object"}
    assert (totals["input"], totals["output"]) == (120, 280)
    assert "čekám na odpověď" in caplog.text and "zkusím to znovu za 34 s" in caplog.text and "out=280" in caplog.text
    # the daily limit: no hours of waiting, the job says what happened and tries again next time
    with pytest.raises(llm.LLMError, match="429"):
        _adapter([(429, busy.replace("34.5s", "40000s"))], []).structured("S", "U", SCHEMA)
    assert slept == [34.5]


def test_pdfs_go_as_text_or_as_page_images(tmp_path):
    seen = []
    a = _adapter([_ok('{"nazev": "x"}')], seen)
    a.structured_files("S", "Napiš kartu.", [PDF], SCHEMA)
    parts = seen[0]["body"]["messages"][1]["content"]
    assert parts[0]["type"] == "text" and parts[0]["text"].startswith(f"Příloha {PDF.name} (text dokumentu)")
    assert parts[-1] == {"type": "text", "text": "Napiš kartu."}
    seen = []
    a = _adapter([_ok('{"nazev": "x"}')], seen, env={"LLM_PDF": "obrazky", "LLM_PDF_STRAN": "2"})
    a.structured_files("S", "U", [PDF], SCHEMA)
    images = [p for p in seen[0]["body"]["messages"][1]["content"] if p["type"] == "image_url"]
    assert 1 <= len(images) <= 2 and images[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    seen = []
    a = _adapter([_ok('{"nazev": "x"}')], seen, env={"LLM_PDF": "soubor"})
    a.structured_files("S", "U", [PDF], SCHEMA)
    f = seen[0]["body"]["messages"][1]["content"][0]
    assert f["type"] == "file" and f["file"]["file_data"].startswith("data:application/pdf;base64,")


def test_claude_specific_models_only_with_claude(monkeypatch):
    """The deska check's stronger model and the writer's Sonnet are Claude names: with another
    service they'd break every call, so the service's own models are used."""
    import importlib

    from petka.uredni_deska import digest, score
    monkeypatch.setenv("LLM_BACKEND", "mistral")
    monkeypatch.setenv("LLM_MODEL", "mistral-velky")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.delenv("LLM_REVIEW_MODEL", raising=False)
    try:
        assert importlib.reload(score).REVIEW_MODEL is None
        w = digest.writer_llm()
        assert isinstance(w, llm.OpenAICompatible) and w.model == "mistral-velky"
        monkeypatch.setenv("LLM_DESKA_MODEL", "mistral-maly")
        assert digest.writer_llm().model == "mistral-maly"
    finally:
        monkeypatch.undo()
        importlib.reload(score)


def test_model_command_tries_the_chosen_service(monkeypatch, capsys):
    """`petka model`: missing settings are named; a wrong amount in the answer is not a pass."""
    import argparse

    from petka import cli
    a = argparse.Namespace(pdf=None)
    monkeypatch.setenv("LLM_BACKEND", "mistral")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    assert cli.model_cmd(a) == 1 and "LLM_MODEL" in capsys.readouterr().err
    monkeypatch.setenv("LLM_MODEL", "m")
    monkeypatch.setenv("LLM_API_KEY", "tajne")
    for amount, code in ((300400, 0), (3004, 1)):
        fake = _adapter([_ok(json.dumps({"nazev": "Prodej", "shrnuti": "Věta.", "castka_kc": amount}))], [])
        monkeypatch.setattr(llm, "default", lambda fake=fake: fake)
        assert cli.model_cmd(a) == code
        assert "tajne" not in capsys.readouterr().out


def test_pages_name_the_model_really_used():
    """The privacy page says whom the documents go to: it follows the settings."""
    assert llm.label({}) == ("", "")                         # no model set: no name
    assert llm.label({"ANTHROPIC_API_KEY": "k"}) == ("Claude", "Anthropic")
    m = {"LLM_BACKEND": "mistral", "LLM_MODEL": "m", "LLM_API_KEY": "k"}
    assert llm.label(m) == ("Mistral", "Mistral AI")
    assert llm.label({"LLM_BACKEND": "ollama", "LLM_MODEL": "qwen"}) == ("qwen", "vlastní server portálu")
    assert llm.label({**m, "LLM_BASE_URL": "https://x/v1"}) == ("m", "")
    assert llm.label({**m, "LLM_POPIS": "Llama | e-INFRA CZ"}) == ("Llama", "e-INFRA CZ")


def test_the_cheaper_tier_and_the_standard_one_when_it_is_full(monkeypatch, caplog):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    tarif = {"LLM_TARIF": "flex"}
    seen = []
    assert _adapter([_ok('{"nazev": "x"}')], seen, env=tarif).structured("s", "u", SCHEMA) == {"nazev": "x"}
    assert [b["body"].get("service_tier") for b in seen] == ["flex"]

    seen, plno = [], (503, {"error": {"message": "at capacity"}})
    with caplog.at_level("INFO", logger="petka.llm"):
        assert _adapter([plno, plno, plno, _ok('{"nazev": "x"}')], seen, env=tarif).structured("s", "u", SCHEMA) == {"nazev": "x"}
    assert [b["body"].get("service_tier") for b in seen] == ["flex", "flex", "flex", None]
    assert "za běžnou cenu" in caplog.text

    seen = []
    _adapter([_ok('{"nazev": "x"}')], seen).structured("s", "u", SCHEMA)
    assert "service_tier" not in seen[0]["body"]                     # not asked for: not sent
