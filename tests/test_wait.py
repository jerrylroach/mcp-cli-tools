from __future__ import annotations

import anyio

from mcp_cli_tools.config import MAX_SINGLE_WAIT_S, WaitConfig
from mcp_cli_tools.wait import wait_until_ready


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.now += s


def run(probe, cfg: WaitConfig, ft: FakeTime, logs: list[str]):  # type: ignore[no-untyped-def]
    return anyio.run(
        lambda: wait_until_ready(
            probe, cfg, "HINT", sleep=ft.sleep, clock=ft.clock, log=logs.append
        )
    )


def test_backoff_then_success_and_hint_once() -> None:
    ft, logs = FakeTime(), []
    calls = {"n": 0}

    async def probe(timeout: float) -> str:
        calls["n"] += 1
        if calls["n"] < 5:
            raise ConnectionError("refused")
        return "up"

    cfg = WaitConfig(initial_delay_s=1, backoff_factor=2, max_delay_s=5, total_timeout_s=600)
    r = run(probe, cfg, ft, logs)
    assert r.ready and r.attempts == 5
    assert ft.sleeps == [1, 2, 4, 5]
    assert logs.count("HINT") == 1


def test_auth_failure_is_labelled_as_login_pending() -> None:
    ft, logs = FakeTime(), []

    async def probe(timeout: float) -> str:
        raise RuntimeError("HTTP 401 Unauthorized")

    run(probe, WaitConfig(total_timeout_s=3), ft, logs)
    assert any("login pending" in line for line in logs)


def test_no_single_wait_exceeds_25_minutes_even_with_huge_budget() -> None:
    ft, logs = FakeTime(), []
    seen_timeouts: list[float] = []

    async def probe(timeout: float) -> str:
        seen_timeouts.append(timeout)
        raise ConnectionError("down")

    cfg = WaitConfig(
        initial_delay_s=1500,
        backoff_factor=10,
        max_delay_s=1500,
        attempt_timeout_s=1500,
        total_timeout_s=10 * 3600,
    )
    r = run(probe, cfg, ft, logs)
    assert not r.ready
    assert max(ft.sleeps) <= MAX_SINGLE_WAIT_S
    assert max(seen_timeouts) <= MAX_SINGLE_WAIT_S
    assert r.attempts > 3  # the long budget is spent in several bounded waits


def test_times_out_within_budget() -> None:
    ft, logs = FakeTime(), []

    async def probe(timeout: float) -> str:
        raise ConnectionError("down")

    r = run(probe, WaitConfig(initial_delay_s=10, max_delay_s=10, total_timeout_s=35), ft, logs)
    assert not r.ready and ft.now <= 35 and "down" in r.detail
