# Configuration

[Documentation](../README.md) · [Português](../pt-BR/configuration.md) · [Operations](operations.md)

Set environment variables in the process that launches `python server.py`. Run `python server.py --help` for CLI flags. Flags override their corresponding environment variables. A service or scheduled task may have its own environment.

## Instance and authentication

| Flag or variable | Default | Purpose |
| --- | --- | --- |
| `--host` | `127.0.0.1` | Local listener. Keep the host port on loopback. |
| `--port` / `PORT` | `18081` | HTTP and WebSocket port. |
| `--cookies` / `MUSE_COOKIES` | `cookies-muse.txt` | Netscape session file, relative to the working directory unless absolute. |
| `--session` / `MUSE_SESSION` | `auto` | Separate conversations. `primary` or a fixed UUID deliberately reuses a Muse session. |
| `--api-key` / `MUSE_API_KEY` | Generated file | Prefer the file or an environment variable; CLI arguments can appear in process listings. |
| `MUSE_API_KEYS` | Empty | Additional comma-separated keys. They share account access, with independent rate limits. |
| `MUSE_STATE_DIR` | Project root | Directory for the key, sessions, node IDs, task state, journals and default database. |
| `MUSE_RESPONSES_DB` | `responses_store.db` in state | SQLite history for Responses. |
| `MUSE_TURNS_JOURNAL` | On | `0`, `off` or `false` disables appending to `turns_journal.jsonl`. |
| `MUSE_BUILD_SHA` | Unset | Optional deployment identifier supplied by the operator. |

## Connections and timeouts

| Variable | Default | Purpose |
| --- | --- | --- |
| `MUSE_MAX_CONNS` | `6` | Pool slots. Active turns and pending calls occupy slots. |
| `MUSE_DEVICE_NAME` | `muse-gateway` | Device name prefix in Muse. |
| `MUSE_PREWARM` / `MUSE_PREWARM_N` | `1` / `2` | Prepare standby connections with empty sessions. Set the first to `0` to disable. |
| `MUSE_IDLE_CLOSE` | `900` s | Close idle connections, except standby and pending work. |
| `MUSE_KEEPALIVE_S` | `600` s | Refresh session cookies. `0` disables periodic refresh. Persistence requires writable storage. |
| `MUSE_SSE_KEEPALIVE_S` | `15` s | Idle SSE comments. `0` disables them. |
| `MUSE_CHAT_TIMEOUT` / `MUSE_CHAT_IDLE` | `300` / `90` s | Total chat timeout and time waiting for the next event. |
| `MUSE_INVOKE_TTL` / `MUSE_INVOKE_TTL_FULL` | `110` / `360` s | Notify the backend about an unanswered call, then purge the pending record. |
| `MUSE_RATE_LIMIT_RPM` / `MUSE_RATE_LIMIT_BURST` | `60` / RPM | Per-key in-memory bucket for generation, audio and voice admission. Resets at restart. RPM `0` disables it. |
| `MUSE_WATCHDOG_S` / `MUSE_WATCHDOG_FAILS` / `MUSE_WATCHDOG_TIMEOUT_S` | `120` s / `3` / `30` s | Probe interval, consecutive failure threshold and probe timeout. |
| `MUSE_DEBUG_ROUTES` | Off | `1` enables `/debug/tasks`. Stack traces can expose paths. |

## Tools and optional features

| Variable | Default | Purpose |
| --- | --- | --- |
| `MUSE_AGENT_DISCIPLINE` | `1` | Add instructions about completing tasks and protecting account memory. |
| `MUSE_TURN_POLICY` | `on` | Detect incomplete answers and recover when safe. `legacy` uses older rules. `observe` logs differences while following legacy decisions. |
| `MUSE_TOOLS_LIST` | `0` | Include a tool list in the prompt. Native registration works independently. |
| `MUSE_REVIEW_BUFFER` | `1` | Detect reviewer requests, buffer output, reject calls and validate the verdict. `0` disables the entire reviewer mode. |
| `MUSE_NATIVE_VOICE` | Off | `1` enables optional [native calls](media.md#voice) with RTC dependencies. |
| `MUSE_ATTACH_TOTAL_MAX` | `31457280` bytes | Aggregate decoded attachment size. See [media and cache settings](media.md). |
| `MUSE_PRESENCE` / `MUSE_PRESENCE_ROOTS` | `0` / `~/Downloads` | Separate read-only node and semicolon-separated directories. |

**Presence changes who can read files.** When enabled, Muse web/app conversations can access allowed folders even when the local API is idle. Use a dedicated folder containing only shareable files. The node offers `list_dir`, `stat`, `read_text`, `zip_list` and `zip_read_text`. It enforces path, size and rate limits. See [security](../../SECURITY.md).

## Request parameters

- `GET /v1/models` lists `muse` and `muse-web`. The [summary alias](../COMPACTION.md) has a separate contract.
- Chat and Messages use `messages`; Responses uses `input`. `stream: true` selects SSE. Structured output, web and review turns can wait for validation before streaming.
- `tools` and `tool_choice` depend on the adapter. Responses checks forced names, allowed tools and parallelism before delivery. A client still decides whether to execute a tool.
- `user` or `metadata.user_id` helps distinguish conversations. Keep the identifier stable and unique per conversation. See [routing](architecture.md) and the optional [task contract](../TASK_STATE.md).
- JSON output supports `json_object` and a subset of JSON Schema. Responses uses `text.format`. Unsupported schema keywords can return `400`.
- Sampling and text length controls such as `temperature`, `top_p`, `max_tokens`, `seed`, `n`, penalties and `logprobs` do not control the upstream chat model. Stop sequences are unsupported. Image generation has separate rules for `n`, `size` and `response_format`.
- Token counts may be estimates (`estimated: true`). Use `x-request-id` for diagnostics. Once SSE headers are sent, check the final event for errors.
