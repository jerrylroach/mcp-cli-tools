from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from mcp_cli_tools.config import (
    MAX_SINGLE_WAIT_S,
    Config,
    ConfigError,
    WaitConfig,
    clamp_wait,
    load_config,
)
from tests.conftest import ROOT


def test_example_config_loads_and_resolves_servers_file() -> None:
    cfg = load_config(str(ROOT / "config.example.yaml"))
    assert cfg.servers_file == (ROOT / "examples" / "mcp.json").resolve()
    assert cfg.allow_writes is False


def test_env_var_selects_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    f = tmp_path / "c.yaml"
    f.write_text("login_wait_hint: custom hint\n")
    monkeypatch.setenv("MCP_CLI_TOOLS_CONFIG", str(f))
    assert load_config().login_wait_hint == "custom hint"


def test_missing_explicit_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        load_config(str(tmp_path / "nope.yaml"))


def test_missing_default_file_gives_defaults() -> None:
    assert load_config().wait.total_timeout_s == 3600


def test_plaintext_secret_keys_are_rejected(tmp_path: Path) -> None:
    f = tmp_path / "c.yaml"
    f.write_text("token: abc123\n")
    with pytest.raises(ConfigError):
        load_config(str(f))


def test_single_wait_over_25_minutes_is_rejected() -> None:
    assert MAX_SINGLE_WAIT_S == 1500
    for key in ("max_delay_s", "attempt_timeout_s", "initial_delay_s"):
        with pytest.raises(ValidationError):
            WaitConfig(**{key: 1501})
    # the overall budget may exceed 25 minutes: it is spent in clamped pieces
    assert WaitConfig(total_timeout_s=7200).total_timeout_s == 7200


def test_clamp_wait() -> None:
    assert clamp_wait(99999) == 1500
    assert clamp_wait(-3) == 0
    assert clamp_wait(7.5) == 7.5


def test_defaults_are_read_only() -> None:
    assert Config().allow_writes is False
