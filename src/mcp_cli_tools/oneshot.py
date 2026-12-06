"""mcp-oneshot: connect, make exactly one tool call, print the result, exit."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from typing import Any

import anyio

from .client import describe_error, open_client
from .config import Config, ConfigError, load_config
from .servers import ServerSpec


@dataclass
class Outcome:
    code: int
    stdout: str = ""
    stderr: str = ""


def parse_args_json(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"tool arguments are not valid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ConfigError("tool arguments must be a JSON object")
    return value


def _is_write(tool: Any) -> bool:
    a = tool.annotations
    return a is not None and (a.read_only_hint is False or a.destructive_hint is True)


def _render(result: Any) -> str:
    texts = [b.text for b in result.content if getattr(b, "type", None) == "text"]
    if texts:
        return "\n".join(texts)
    if result.structured_content is not None:
        return json.dumps(result.structured_content, indent=2, sort_keys=True)
    return ""


async def call_once(
    spec: ServerSpec,
    headers: dict[str, str],
    tool: str,
    arguments: dict[str, Any],
    cfg: Config,
) -> Outcome:
    try:
        with anyio.fail_after(cfg.oneshot.call_timeout_s):
            async with open_client(spec, headers) as client:
                tools = {t.name: t for t in (await client.list_tools()).tools}
                if tool not in tools:
                    known = ", ".join(sorted(tools)) or "(none)"
                    return Outcome(1, stderr=f"unknown tool {tool!r}; server offers: {known}")
                if _is_write(tools[tool]) and not cfg.allow_writes:
                    return Outcome(
                        1,
                        stderr=f"refused: {tool!r} is declared as a write tool; "
                        "set allow_writes: true in the config to permit it",
                    )
                result = await client.call_tool(tool, arguments)
    except TimeoutError:
        return Outcome(1, stderr=f"timed out after {cfg.oneshot.call_timeout_s:g}s")
    except Exception as exc:
        return Outcome(1, stderr=f"error: {describe_error(exc)}")
    if result.is_error:
        return Outcome(1, stderr=_render(result) or "tool reported an error")
    return Outcome(0, stdout=_render(result))


def build_parser() -> argparse.ArgumentParser:
    from .cli_common import add_common_args

    p = argparse.ArgumentParser(prog="mcp-oneshot", description=__doc__)
    add_common_args(p)
    p.add_argument("tool", nargs="?", help="tool name")
    p.add_argument("arguments", nargs="?", default="{}", help="JSON object (default {})")
    return p


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        cfg = load_config(args.config)
        if args.selftest:
            from .selftest import selftest_oneshot

            sys.exit(selftest_oneshot(cfg))
        if not args.tool:
            parser.error("TOOL is required")
        from .cli_common import resolve_target

        spec, headers = resolve_target(args, cfg)
        arguments = parse_args_json(args.arguments)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
    outcome = anyio.run(call_once, spec, headers, args.tool, arguments, cfg)
    if outcome.stdout:
        print(outcome.stdout)
    if outcome.stderr:
        print(outcome.stderr, file=sys.stderr)
    sys.exit(outcome.code)


if __name__ == "__main__":
    main()
