"""mcp-wait: block until an MCP server answers initialize + tools/list, with backoff."""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import anyio

from .client import describe_error, looks_like_auth, open_client
from .config import Config, ConfigError, WaitConfig, clamp_wait, load_config
from .servers import ServerSpec

Probe = Callable[[float], Awaitable[str]]
Log = Callable[[str], None]


@dataclass
class WaitResult:
    ready: bool
    attempts: int
    elapsed_s: float
    detail: str
    waits: list[float] = field(default_factory=list)


def _stderr(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


async def wait_until_ready(
    probe: Probe,
    cfg: WaitConfig,
    hint: str,
    *,
    sleep: Callable[[float], Awaitable[None]] = anyio.sleep,
    clock: Callable[[], float] = time.monotonic,
    log: Log = _stderr,
) -> WaitResult:
    """Retry `probe` with exponential backoff until it succeeds or the budget runs out.

    Every individual wait (attempt timeout and inter-attempt sleep) is clamped to 25 min.
    """
    start = clock()
    deadline = start + cfg.total_timeout_s
    attempts = 0
    waits: list[float] = []
    last = "no attempt made"
    while True:
        remaining = deadline - clock()
        if remaining <= 0:
            break
        attempts += 1
        timeout = clamp_wait(min(cfg.attempt_timeout_s, remaining))
        try:
            detail = await probe(timeout)
        except Exception as exc:
            last = describe_error(exc)
            if attempts == 1:
                log(hint)
            kind = "login pending?" if looks_like_auth(exc) else "not ready"
            log(f"attempt {attempts}: {kind} ({last})")
        else:
            return WaitResult(True, attempts, clock() - start, detail, waits)
        delay = clamp_wait(
            min(cfg.initial_delay_s * cfg.backoff_factor ** (attempts - 1), cfg.max_delay_s)
        )
        if clock() + delay >= deadline:
            break
        waits.append(delay)
        await sleep(delay)
    return WaitResult(False, attempts, clock() - start, last, waits)


def make_probe(spec: ServerSpec, headers: dict[str, str]) -> Probe:
    async def probe(timeout: float) -> str:
        with anyio.fail_after(timeout):
            async with open_client(spec, headers) as client:
                tools = await client.list_tools()
                info = client.server_info
                name = info.name if info else "server"
                return f"{name}: {len(tools.tools)} tools"

    return probe


def build_parser() -> argparse.ArgumentParser:
    from .cli_common import add_common_args

    p = argparse.ArgumentParser(prog="mcp-wait", description=__doc__)
    add_common_args(p)
    p.add_argument("--timeout", type=float, metavar="S", help="overall budget in seconds")
    p.add_argument(
        "--attempt-timeout", type=float, metavar="S", help="per-attempt limit; clamped to 1500 s"
    )
    return p


def run(args: argparse.Namespace, cfg: Config) -> int:
    from .cli_common import resolve_target

    wait_cfg = cfg.wait.model_copy()
    if args.timeout is not None:
        wait_cfg.total_timeout_s = args.timeout
    if args.attempt_timeout is not None:
        wait_cfg.attempt_timeout_s = clamp_wait(args.attempt_timeout)
    spec, headers = resolve_target(args, cfg)
    result = anyio.run(wait_until_ready, make_probe(spec, headers), wait_cfg, cfg.login_wait_hint)
    if result.ready:
        print(f"ready after {result.attempts} attempt(s), {result.elapsed_s:.1f}s: {result.detail}")
        return 0
    print(
        f"timed out after {result.attempts} attempt(s), {result.elapsed_s:.1f}s: {result.detail}",
        file=sys.stderr,
    )
    return 1


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    try:
        cfg = load_config(args.config)
        if args.selftest:
            from .selftest import selftest_wait

            sys.exit(selftest_wait(cfg))
        sys.exit(run(args, cfg))
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
