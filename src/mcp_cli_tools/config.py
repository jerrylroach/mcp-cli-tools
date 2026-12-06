"""Configuration schema and loader (one YAML file, env override, no plaintext secrets)."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

CONFIG_ENV = "MCP_CLI_TOOLS_CONFIG"
DEFAULT_CONFIG_PATH = Path("~/.config/mcp-cli-tools/config.yaml")

# No single wait (sleep, connect attempt or tool call) may exceed 25 minutes.
MAX_SINGLE_WAIT_S = 25 * 60.0


class ConfigError(Exception):
    """Raised for unreadable or invalid configuration."""


def clamp_wait(seconds: float) -> float:
    """Clamp a single wait to [0, MAX_SINGLE_WAIT_S]."""
    return max(0.0, min(float(seconds), MAX_SINGLE_WAIT_S))


class WaitConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    initial_delay_s: float = Field(1.0, gt=0, le=MAX_SINGLE_WAIT_S)
    backoff_factor: float = Field(2.0, ge=1.0, le=10.0)
    max_delay_s: float = Field(30.0, gt=0, le=MAX_SINGLE_WAIT_S)
    attempt_timeout_s: float = Field(60.0, gt=0, le=MAX_SINGLE_WAIT_S)
    total_timeout_s: float = Field(3600.0, gt=0)


class OneshotConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    call_timeout_s: float = Field(120.0, gt=0, le=MAX_SINGLE_WAIT_S)


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    servers_file: Path | None = None
    login_wait_hint: str = "Server not ready yet. If a login is pending, finish it; retrying."
    allow_writes: bool = False
    credential_env: str | None = None
    credential_service: str | None = None
    wait: WaitConfig = WaitConfig()
    oneshot: OneshotConfig = OneshotConfig()


def config_path(explicit: str | None = None) -> tuple[Path, bool]:
    """Return (path, required). Explicit flag or env var make the file required."""
    if explicit:
        return Path(explicit).expanduser(), True
    env = os.environ.get(CONFIG_ENV)
    if env:
        return Path(env).expanduser(), True
    return DEFAULT_CONFIG_PATH.expanduser(), False


def load_config(explicit: str | None = None) -> Config:
    path, required = config_path(explicit)
    if not path.exists():
        if required:
            raise ConfigError(f"config file not found: {path}")
        return Config()
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"cannot read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: top level must be a mapping")
    try:
        cfg = Config.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    if cfg.servers_file is not None:
        sf = cfg.servers_file.expanduser()
        if not sf.is_absolute():
            sf = (path.parent / sf).resolve()
        cfg.servers_file = sf
    return cfg
