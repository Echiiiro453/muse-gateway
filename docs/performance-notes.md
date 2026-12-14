# Performance notes

Latency profile of muse-gateway, based on measurements taken on
2026-12-14. The short version: the Meta backend's think time dominates
warm turns; the gateway's own streaming overhead is small, and its
cold-start connection cost is now off the critical path.

## Measured latency (structured bench, post-optimization)

Run with `scripts/bench_latency.py` against the live gateway:

- **Warm turns** (same conversation, connection + session hot):
  TTFT **645-700 ms** in the stable case, with occasional jumps to
  1.1-2.0 s — those jumps are backend think-time variance, since no
  setup work remains on the gateway side.
- **First turn of a new conversation** (standby connection adopted +
  fresh `open_session`): TTFT ~**3.6 s**.
- **First turn of a conversation with cached session + adopted standby
  connection**: TTFT ~**4.0 s**, while the same conversation's warm
  median is 0.66 s.
- **Repeat turn of an already-warm conversation**: TTFT ~**0.7-0.8 s**
  (cold penalty gone).

Interpretation: the gateway's connection cost (TLS + token + WSS +
Noise handshake) no longer sits on the first-turn critical path — the
standby pre-warm + shared token cache moved it to background. The
remaining ~2.2-3.3 s first-turn penalty is **backend session warm-up**
(the Muse VM is slower on the first turn it serves in a session), plus
the `open_session` RTTs on brand-new conversations. That part is not
fixable client-side beyond pre-materializing a standby session (future
work).

Earlier same-day observations on the pre-optimization build: TTFT
1.2 s / 2.1 s / 6.0 s, with the first turn after a gateway restart at
the high end (~6 s) — consistent with the removed cold-connection
block.

In the streaming path (`chat_events()` / `run_chat_round()` in
`server.py`), events are forwarded as they arrive from the backend;
while the model is still thinking, the gateway emits keep-alive pings
rather than buffering output.

## Cold-start optimizations (implemented 2026-12-14)

- **Standby pre-warm** (`MUSE_PREWARM=1`, default on): at startup the
  pool connects one spare Muse connection (token + TLS + WSS + Noise)
  in the background. The first arriving conversation adopts it and
  re-warms a replacement in the background. Log trace:
  `standby adotada por conv:...` / `standby pre-aquecida (slot N)`.
- **Shared token/vm_id cache**: every pooled connection reuses one
  `/api/session` + `/api/hatch/token` result for the token TTL (~25 min)
  instead of refetching per connection.
- **Parallel session-open × tool-registration**: `open_session` and
  `register-capabilities` (which is global, not per-session) run
  concurrently on new conversations, saving ~2 round-trips.
- **Idle close default raised** (`MUSE_IDLE_CLOSE=900`, was 300):
  a >5-minute pause no longer forces a full reconnect + re-subscribe +
  re-register on the next turn.
- **No fence hold in ToolCallFilter**: responses starting with ` ```
  stream immediately (the old 160-char hold delayed the first token of
  code-block answers by a whole generation stretch).

## Live dashboard

- `GET /live` — HTML dashboard, auto-refreshing every second.
- `GET /live/data` — the same data as JSON.

Both show in-flight and recent turns: phase
(`sent` / `thinking` / `streaming` / `tool_call` / `done` / `error`),
TTFT, SSE chunk count, characters streamed, the tool called (if any),
a tail of the streamed text, and any non-standard daemon events seen
during the turn. The event counters doubled as a protocol discovery
tool: during the think phase the daemon emits `agent.status`,
`task.status`, `message.user` and `sessions.updated` events that were
previously dropped silently.

Auth is the same API key as the rest of the gateway, passed either as
the `?key=` query parameter or in the `Authorization` header. The
dashboard is loopback-only, like the gateway itself.

## Reproducing the measurement

```bash
python scripts/bench_latency.py --rounds 5
```

The benchmark reports per-round TTFT, total time until `[DONE]`, and
SSE chunk counts, summarized as min/median/p95/max, plus an estimated
gateway overhead (TTFT minus the configured backend baseline).

Flags: `--rounds`, `--baseline`, `--url`, `--model`, `--prompt`,
`--max-tokens`, `--timeout`, `--key-file`. The API key comes from the
`MUSE_GATEWAY_KEY` environment variable or, failing that, the key file
(`--key-file`).

## What dominates

Backend think time dominates warm-turn latency and is not fixable
client-side. Gateway-side cold-start connection cost is handled by the
standby pre-warm; the residual first-turn penalty is backend session
warm-up (~2-3 s) and is only removable by pre-materializing a standby
session in the background (future work — it saves one conversation's
first turn at the cost of holding an extra empty session on the
account).
