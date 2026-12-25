"""Structured-output calls to a language model, one interface with three adapters.

- `AnthropicAPI`: Claude through the Anthropic SDK with ANTHROPIC_API_KEY (the default).
- `ClaudeCLI`: `claude -p --json-schema` on a Claude subscription (backfills, run from a machine
  where Claude Code is logged in). No tools, no settings, no MCP – just the prompt and the schema,
  so the result is the same as through the API.
- `OpenAICompatible`: any service with the OpenAI chat completions API – OpenAI, Mistral, Google
  Gemini, a local Ollama or vLLM (LLM_BACKEND=openai|mistral|gemini|ollama, or LLM_BASE_URL).
  PDFs go as their text, scans as page images (models without native PDF input).

All return the parsed JSON object that validates against `schema`. `default()` picks one from
the environment (LLM_BACKEND, LLM_MODEL, LLM_CLI_MODEL, LLM_BASE_URL, LLM_API_KEY); callers take
an `LLM` as a parameter so tests can hand them a fake.
"""

import base64
import functools
import json
import logging
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


class ServiceError(LLMError):
    """The service itself refused (`status_code`): a key, credit, a limit, an outage (0: no connection)."""

    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


def service_down(e: BaseException | None) -> bool:
    """Is it the service, not the document? A wrong key, no credit, a limit, an outage, no connection:
    the next document would end the same and this one is worth another try. A read timeout is not
    (a long document may cause it), nor a town's web that does not answer."""
    while e is not None:
        code = getattr(e, "status_code", None)
        if code in (401, 402, 403, 429) or (code or 0) >= 500:
            return True
        if code == 400 and re.search(r"api key|credit|billing", str(e), re.I):
            return True
        if code == 0 or type(e).__name__ == "APIConnectionError":
            return True
        e = e.__cause__
    return False


# --- usage (per thread, across adapters: one card is written by one model and checked by another)

_usage = threading.local()
_celkem = {"calls": 0, "input": 0, "output": 0}      # the whole process, every thread
_celkem_lock = threading.Lock()


def spotreba() -> dict:
    """What this process has used so far: a scheduled task is a process, so its run (petka.beh)."""
    with _celkem_lock:
        return dict(_celkem)


def track_usage() -> dict:
    """Start adding up what this thread's calls use; returns the running totals. `usd` is what the
    calls would cost through the API (the CLI reports it; on a subscription nothing is billed)."""
    _usage.totals = {"calls": 0, "input": 0, "cache_read": 0, "cache_write": 0, "output": 0, "usd": 0.0}
    return _usage.totals


def _add_usage(u: dict, usd: float = 0.0) -> None:
    with _celkem_lock:
        _celkem["calls"] += 1
        _celkem["input"] += sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        _celkem["output"] += u.get("output_tokens") or 0
    t = getattr(_usage, "totals", None)
    if t is not None:
        t["calls"] += 1
        t["input"] += u.get("input_tokens") or 0
        t["cache_read"] += u.get("cache_read_input_tokens") or 0
        t["cache_write"] += u.get("cache_creation_input_tokens") or 0
        t["output"] += u.get("output_tokens") or 0
        t["usd"] = round(t["usd"] + (usd or 0), 4)


# --- the interface -----------------------------------------------------------------------------

TRANSCRIBE_SYSTEM = ("Přepiš český úřední dokument (usnesení a zápis z jednání) přesně do prostého "
                     "textu. Zachovej pořadí, odstavce, číslování a všechna čísla a jména. Nic "
                     "nevynechávej, nic nepřidávej, neshrnuj.")
TRANSCRIBE_SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}},
                     "required": ["text"], "additionalProperties": False}


class LLM:
    """What callers see. `backend` names the adapter ("api", "claude-cli"); `model_id` is what a
    result records as its author."""

    backend: str = ""
    model_id: str = ""

    def structured(self, system: str, user: str, schema: dict, *, effort: str = "high",
                   max_tokens: int = 64000) -> dict:
        raise NotImplementedError

    def structured_files(self, system: str, user: str, files: list[Path], schema: dict, *,
                         effort: str = "high", max_tokens: int = 32000, model: str | None = None) -> dict:
        """Like `structured`, with PDFs/images for Claude to read (text and pictures). `model`
        overrides the adapter's default for this call."""
        raise NotImplementedError

    def transcribe_pdf(self, path: Path) -> str:
        """Text of a scanned PDF (no text layer). Rare – one ZMO record so far."""
        raise NotImplementedError

    track_usage = staticmethod(track_usage)


