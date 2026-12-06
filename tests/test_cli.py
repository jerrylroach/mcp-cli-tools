from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from mcp_cli_tools import oneshot
from mcp_cli_tools.config import Config
from mcp_cli_tools.selftest import standin_stdio
from tests.conftest import ROOT


def test_parse_args_json_rejects_bad_input() -> None:
    from mcp_cli_tools.config import ConfigError

    with pytest.raises(ConfigError):
        oneshot.parse_args_json("{nope")
    with pytest.raises(ConfigError):
        oneshot.parse_args_json("[1]")
    assert oneshot.parse_args_json('{"a": 1}') == {"a": 1}


def test_oneshot_ok_and_errors() -> None:
    import anyio

    cfg = Config()
    spec = standin_stdio()
    ok = anyio.run(oneshot.call_once, spec, {}, "add", {"a": 1, "b": 2}, cfg)
    assert (ok.code, ok.stdout.strip()) == (0, "3")
    bad = anyio.run(oneshot.call_once, spec, {}, "fail", {"reason": "boom"}, cfg)
    assert bad.code == 1 and "boom" in bad.stderr
    unknown = anyio.run(oneshot.call_once, spec, {}, "nope", {}, cfg)
    assert unknown.code == 1 and "echo" in unknown.stderr


def test_write_tools_gated_by_allow_writes() -> None:
    import anyio

    spec = standin_stdio()
    denied = anyio.run(oneshot.call_once, spec, {}, "write_note", {"text": "hi"}, Config())
    assert denied.code == 1 and "allow_writes" in denied.stderr
    allowed = anyio.run(
        oneshot.call_once, spec, {}, "write_note", {"text": "hi"}, Config(allow_writes=True)
    )
    assert allowed.code == 0 and "stored" in allowed.stdout


def run_cli(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    import os

    return subprocess.run(
        list(args),
        capture_output=True,
        text=True,
        timeout=120,
        cwd=ROOT,
        env={**os.environ, **(env or {})},
    )


def test_oneshot_cli_stdio_end_to_end() -> None:
    bin_dir = Path(sys.executable).parent
    r = run_cli(
        str(bin_dir / "mcp-oneshot"),
        "--stdio",
        f"{sys.executable} -m mcp_cli_tools.standin",
        "echo",
        json.dumps({"text": "hi"}),
    )
    assert r.returncode == 0 and r.stdout.strip() == "hi"


def test_oneshot_cli_nonzero_on_tool_error_and_bad_json() -> None:
    bin_dir = Path(sys.executable).parent
    cmd = f"{sys.executable} -m mcp_cli_tools.standin"
    assert run_cli(str(bin_dir / "mcp-oneshot"), "--stdio", cmd, "fail").returncode == 1
    assert run_cli(str(bin_dir / "mcp-oneshot"), "--stdio", cmd, "echo", "{bad").returncode == 2


def test_wait_cli_stdio_ready_via_servers_file() -> None:
    bin_dir = Path(sys.executable).parent
    r = run_cli(
        str(bin_dir / "mcp-wait"),
        "--server",
        "standin",
        env={"MCP_CLI_TOOLS_CONFIG": str(ROOT / "config.example.yaml")},
    )
    assert r.returncode == 0 and "ready after 1 attempt" in r.stdout


def test_wait_cli_times_out_with_exit_1() -> None:
    bin_dir = Path(sys.executable).parent
    r = run_cli(str(bin_dir / "mcp-wait"), "--stdio", "false", "--timeout", "2")
    assert r.returncode == 1 and "timed out" in r.stderr


def test_selftest_verbs_from_example_config() -> None:
    bin_dir = Path(sys.executable).parent
    env = {"MCP_CLI_TOOLS_CONFIG": str(ROOT / "config.example.yaml")}
    for verb in ("mcp-wait", "mcp-oneshot"):
        r = run_cli(str(bin_dir / verb), "--selftest", env=env)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "FAIL" not in r.stdout
