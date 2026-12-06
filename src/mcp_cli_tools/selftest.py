"""--selftest for both CLIs: exercise them against the in-repo stand-in server."""

from __future__ import annotations

import socket
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager

import anyio

from .config import Config, WaitConfig
from .oneshot import call_once
from .servers import ServerSpec
from .wait import make_probe, wait_until_ready


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def standin_stdio() -> ServerSpec:
    return ServerSpec(name="standin", command=sys.executable, args=["-m", "mcp_cli_tools.standin"])


@contextmanager
def standin_http(ready_after: float = 0.0) -> Iterator[ServerSpec]:
    port = free_port()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "mcp_cli_tools.standin",
            "--http",
            "--port",
            str(port),
            "--ready-after",
            str(ready_after),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        yield ServerSpec(name="standin-http", url=f"http://127.0.0.1:{port}/mcp")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def _check(label: str, ok: bool, detail: str = "") -> bool:
    print(f"{'ok  ' if ok else 'FAIL'} {label}{(': ' + detail) if detail else ''}")
    return ok


QUICK = WaitConfig(
    initial_delay_s=0.3,
    backoff_factor=1.5,
    max_delay_s=1.0,
    attempt_timeout_s=15.0,
    total_timeout_s=40.0,
)


def selftest_wait(cfg: Config) -> int:
    ok = True
    quiet = lambda _msg: None  # noqa: E731

    async def go_stdio() -> None:
        nonlocal ok
        r = await wait_until_ready(
            make_probe(standin_stdio(), {}), QUICK, cfg.login_wait_hint, log=quiet
        )
        ok &= _check("mcp-wait stdio stand-in ready", r.ready, r.detail)

    async def go_remote(spec: ServerSpec) -> None:
        nonlocal ok
        r = await wait_until_ready(make_probe(spec, {}), QUICK, cfg.login_wait_hint, log=quiet)
        ok &= _check(
            "mcp-wait remote stand-in ready after retries",
            r.ready and r.attempts > 1,
            f"{r.attempts} attempts",
        )

    anyio.run(go_stdio)
    with standin_http(ready_after=1.5) as spec:
        anyio.run(go_remote, spec)
    return 0 if ok else 1


def selftest_oneshot(cfg: Config) -> int:
    ok = True
    permissive = cfg.model_copy(update={"allow_writes": False})

    async def go() -> None:
        nonlocal ok
        out = await call_once(standin_stdio(), {}, "echo", {"text": "hello"}, permissive)
        ok &= _check("stdio echo", out.code == 0 and out.stdout == "hello", out.stdout)
        out = await call_once(standin_stdio(), {}, "fail", {}, permissive)
        ok &= _check("tool error gives non-zero exit", out.code != 0)
        out = await call_once(standin_stdio(), {}, "write_note", {"text": "x"}, permissive)
        ok &= _check("write tool refused by default", out.code != 0 and "refused" in out.stderr)

    anyio.run(go)

    async def go_remote(spec: ServerSpec) -> None:
        nonlocal ok
        out = await call_once(spec, {}, "add", {"a": 2, "b": 3}, permissive)
        ok &= _check("remote add", out.code == 0 and out.stdout.strip() == "5", out.stdout)

    with standin_http() as spec:
        # Give the HTTP stand-in time to bind before the single call (no retry in oneshot).
        anyio.run(_wait_ready, spec)
        anyio.run(go_remote, spec)
    return 0 if ok else 1


async def _wait_ready(spec: ServerSpec) -> None:
    await wait_until_ready(make_probe(spec, {}), QUICK, "", log=lambda _m: None)