class AnthropicAPI(LLM):
    backend = "api"

    def __init__(self, model: str = "claude-opus-5-5"):
        self.model = model
        self.model_id = model

    def structured(self, system, user, schema, *, effort="high", max_tokens=64000):
        return self._call(system, [{"type": "text", "text": user}], schema, effort, max_tokens)

    def structured_files(self, system, user, files, schema, *, effort="high", max_tokens=32000, model=None):
        content = []
        for p in files:
            data = base64.standard_b64encode(p.read_bytes()).decode()
            if p.suffix.lower() == ".pdf":
                content.append({"type": "document", "title": p.name,
                                "source": {"type": "base64", "media_type": "application/pdf", "data": data}})
            else:
                media = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
                content.append({"type": "image", "source": {"type": "base64", "media_type": media, "data": data}})
        content.append({"type": "text", "text": user})
        return self._call(system, content, schema, effort, max_tokens, model=model)

    def transcribe_pdf(self, path):
        data = base64.standard_b64encode(path.read_bytes()).decode()
        return self._call(TRANSCRIBE_SYSTEM, [
            {"type": "document",
             "source": {"type": "base64", "media_type": "application/pdf", "data": data}},
            {"type": "text", "text": "Přepiš celý dokument."},
        ], TRANSCRIBE_SCHEMA, "medium", 64000)["text"]

    def _call(self, system: str, content: list, schema: dict, effort: str, max_tokens: int,
              model: str | None = None) -> dict:
        import anthropic

        try:
            msg = self._stream(anthropic.Anthropic(), system, content, effort, max_tokens, model,
                               {"type": "json_schema", "schema": schema})
        except anthropic.BadRequestError as e:
            if not too_complex(e):
                raise
            # the API compiles the schema into a grammar with a size limit; a schema over it
            # (the parse of a meeting) goes as text and the answer is checked here instead
            log.warning("schema too large for structured output, validating locally")
            msg = self._stream(anthropic.Anthropic(), system + schema_prompt(schema), content, effort,
                               max_tokens, model, None)
            return _finish(msg, schema)
        return _finish(msg, None)

    def _stream(self, client, system, content, effort, max_tokens, model, fmt):
        output_config = {"effort": effort, **({"format": fmt} if fmt else {})}
        with client.beta.messages.stream(
            model=model or self.model,
            max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": content}],
            output_config=output_config,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            msg = stream.get_final_message()
        # here, not after the answer is checked: a refused or invalid one is paid for as well
        u = msg.usage
        _add_usage({k: getattr(u, k, None) for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                                     "cache_creation_input_tokens")})
        return msg


def too_complex(e: Exception) -> bool:
    """A 400 saying the schema is too big or complex for structured outputs."""
    m = str(getattr(e, "message", "") or e).lower()
    return "grammar" in m and ("too large" in m or "too complex" in m)


def schema_prompt(schema: dict) -> str:
    return ("\n\nOdpověz jediným objektem JSON (bez dalšího textu a bez ```), který odpovídá "
            "tomuto JSON Schema:\n" + json.dumps(schema, ensure_ascii=False))


