"""In-repo stand-in MCP server with synthetic tools, used by --selftest and the tests.

Run as ``python -m mcp_cli_tools.standin`` (stdio) or with ``--http --port N`` for a
streamable-HTTP server on localhost. ``--ready-after S`` delays binding the port to
simulate a server that is still starting (or waiting on a login).
"""

from __future__ import annotations

import argparse
import time

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

READ_ONLY = ToolAnnotations(read_only_hint=True)
WRITES = ToolAnnotations(read_only_hint=False, destructive_hint=True)


def build_server(host: str = "127.0.0.1", port: int = 8000) -> MCPServer:
    server = MCPServer("mcp-cli-tools-standin", instructions="Synthetic stand-in server.")

    @server.tool(annotations=READ_ONLY)
    def echo(text: str) -> str:
        """Return the text unchanged."""
        return text

    @server.tool(annotations=READ_ONLY)
    def add(a: int, b: int) -> int:
        """Add two integers."""
        return a + b

    @server.tool(annotations=READ_ONLY)
    def fail(reason: str = "synthetic failure") -> str:
        """Always raises, to exercise the error path."""
        raise ToolError(reason)

    @server.tool(annotations=WRITES)
    def write_note(text: str) -> str:
        """Pretend to store a note (declares itself as a write)."""
        return f"stored {len(text)} characters"

    return server


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="mcp-cli-tools-standin")
    p.add_argument("--http", action="store_true", help="serve streamable HTTP instead of stdio")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--ready-after", type=float, default=0.0, metavar="S")
    args = p.parse_args(argv)
    server = build_server()
    if args.ready_after > 0:
        time.sleep(min(args.ready_after, 60.0))
    if args.http:
        server.run("streamable-http", host=args.host, port=args.port)
    else:
        server.run("stdio")


if __name__ == "__main__":
    main()
