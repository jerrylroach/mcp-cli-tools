# mcp-cli-tools

Two small command-line tools for working with [MCP](https://modelcontextprotocol.io) servers
from scripts, CI and shells.

* `mcp-wait` blocks until an MCP server (stdio or remote) answers `initialize` and
  `tools/list`, retrying with exponential backoff.
* `mcp-oneshot` connects, makes exactly one tool call, prints the result and exits non-zero
  on error.

## Problem

Scripts that depend on an MCP server hit two recurring issues. First, the server is not ready
yet: a container is still starting, or a remote server needs an interactive SSO login that a
human completes in a browser. A fixed `sleep` is either too short or wasteful. Second, there
is no quick way to invoke one tool from a shell without writing a client. These tools cover
both, are driven by one YAML file plus a standard `.mcp.json`, and use the official MCP
Python SDK.

## Architecture

```mermaid
flowchart LR
    Cfg["config.yaml"] --> Wait["mcp-wait"]
    Cfg --> One["mcp-oneshot"]
    Servers[".mcp.json<br/>(servers_file)"] --> Wait
    Servers --> One
    Wait -->|"retry + backoff<br/>initialize, tools/list"| Srv["MCP server<br/>stdio or remote"]
    One -->|"tools/list, one tools/call"| Srv
    Env["env var / OS keychain"] -->|bearer token| Wait
    Env -->|bearer token| One
    Wait --> Hint["login_wait_hint on stderr"]
    One --> Out["result on stdout,<br/>exit code"]
```

## Setup (three steps)

Requires Python 3.13.

```bash
python3.13 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
cp config.example.yaml ~/.config/mcp-cli-tools/config.yaml   # or set MCP_CLI_TOOLS_CONFIG
mcp-wait --selftest && mcp-oneshot --selftest                # no network, no credentials
```

Then:

```bash
mcp-wait --server my-server                      # entry from servers_file
mcp-wait --remote https://mcp.example.test/mcp --timeout 1800
mcp-oneshot --stdio "python -m mcp_cli_tools.standin" add '{"a": 2, "b": 3}'
mcp-oneshot --remote https://mcp.example.test/mcp echo '{"text": "hi"}'
```

Target selection is exactly one of `--stdio CMD`, `--remote URL` or `--server NAME`.

Exit codes: `0` success, `1` timeout / tool error / refused write / connection failure,
`2` usage or configuration error.

## Configuration

The file is `~/.config/mcp-cli-tools/config.yaml`, or the path in `MCP_CLI_TOOLS_CONFIG`, or
`--config PATH`. Unknown keys are rejected, so a plaintext `token:` cannot be added by
mistake. See `config.example.yaml`.

| Key | Default | Meaning |
|---|---|---|
| `servers_file` | none | Standard `.mcp.json` (`mcpServers` with `command`/`args`/`env` or `url`/`headers`). `${VAR}` and `${VAR:-default}` are expanded. Relative paths resolve against the config file. |
| `login_wait_hint` | generic text | Printed to stderr once, after the first failed attempt. |
| `allow_writes` | `false` | Lets `mcp-oneshot` call tools that declare `readOnlyHint: false` or `destructiveHint: true`. |
| `credential_env` | none | Name of an environment variable holding a bearer token for remote servers. |
| `credential_service` | none | OS keychain service name (account is the current user). Needs the `keychain` extra. Used when the env var is unset. |
| `wait.initial_delay_s` | `1` | First pause between attempts. |
| `wait.backoff_factor` | `2` | Multiplier per failed attempt. |
| `wait.max_delay_s` | `30` | Ceiling for the pause (at most 1500). |
| `wait.attempt_timeout_s` | `60` | Limit for one connect + initialize + `tools/list` attempt (at most 1500). |
| `wait.total_timeout_s` | `3600` | Overall budget; spent in waits that are each at most 1500 s. |
| `oneshot.call_timeout_s` | `120` | Limit for connect plus the call (at most 1500). |

CLI flags: `--timeout` and `--attempt-timeout` (clamped to 1500 s) on `mcp-wait`; `--config`,
`--selftest` on both.

## Stand-in server and self-test

`python -m mcp_cli_tools.standin` is a small MCP server with synthetic tools (`echo`, `add`,
`fail`, `write_note`), over stdio or `--http --port N`, with `--ready-after S` to delay
binding. `--selftest` on each CLI starts it locally and checks: stdio readiness, readiness of
a remote server that comes up late (so backoff really retries), a successful call, a
non-zero exit on tool error, and a refused write.

## Design decisions

* **No single wait over 25 minutes.** Config validation rejects any delay or attempt limit above
  1500 s, CLI overrides are clamped, and the loop clamps again. A longer overall budget is
  allowed but is spent as several bounded waits, so a hung connection is retried, not waited on
  forever.
* **Backoff with a hint, not silence.** Failed attempts log one line each to stderr (marked
  "login pending?" for 401/403-style failures) and the configured hint is shown once, so a human
  finishing an SSO login knows the tool is alive.
* **Credentials are never in the config.** Bearer tokens come from an environment variable or
  the OS keychain by service name; the schema forbids unknown keys.
* **Read-only by default.** `mcp-oneshot` lists tools first and refuses ones that explicitly
  declare themselves as writes unless `allow_writes: true`. Tools with no annotations are not
  blocked, since MCP annotations are advisory hints.
* **`.mcp.json` as the server registry.** Reusing the common format avoids a second inventory.
  A command named `python` is mapped to the running interpreter so the bundled example works
  from any virtualenv.
* **One call, no retries in `mcp-oneshot`.** Combine it with `mcp-wait` when readiness is in doubt.
* **Official SDK only**, with the wait loop taking injectable clock and sleep so backoff is
  tested without real delays.