def extract_json(text: str) -> dict:
    """The JSON object in a free-text answer (it may be fenced or have words around it)."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        t = t.rsplit("```", 1)[0]
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        a, b = t.find("{"), t.rfind("}")
        if a < 0 or b < a:
            raise LLMError("no JSON object in the answer") from None
        try:
            return json.loads(t[a:b + 1])
        except json.JSONDecodeError as e:
            raise LLMError(f"invalid JSON in the answer: {e}") from e


def _finish(msg, schema: dict | None) -> dict:
    """The answer of a finished message; with `schema` parsed from free text and validated."""
    if msg.stop_reason == "refusal":
        raise LLMError(f"refused: {msg.stop_details}")
    if msg.stop_reason == "max_tokens":
        raise LLMError("output truncated at max_tokens")
    text = "".join(b.text for b in msg.content if b.type == "text")
    u = msg.usage
    log.info("llm api model=%s in=%s cache_read=%s out=%s", msg.model, u.input_tokens,
             u.cache_read_input_tokens, u.output_tokens)
    if schema is None:
        return json.loads(text)
    import jsonschema
    out = extract_json(text)
    try:
        jsonschema.validate(out, schema)
    except jsonschema.ValidationError as e:
        raise LLMError(f"answer does not match the schema: {e.message} at {list(e.absolute_path)}") from e
    return out


class ClaudeCLI(LLM):
    backend = "claude-cli"

    def __init__(self, model: str = "opus"):
        self.model = model
        self.model_id = f"cli:{model}"

    def structured(self, system, user, schema, *, effort="high", max_tokens=64000):
        return self._call(system, user, schema)

    def structured_files(self, system, user, files, schema, *, effort="high", max_tokens=32000, model=None):
        # the model may read these files and nothing else: run in their directory and allow
        # Read only there (the attachments come from outside; don't hand them the machine)
        dirs = sorted({str(p.resolve().parent) for p in files})
        if len(dirs) != 1:
            raise LLMError("claude-cli: attachments must be in one directory")
        listing = "\n".join(f"- {p.resolve()}" for p in files)
        return self._call(system, f"{user}\n\nPřílohy (přečti je nástrojem Read):\n{listing}", schema,
                          tools="Read", allowed=f"Read({dirs[0]}/**)", cwd=dirs[0], model=model)

    def transcribe_pdf(self, path):
        return self._call(TRANSCRIBE_SYSTEM, f"Přepiš soubor {path.resolve()} (použij nástroj Read).",
                          TRANSCRIBE_SCHEMA, tools="Read", add_dir=str(path.resolve().parent))["text"]

    def _call(self, system: str, user: str, schema: dict, tools: str = "", add_dir: str | None = None,
              allowed: str | None = None, cwd: str = "/tmp", model: str | None = None) -> dict:
        cmd = ["claude", "-p", "--model", model or self.model, "--output-format", "json",
               "--no-session-persistence", "--setting-sources", "", "--strict-mcp-config",
               "--disable-slash-commands", "--tools", tools, "--system-prompt", system,
               "--json-schema", json.dumps(schema, ensure_ascii=False)]
        if tools:
            cmd += ["--allowedTools", allowed or tools]
        if add_dir:
            cmd += ["--add-dir", add_dir]
        proc = subprocess.run(cmd, input=user, capture_output=True, text=True, timeout=1800,
                              cwd=cwd)
        try:
            res = json.loads(proc.stdout)
        except json.JSONDecodeError as e:
            raise LLMError(f"claude -p failed ({proc.returncode}): {proc.stderr[-2000:]}") from e
        if res.get("is_error") or res.get("structured_output") is None:
            raise LLMError(f"claude -p error: {str(res.get('result'))[:2000]}")
        u = res.get("usage", {})
        _add_usage(u, res.get("total_cost_usd"))
        log.info("llm cli in=%s cache_read=%s out=%s", u.get("input_tokens"),
                 u.get("cache_read_input_tokens"), u.get("output_tokens"))
        return res["structured_output"]


# --- OpenAI-compatible services ------------------------------------------------------------------

# LLM_BACKEND names a service; LLM_BASE_URL overrides the address (an own vLLM, a proxy, …)
OPENAI_URLS = {
    "openai": "https://api.openai.com/v1",
    "mistral": "https://api.mistral.ai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "ollama": "http://localhost:11434/v1",
}
MAX_WAIT = 90             # seconds a call waits when the service says it has had enough
PDF_TEXT_MIN = 300        # fewer non-space characters than this: a scan, sent as page images


class OpenAICompatible(LLM):
    """Chat completions with a JSON schema (`response_format`), the answer checked here against the
    schema whatever the service promises. Settings (environment):

    - LLM_PDF: `text` (default: a PDF's text, a scan as page images), `obrazky` (always page
      images: plans and maps in the notices are seen, needs a vision model), `soubor` (the PDF
      itself as a `file` part; OpenAI);
    - LLM_PDF_STRAN: at most this many page images per PDF (default 8);
    - LLM_REASONING: `1` sends `reasoning_effort` (models that think: OpenAI o-series, gpt-5…);
    - LLM_TARIF: sent as `service_tier`; `flex` is half the price for a slower answer (Gemini,
      OpenAI). With no capacity left there, the last try goes at the standard price.
    """

    def __init__(self, model: str, base_url: str, api_key: str = "", backend: str = "openai",
                 env=os.environ, http=None):
        if not model:
            raise LLMError(f"LLM_BACKEND={backend}: chybí LLM_MODEL (název modelu u služby)")
        self.model, self.base_url, self.api_key = model, base_url.rstrip("/"), api_key
        self.backend, self.model_id = backend, f"{backend}:{model}"
        self.pdf_mode = env.get("LLM_PDF") or "text"
        self.pdf_pages = int(env.get("LLM_PDF_STRAN") or 8)
        self.reasoning = env.get("LLM_REASONING") == "1"
        self.tier = (env.get("LLM_TARIF") or "").strip()
        self._http = http
        self._tokens_param = "max_tokens"

    def structured(self, system, user, schema, *, effort="high", max_tokens=64000):
        return self._call(system, [{"type": "text", "text": user}], schema, effort, max_tokens)

    def structured_files(self, system, user, files, schema, *, effort="high", max_tokens=32000, model=None):
        content = []
        for p in files:
            content += self._file_parts(Path(p))
        content.append({"type": "text", "text": user})
        return self._call(system, content, schema, effort, max_tokens, model=model)

    def transcribe_pdf(self, path):
        content = [*self._page_images(Path(path), limit=60), {"type": "text", "text": "Přepiš celý dokument."}]
        return self._call(TRANSCRIBE_SYSTEM, content, TRANSCRIBE_SCHEMA, "medium", 64000)["text"]

    # attachments: what any vision model takes (text and images), the PDF itself only on request

    def _file_parts(self, p: Path) -> list[dict]:
        if p.suffix.lower() != ".pdf":
            media = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
            return [_image_part(p.read_bytes(), media)]
        if self.pdf_mode == "soubor":
            data = base64.standard_b64encode(p.read_bytes()).decode()
            return [{"type": "file", "file": {"filename": p.name, "file_data": f"data:application/pdf;base64,{data}"}}]
        if self.pdf_mode == "obrazky":
            return [{"type": "text", "text": f"Příloha {p.name} (stránky jako obrázky):"}, *self._page_images(p)]
        text = _pdf_text(p)
        if len("".join(text.split())) >= PDF_TEXT_MIN:
            return [{"type": "text", "text": f"Příloha {p.name} (text dokumentu):\n{text[:120_000]}"}]
        return [{"type": "text", "text": f"Příloha {p.name} (sken, stránky jako obrázky):"}, *self._page_images(p)]

    def _page_images(self, p: Path, limit: int | None = None) -> list[dict]:
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["pdftoppm", "-jpeg", "-r", "100", "-l", str(limit or self.pdf_pages), str(p),
                            str(Path(d) / "s")], check=True, capture_output=True, timeout=300)
            return [_image_part(f.read_bytes(), "image/jpeg") for f in sorted(Path(d).glob("s*.jpg"))]

    # the call

    def _call(self, system, content, schema, effort, max_tokens, model=None) -> dict:
        body = {"model": model or self.model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": "odpoved", "schema": schema, "strict": False}}}
        if self.tier:
            body["service_tier"] = self.tier
        if self.reasoning:
            body["reasoning_effort"] = {"max": "high", "xhigh": "high"}.get(effort, effort)
        try:
            res = self._post(body, max_tokens)
        except LLMError as e:
            # „response_format“ (OpenAI, Mistral), „response_schema“ or „the specified schema…“ (Gemini)
            if "response_format" not in str(e) and not (" 400:" in str(e) and "schema" in str(e).lower()):
                raise
            # a service without JSON schemas: the schema goes into the prompt, the answer is checked here
            log.warning("%s: no json_schema support, schema in the prompt", self.backend)
            body["messages"][0]["content"] = system + schema_prompt(schema)
            body["response_format"] = {"type": "json_object"}
            try:
                res = self._post(body, max_tokens)
            except LLMError as e2:
                if "response_format" not in str(e2):
                    raise
                del body["response_format"]
                res = self._post(body, max_tokens)
        return self._finish(res, schema)

    def _post(self, body: dict, max_tokens: int) -> dict:
        import httpx
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        http = self._http or httpx.Client(timeout=900)
        for attempt in range(4):
            # an answer takes minutes at times; without a word of it the job looks stuck
            log.info("%s %s: dotaz odeslán, čekám na odpověď (může trvat i několik minut)", self.backend, body["model"])
            start = time.monotonic()
            try:
                r = http.post(f"{self.base_url}/chat/completions", headers=headers,
                              json={**body, self._tokens_param: max_tokens})
            except httpx.ConnectError as e:
                raise ServiceError(f"{self.backend}: služba neodpovídá ({e})", 0) from e
            except httpx.ReadTimeout:
                if "service_tier" not in body or attempt == 3:
                    raise
                body = self._standard(body, "neodpověděl včas")
                continue
            log.info("%s: odpověď %s za %.0f s", self.backend, r.status_code, time.monotonic() - start)
            if r.status_code == 400 and self._tokens_param == "max_tokens" and "max_completion_tokens" in r.text:
                self._tokens_param = "max_completion_tokens"     # OpenAI's newer models
                continue
            if r.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                if attempt == 2 and "service_tier" in body:
                    body = self._standard(body, "nemá volnou kapacitu")
                wait = _retry_after(r) or 2 ** (attempt + 2)
                if wait <= MAX_WAIT:          # longer: a daily limit, the next run of the job tries again
                    log.info("%s: služba je zaneprázdněná nebo na limitu, zkusím to znovu za %.0f s", self.backend, wait)
                    time.sleep(wait)
                    continue
            if r.status_code >= 400:
                raise ServiceError(f"{self.backend} {r.status_code}: {r.text[:2000]}", r.status_code)
            return r.json()
        raise LLMError(f"{self.backend}: no answer after retries")

    def _standard(self, body: dict, why: str) -> dict:
        """The same call without the cheaper tier: a document is not left unread over the price."""
        log.info("%s: tarif %s %s, další pokus jde za běžnou cenu", self.backend, body["service_tier"], why)
        return {k: v for k, v in body.items() if k != "service_tier"}

    def _finish(self, res: dict, schema: dict) -> dict:
        import jsonschema
        u = res.get("usage") or {}
        cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0      # part of prompt_tokens
        # Gemini leaves its thinking out of completion_tokens, though it is paid for: only the total has it
        output = max(u.get("completion_tokens") or 0, (u.get("total_tokens") or 0) - (u.get("prompt_tokens") or 0))
        _add_usage({"input_tokens": (u.get("prompt_tokens") or 0) - cached, "output_tokens": output,
                    "cache_read_input_tokens": cached})
        choice = (res.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        if msg.get("refusal"):
            raise LLMError(f"refused: {msg['refusal']}")
        if choice.get("finish_reason") == "length":
            raise LLMError("output truncated at max_tokens")
        log.info("llm %s model=%s in=%s out=%s", self.backend, res.get("model"), u.get("prompt_tokens"), output)
        text = msg.get("content") or ""
        if isinstance(text, list):          # some services answer in parts
            text = "".join(c.get("text", "") for c in text if isinstance(c, dict))
        out = extract_json(text)
        try:
            jsonschema.validate(out, schema)
        except jsonschema.ValidationError as e:
            raise LLMError(f"answer does not match the schema: {e.message} at {list(e.absolute_path)}") from e
        return out


def duvod(e: BaseException) -> str:
    """Why the service refused, for people; `e` is one that service_down() knows."""
    code = None
    while e is not None and code is None:
        code, posledni, e = getattr(e, "status_code", None), e, e.__cause__
    t = str(posledni).lower()
    if code == 402 or "credit" in t or "billing" in t or "prepay" in t:
        return "došel kredit, nebo není nastavené placení"
    if code in (400, 401, 403):
        return "služba odmítla klíč"
    if code == 429:
        return "vyčerpaný limit dotazů"
    return f"služba má výpadek (HTTP {code})" if code else "služba neodpovídá"


def _retry_after(r) -> float | None:
    """How many seconds the service asks to wait: the header, or Gemini's „retryDelay“ in the body."""
    m = re.fullmatch(r"\s*([\d.]+)\s*", r.headers.get("retry-after") or "") or \
        re.search(r'"retryDelay":\s*"([\d.]+)s"', r.text)
    return float(m.group(1)) if m else None


