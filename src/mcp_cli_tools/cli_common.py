"""Argument handling shared by both CLIs."""

from __future__ import annotations

import argparse
import sys

from .config import Config, ConfigError
from .servers import (
    ServerSpec,
    auth_headers,
    remote_spec,
    resolve_named,
    resolve_token,
    stdio_spec,
)


def add_common_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", help="config file (default: $MCP_CLI_TOOLS_CONFIG or ~/.config/...)")
    p.add_argument("--stdio", metavar="CMD", help="launch CMD and talk MCP over stdio")
    p.add_argument("--remote", metavar="URL", help="connect to a streamable-HTTP MCP server")
    p.add_argument("--server", metavar="NAME", help="server entry from servers_file")
    p.add_argument("--selftest", action="store_true", help="run against the built-in stand-in")


def resolve_target(args: argparse.Namespace, cfg: Config) -> tuple[ServerSpec, dict[str, str]]:
    chosen = [x for x in (args.stdio, args.remote, args.server) if x]
    if len(chosen) != 1:
        raise ConfigError("give exactly one of --stdio, --remote or --server")
    if args.stdio:
        spec = stdio_spec(args.stdio)
    elif args.remote:
        spec = remote_spec(args.remote)
    else:
        spec = resolve_named(cfg, args.server)
    headers: dict[str, str] = {}
    if spec.is_remote:
        token = resolve_token(cfg)
        if token is None and (cfg.credential_env or cfg.credential_service):
            print(
                "warning: configured credential not found; connecting without it", file=sys.stderr
            )
        headers = auth_headers(spec, token)
    return spec, headers
