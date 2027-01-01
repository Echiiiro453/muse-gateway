# Operations

[Documentation](../README.md) · [Português](../pt-BR/operations.md) · [Configuration](configuration.md)

## Health and readiness

Use the local key for every endpoint in this table. Check `x-request-id` before correlating errors. Keep logs, session IDs, paths, dashboard output and media URLs private.

| Route | What to check |
| --- | --- |
| `GET /readyz` | `200` with `status=ready` means the backend responded. `503 busy` means the pool is full; `503 unavailable` calls for a connectivity or session check. |
| `GET /healthz` | HTTP `200` confirms the process responds. Inspect `ok`, `status`, `version` and the pool. `build_sha` appears only when supplied by the deployment. |
| `GET /live` · `GET /live/data` | Live phases, time to first token, chunks, tool calls and events. |
| `GET /metrics` | Recent turns, aggregate latency, consumption estimates and rate limiting. |
| `GET /debug/tasks` | Optional asyncio diagnostics, disabled by default. |

## Autostart on Windows

`scripts/start_gateway.cmd` runs the gateway with output redirected to
`%LOCALAPPDATA%\muse-gateway\gateway.log` (rotated at ~10 MB), suitable for
Task Scheduler. It checks `MUSE_GW_PYTHON` first, then the repository's
`.venv`, then the parent directory's `.venv`. Put `cookies-muse.txt` in the
repository root or set `MUSE_COOKIES` for the task. Replace the placeholders and check for existing tasks before registering a logon task:

```powershell
$action    = New-ScheduledTaskAction -Execute "<repo>\scripts\start_gateway.cmd" `
                                      -WorkingDirectory "<repo>"
$trigger   = New-ScheduledTaskTrigger -AtLogOn
$principal = New-ScheduledTaskPrincipal -UserId "<user>" -LogonType Interactive
$settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
              -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) `
              -MultipleInstances IgnoreNew -RestartCount 3 `
              -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName "muse-gateway" -Action $action -Trigger $trigger `
                       -Principal $principal -Settings $settings
```

`ExecutionTimeLimit ([TimeSpan]::Zero)` matters: the Task Scheduler default
(72 h) would kill a long-lived gateway. `MultipleInstances IgnoreNew` keeps
a manual run from colliding with the scheduled one.

## Observability

Metrics, protocol-drift detection and watchdogs are best-effort: I/O or
recording failures never break a chat turn or probe.

**State directory:** `metrics_history.jsonl` (and `turns_journal.jsonl`)
live next to `server.py` by default — or in `MUSE_STATE_DIR` if set — and
are git-ignored. The **external** watchdog writes to
`%LOCALAPPDATA%\muse-gateway` (alongside `gateway.log`).

- **Rotating history (`metrics_history.jsonl`, rotates to `.old` at 5 MB,
  two generations on disk ≈ ~12 days in idle):**
  append-only JSONL with two record types; the last 1000 records are also
  kept in memory so `GET /metrics` never reads the file in the hot path:
  - `turn` — recorded at the end of every turn: `dur_ms`, `ok`, `protocol`,
    `session`, `pck`, `turn_id`, aggregated best-effort from `/live`
    (`ttft_ms` from the turn's FIRST segment, `chunks`/`chars` summed over
    all segments — tool-call/nudge turns record the real turn metrics;
    duration/outcome stay accurate even if parallel turns evict `/live`).
  - `snapshot` — recorded on each watchdog probe: `probe_ok`, `probe_ms`,
    `erro` and `stats` containing `pool`, `rescue`, `keepalive`, `media`,
    `protocol`, `watchdog`, `sessions` and `mapa_media`.
- **Protocol drift tripwire:** `PROTOCOL_STATS`/`note_event` counts every
  event parsed by the client (capped at 64 event names, names truncated to
  64 chars; when the cap is full the least-counted name is evicted so new
  events always become visible). Events outside the known prefixes
  (`delta.`, `task.`, `client.`, `media.`, `presence.`, `command.`,
  `session.`) go into `desconhecidos` (visible in `/healthz` →
  `protocol`). Coverage: NEW/unknown event names and frequency shifts via
  `top_eventos` — a rename *within* a known prefix shows up only through
  the top list.
- **`GET /healthz` additions:** now includes `media` (`fetches`, `falhas`,
  `bytes`, `serves`, `serve_404`, `serve_502`), `protocol` (`total`,
  `desconhecidos`, `ultimo_desconhecido`, `top_eventos`) and `watchdog`
  (`probes`, `falhas_consecutivas`, `alertas`, `ultimo_ok_ts`,
  `ultimo_erro`).