def _image_part(data: bytes, media: str) -> dict:
    return {"type": "image_url",
            "image_url": {"url": f"data:{media};base64,{base64.standard_b64encode(data).decode()}"}}


def _pdf_text(p: Path) -> str:
    return subprocess.run(["pdftotext", "-layout", str(p), "-"], capture_output=True, text=True,
                          timeout=300, check=False).stdout    # unreadable: no text, page images are tried


# --- the factory -------------------------------------------------------------------------------

def from_env(env=os.environ, model: str | None = None) -> LLM:
    """The adapter LLM_BACKEND names (`api` unless said otherwise); `model` overrides LLM_MODEL
    (a section's own model, e.g. LLM_DESKA_MODEL)."""
    backend = env.get("LLM_BACKEND") or "api"
    if backend == "claude-cli":
        return ClaudeCLI(model or env.get("LLM_CLI_MODEL") or "opus")
    if backend in OPENAI_URLS or env.get("LLM_BASE_URL"):
        return OpenAICompatible(model or env.get("LLM_MODEL", ""), env.get("LLM_BASE_URL") or OPENAI_URLS[backend],
                                env.get("LLM_API_KEY", ""), backend=backend if backend != "api" else "openai", env=env)
    if backend != "api":           # a typo must not quietly send the documents to another service
        raise LLMError(problem(env))
    return AnthropicAPI(model or env.get("LLM_MODEL") or "claude-opus-5-5")


