"""One MCP server for the whole portal (streamable HTTP at /mcp), read-only. Each section
supplies its tools and instructions; the instructions tell a model what exists and how to read it."""

import re
import unicodedata

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

from . import config, obvody
from .sections import REGISTRY

_parts = [s.mcp() for s in REGISTRY if s.mcp]

_cfg = config.get()
INSTRUCTIONS = (
    f"{_cfg.portal.nazev} – otevřená data: {obvody.DEFAULT.label}. "
    f"K dispozici jsou sekce: {', '.join(s.title for s in REGISTRY if s.mcp)}.\n\n"
    + "\n".join(instructions for instructions, _ in _parts)
)
_NAME = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", _cfg.portal.nazev).encode("ascii", "ignore").decode().lower()).strip("-")

mcp = FastMCP(
    _NAME or "portal", instructions=INSTRUCTIONS, stateless_http=True, json_response=True,
    streamable_http_path="/mcp",
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)
READ_ONLY = ToolAnnotations(readOnlyHint=True)   # every tool only reads
for _, tools in _parts:
    for fn in tools:
        mcp.tool(annotations=READ_ONLY)(fn)
