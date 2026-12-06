"""Server specs: parsed from a standard .mcp.json, --stdio CMD or --remote URL."""

from __future__ import annotations

import getpass
import json
import os
import re
import shlex
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Config, ConfigError

_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


@dataclass
class ServerSpec:
    name: str
    command: str | None = None
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)

    @property
    def is_remote(self) -> bool:
        return self.url is not None


def expand(text: str, environ: dict[str, str] | None = None) -> str:
    """Expand ${VAR} and ${VAR:-default}; unset variables without a default become ''."""
    env = os.environ if environ is None else environ

    def repl(m: re.Match[str]) -> str:
        return env.get(m.group(1), m.group(2) or "")

    return _VAR.sub(repl, text)


def stdio_spec(command_line: str, name: str = "stdio") -> ServerSpec:
    parts = shlex.split(command_line)
    if not parts:
        raise ConfigError("--stdio needs a command")
    return ServerSpec(name=name, command=parts[0], args=parts[1:])


def remote_spec(url: str, name: str = "remote") -> ServerSpec:
    if not re.match(r"^https?://", url):
        raise ConfigError(f"--remote must be an http(s) URL, got {url!r}")
    return ServerSpec(name=name, url=url)


def load_servers_file(path: Path) -> dict[str, ServerSpec]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"cannot read servers_file {path}: {exc}") from exc
    entries = data.get("mcpServers") if isinstance(data, dict) else None
    if not isinstance(entries, dict):
        raise ConfigError(f"{path}: expected an object with a 'mcpServers' mapping")
    out: dict[str, ServerSpec] = {}
    for name, e in entries.items():
        if not isinstance(e, dict):
            raise ConfigError(f"{path}: server {name!r} must be an object")
        out[name] = _spec_from_entry(name, e)
    return out


def _spec_from_entry(name: str, e: dict[str, Any]) -> ServerSpec:
    if "url" in e:
        headers = {k: expand(str(v)) for k, v in (e.get("headers") or {}).items()}
        return ServerSpec(name=name, url=expand(str(e["url"])), headers=headers)
    if "command" in e:
        cmd = expand(str(e["command"]))
        if cmd == "python":
            cmd = sys.executable
        return ServerSpec(
            name=name,
            command=cmd,
            args=[expand(str(a)) for a in e.get("args") or []],
            env={k: expand(str(v)) for k, v in (e.get("env") or {}).items()},
        )
    raise ConfigError(f"server {name!r} needs either 'command' or 'url'")


def resolve_named(cfg: Config, name: str) -> ServerSpec:
    if cfg.servers_file is None:
        raise ConfigError("no servers_file configured; use --stdio or --remote")
    servers = load_servers_file(cfg.servers_file)
    if name not in servers:
        known = ", ".join(sorted(servers)) or "(none)"
        raise ConfigError(f"unknown server {name!r}; known: {known}")
    return servers[name]


def resolve_token(cfg: Config, environ: dict[str, str] | None = None) -> str | None:
    """Bearer token from the configured env var, else the OS keychain service."""
    env = os.environ if environ is None else environ
    if cfg.credential_env and env.get(cfg.credential_env):
        return env[cfg.credential_env]
    if cfg.credential_service:
        try:
            import keyring
        except ImportError as exc:  # pragma: no cover - depends on extras
            raise ConfigError(
                "credential_service needs the keychain extra: pip install mcp-cli-tools[keychain]"
            ) from exc
        return keyring.get_password(cfg.credential_service, getpass.getuser())
    return None


def auth_headers(spec: ServerSpec, token: str | None) -> dict[str, str]:
    headers = dict(spec.headers)
    if token and not any(k.lower() == "authorization" for k in headers):
        headers["Authorization"] = f"Bearer {token}"
    return headers