def is_claude(env=os.environ) -> bool:
    """Claude through the API or the CLI (the Claude-specific defaults only apply then)."""
    return (env.get("LLM_BACKEND") or "api") in ("api", "claude-cli") and not env.get("LLM_BASE_URL")


def label(env=os.environ) -> tuple[str, str]:
    """(the model, who runs it) for the privacy page: „Claude“, „Anthropic“. It says whom the documents
    go to, so it must follow the settings; LLM_POPIS („Model|provozovatel“) overrides. Without a model
    set there is nothing to name: a wrong name would be worse than none."""
    if env.get("LLM_POPIS"):
        name, _, who = env["LLM_POPIS"].partition("|")
        return name.strip(), who.strip()
    if problem(env):
        return "", ""
    if is_claude(env):
        return "Claude", "Anthropic"
    if env.get("LLM_BASE_URL"):              # an own address: only the model's name is certain
        return env["LLM_MODEL"], ""
    return {"openai": ("GPT", "OpenAI"), "mistral": ("Mistral", "Mistral AI"), "gemini": ("Gemini", "Google"),
            "ollama": (env["LLM_MODEL"], "vlastní server portálu")}[env["LLM_BACKEND"]]


def problem(env=os.environ) -> str | None:
    """What is missing for a model to be used; None when the settings are complete. A local Ollama
    and an own LLM_BASE_URL may do without a key."""
    backend = env.get("LLM_BACKEND") or "api"
    if backend == "claude-cli":
        return None
    if backend in OPENAI_URLS or env.get("LLM_BASE_URL"):
        if not env.get("LLM_MODEL"):
            return f"LLM_BACKEND={backend}: chybí LLM_MODEL (název modelu u služby)"
        if not (env.get("LLM_API_KEY") or env.get("LLM_BASE_URL") or backend == "ollama"):
            return f"LLM_BACKEND={backend}: chybí LLM_API_KEY"
        return None
    if backend != "api":
        return f"LLM_BACKEND={backend} neznám; možnosti: api, claude-cli, {', '.join(OPENAI_URLS)}, nebo nastavte LLM_BASE_URL"
    return None if env.get("ANTHROPIC_API_KEY") else "chybí ANTHROPIC_API_KEY"


def available(env=os.environ) -> bool:
    """Is a model at hand? Jobs that only make sense with one (cards of the úřední deska, reading
    minutes with votes) skip instead of failing; half-made settings are said in the log."""
    p = problem(env)
    if p and (env.get("LLM_BACKEND") or env.get("LLM_BASE_URL")):
        log.warning("jazykový model se nepoužije: %s", p)
    return p is None


@functools.cache
def default() -> LLM:
    """The process-wide adapter, chosen once from the environment."""
    return from_env()