- **Environment variables:** `MUSE_WATCHDOG_S` (default `120`, `0` disables),
  `MUSE_WATCHDOG_FAILS` (default `3`) and `MUSE_WATCHDOG_TIMEOUT_S`
  (default `30`, `0` disables — hard ceiling on each probe so a congested
  pool can never hang the watchdog loop). A pool busy with legitimate
  turns (`PoolBusyError`) does not count as a probe failure.

### Internal vs. external watchdog

| Watchdog | Runs | Covers | Alert after | Output |
|---|---|---|---|---|
| Internal (`muse/metrics.py`) | In-process loop in lifespan | Sick session or protocol (cheap `GET /identity` via pool, no generation) | `MUSE_WATCHDOG_FAILS` consecutive failures (default `3`), once per burst | Loud log line + `watchdog_alerta` in `metrics_history.jsonl` |
| External (`scripts/watchdog.py`) | Out-of-process via Scheduled Task (every 5 min) | Dead process, closed port, hung event loop (`GET /healthz` with Bearer key; optional `--chat` runs a real 1-sentence generation, ~2–5s, for diagnostics) | `3` consecutive failures (tracked in `watchdog_state.json`) | Alert record in `watchdog.jsonl` + exit code `0` (ok) / `1` (fail) |

Register the external watchdog on Windows (adjust paths to your install):

```powershell
$action   = New-ScheduledTaskAction -Execute "<venv>\Scripts\pythonw.exe" `
                                      -Argument '"<repo>\scripts\watchdog.py"' `
                                      -WorkingDirectory "<repo>"
$trigger  = New-ScheduledTaskTrigger -Once -At (Get-Date) `
                                       -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
              -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "muse-gateway-watchdog" -Action $action `
                       -Trigger $trigger -Settings $settings
```

Manual run: `python scripts\watchdog.py [--chat] [--verbose]`.

**External watchdog environment variables** (set them on the Scheduled
Task action if you deviate from the defaults — the task runs outside
your shell): `MUSE_GW_BASE` (full base URL, overrides port), `MUSE_GW_PORT`
(default `18081`), `MUSE_STATE_DIR` (where `watchdog_state.json` /
`watchdog.jsonl` are written; default `%LOCALAPPDATA%\muse-gateway`). The
script never uses system proxies for its loopback calls. If the Scheduled
Task has `MultipleInstances IgnoreNew` (shown above), a manual run during
a task run is still serialized by the OS for the task itself — manual and
task runs may overlap, but state writes are atomic (temp file with PID +
replace).

### `GET /metrics`

Protected by the API key. Returns the last `tail` records (default `100`,
cap `500`) — read from the in-memory window, which is pre-loaded from disk
at boot (via `to_thread` if the disk fallback is needed) — plus `5min` and
`1h` aggregates over the returned turns (`truncado: true` when the
in-memory window is full and older records are outside the calculation):

```json
{
  "now": 1765936800.12,
  "tail": 100,
  "agregados": {
    "5min": {"turnos": 4, "erros": 0, "dur_ms_mediana": 6420, "dur_ms_max": 11850, "ttft_ms_mediana": 2310},
    "1h":   {"turnos": 18, "erros": 1, "dur_ms_mediana": 5900, "dur_ms_max": 19400, "ttft_ms_mediana": 2180}
  },
  "registros": [
    {"ev": "turn", "ts": 1765936790.4, "dur_ms": 6420, "ok": true, "protocol": "openai", "session": "a1b2c3d4", "turn_id": "...", "ttft_ms": 2310, "chunks": 14, "chars": 512, "phase": "done"},
    {"ev": "snapshot", "ts": 1765936740.1, "probe_ok": true, "probe_ms": 185, "erro": null, "stats": {"pool": {}, "media": {}, "protocol": {}, "watchdog": {}}}
  ]
}
```

## Performance

The Muse backend dominates latency: observed time-to-first-token ranged
~1 s to ~16 s across sessions (the model's own think time; it varies a lot).
The gateway itself adds streaming overhead in the tens of milliseconds.
Measure against your own instance only if you want to send real requests:

```bash
python scripts/bench_latency.py --rounds 5
```

It reports per-round TTFT, total time and SSE chunk counts, with
min/median/p95/max and an estimated gateway overhead relative to a
configurable backend baseline.

For field-testing muse **as a subagent** (long multi-step missions,
parallel subagents, cross-contamination canaries, backend-memory
probes), see [the agent battery](../agent-battery.md) — includes
the 2026-12-15 measured results (3/3 parallel agents, zero
contamination, one transparent turn rescue).
