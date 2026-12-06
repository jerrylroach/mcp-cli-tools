from __future__ import annotations

import json
from pathlib import Path

import pytest

from mcp_cli_tools.config import Config, ConfigError
from mcp_cli_tools.servers import (
    ServerSpec,
    auth_headers,
    expand,
    load_servers_file,
    remote_spec,
    resolve_token,
    stdio_spec,
)


def test_expand_variables_and_defaults() -> None:
    env = {"A": "1"}
    assert expand("x-${A}-${B:-fallback}-${C}", env) == "x-1-fallback-"


def test_load_servers_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEAM", "core")
    f = tmp_path / ".mcp.json"
    f.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "local": {"command": "srv", "args": ["--x", "${TEAM}"], "env": {"K": "v"}},
                    "far": {
                        "type": "http",
                        "url": "https://mcp.example.test/mcp",
                        "headers": {"X-Team": "${TEAM}"},
                    },
                }
            }
        )
    )
    servers = load_servers_file(f)
    assert servers["local"].args == ["--x", "core"] and not servers["local"].is_remote
    assert servers["far"].is_remote and servers["far"].headers == {"X-Team": "core"}


def test_bad_servers_file(tmp_path: Path) -> None:
    f = tmp_path / "x.json"
    f.write_text('{"nope": 1}')
    with pytest.raises(ConfigError):
        load_servers_file(f)


def test_stdio_and_remote_specs() -> None:
    s = stdio_spec("python -m thing --flag 'a b'")
    assert s.command == "python" and s.args == ["-m", "thing", "--flag", "a b"]
    assert remote_spec("https://x.example.test/mcp").is_remote
    with pytest.raises(ConfigError):
        remote_spec("ftp://x")


def test_token_from_env_then_keychain(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = Config(credential_env="T_VAR", credential_service="svc")
    assert resolve_token(cfg, {"T_VAR": "from-env"}) == "from-env"

    import keyring

    seen: list[tuple[str, str]] = []

    def fake_get(service: str, user: str) -> str:
        seen.append((service, user))
        return "from-keychain"

    monkeypatch.setattr(keyring, "get_password", fake_get)
    assert resolve_token(cfg, {}) == "from-keychain"
    assert seen[0][0] == "svc"
    assert resolve_token(Config(), {}) is None


def test_bearer_header_does_not_override_explicit_authorization() -> None:
    spec = ServerSpec(name="r", url="https://x.example.test", headers={"authorization": "Basic z"})
    assert auth_headers(spec, "tok") == {"authorization": "Basic z"}
    assert auth_headers(ServerSpec(name="r", url="https://x"), "tok") == {
        "Authorization": "Bearer tok"
    }
