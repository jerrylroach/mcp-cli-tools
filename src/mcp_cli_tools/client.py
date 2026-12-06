"""Shared connection helpers on top of the official MCP client."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import AbstractAsyncContextManager
from typing import Any

from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client

from .servers import ServerSpec


def open_client(spec: ServerSpec, headers: dict[str, str] | None = None) -> Client:
    """Build (not yet entered) a Client for a stdio or remote server spec."""
    transport: AbstractAsyncContextManager[Any]
    if spec.is_remote:
        assert spec.url is not None
        http = create_mcp_http_client(headers=headers or None)
        transport = streamable_http_client(spec.url, http_client=http)
    else:
        assert spec.command is not None
        params = StdioServerParameters(command=spec.command, args=spec.args, env=spec.env or None)
        transport = stdio_client(params, errlog=sys.stderr)
    return Client(transport)


def leaf_errors(exc: BaseException) -> Iterator[BaseException]:
    """Flatten (nested) exception groups into their leaf exceptions."""
    if isinstance(exc, BaseExceptionGroup):
        for sub in exc.exceptions:
            yield from leaf_errors(sub)
    else:
        yield exc


def describe_error(exc: BaseException) -> str:
    leaves = [f"{type(e).__name__}: {e}".rstrip(": ") for e in leaf_errors(exc)]
    return "; ".join(leaves) or type(exc).__name__


def looks_like_auth(exc: BaseException) -> bool:
    text = describe_error(exc).lower()
    return "401" in text or "unauthorized" in text or "403" in text or "forbidden" in text
