# Architecture

[Documentation](../README.md) · [Português](../pt-BR/architecture.md) · [Configuration](configuration.md)

The client sends a request to the local API. The gateway authenticates it, translates the conversation and uses the account's Muse session to reach the remote service. Generated content and tool requests travel back to the client. The diagram covers chat with the default settings.

```mermaid
flowchart LR
    C["Agent harnesses<br/>OpenCode · Claude Code · OpenAI/Anthropic SDKs"]

    subgraph GW["muse-gateway · 127.0.0.1:18081"]
        AUTH["GatewayGuard<br/>loopback bind · Bearer/x-api-key · host allowlist"]
        POOL["ConnPool (max_conns=6)<br/>1 conversation = 1 dedicated connection<br/>standby pre-warmed with pre-materialized sessions"]
        RESC["Turn-rescue machinery<br/>empty-retry · nudges · reannouncer"]
        KEEP["Cookie keepalive loop<br/>rotates session cookies every 600s"]
    end

    subgraph M["Meta Muse backend (muse.ai)"]
        TOK["/api/hatch/token<br/>auth_token ~25 min"]
        WS["wss:// Noise_XX_25519 handshake<br/>protobuf RPC: chat/subscribe · register-capabilities ·<br/>chat/stream · client.invoke ⇄ invoke-result (native tools)"]
    end

    C -->|"OpenAI / Anthropic wire protocol"| AUTH
    AUTH --> POOL
    POOL --> RESC
    POOL -->|"lazy refresh + keepalive"| TOK
    POOL -->|"encrypted protobuf frames — no browser, no Chromium"| WS
    KEEP -.->|"/api/session"| M
```

## Sessions and tool calls

With `MUSE_SESSION=auto`, the gateway derives a conversation key from system instructions, the first user message and a client identifier when provided. Use a unique, stable `user` or `metadata.user_id` per conversation to avoid collisions between identical prefixes. Session mappings live in `sessions.json`. Separate conversations still share account memory and permissions.

1. A pool slot has a persistent node ID in `gateway-nodes.json`. The gateway registers the current tools on that connection. A node may appear in Muse settings.
2. `client.invoke` is routed by connection. A mismatched session ID is rejected. For registered tools, the exact command ID wins. A spelling that differs only in case must match a unique allowed command in the request.
3. The gateway returns `tool_calls`, Responses calls or `tool_use`. The **client** authorizes and executes operations. The result is correlated by invocation ID and sent over the owning connection.
4. A disconnect can invalidate a pending invocation. A fresh round may use the flattened history. Check the destination of any uncertain write. There is no exactly-once guarantee.

## Turn recovery

An agent may announce an action and end its turn. The default policy combines instructions with events, completion status and tool evidence. It can request up to two recovery attempts. It recognizes incomplete announcements heuristically; it cannot recall streamed text or guarantee that a filesystem operation happened. See [task state](../TASK_STATE.md) for executor-provided evidence.

Review mode blocks tool calls, buffers the verdict and validates the final attempt within a two-generation budget. Summary requests follow an [isolated path](../COMPACTION.md). Media, permission restrictions or uncertain timeouts may prevent a retry.

## Source map

| Path | Responsibility |
| --- | --- |
| [`server.py`](../../server.py) | FastAPI, authentication, conversation pool, request orchestration and streaming |
| [`muse/client.py`](../../muse/client.py) · [`transport.py`](../../muse/transport.py) | Session, event dispatcher, RPC, [framing](../../muse/proto.py) and [Noise](../../muse/noise.py) |
| [`bridge.py`](../../muse/bridge.py) · [`responses_bridge.py`](../../muse/responses_bridge.py) | Request normalization, attachments, tool schemas and adapter output |
| [`turn_policy.py`](../../muse/turn_policy.py) · [`turn_evidence.py`](../../muse/turn_evidence.py) | Recovery decisions and tool evidence |
| [`realtime.py`](../../muse/realtime.py) · [`rtc/`](../../muse/rtc/) | Dictation and direct voice transport |
| [`metrics.py`](../../muse/metrics.py) · [`scripts/`](../../scripts/) | Metrics, watchdogs, setup and operator utilities |

## Chat protocol flow

```
Browser session (cookies)
        |
        v
GET  https://muse.ai/api/session          -> dedicated VM id
POST https://muse.ai/api/hatch/token       -> auth_token (~25 min)
        |
        v
ConnPool (up to MUSE_MAX_CONNS=6 dedicated connections — 1 conversation = 1 connection)
  |- wss://hatch.metaaivm.com/v1/noise?vm_id=...&auth_token=...&app_id=hatch-web&app_version=2
     Noise_XX_25519_AESGCM_SHA256           -> 3-message handshake
     Protobuf RPC (ServiceFrame / ServiceRequest / NoiseTransportFrame with chunks)
       |- POST /chat/subscribe              -> NDJSON event stream (global + per session)
       |- POST /client/register-capabilities -> conversation toolset (device_commands)
       |- POST /chat/stream                 -> chat turn (isolated session)
       |      NDJSON event: client.invoke {command_id, invoke_id, params_json}
       |      (the model decides to call a tool — routed to the connection that owns the turn)
       |- POST /client/invoke-result        -> tool result back through the same connection
        |
        v
http://127.0.0.1:18081
  POST /v1/chat/completions   (OpenAI, stream + JSON, native tool_calls)
  POST /v1/responses          (Responses, stream + JSON)
  POST /v1/messages           (Anthropic, stream + JSON, native tool_use)
  POST /v1/messages/count_tokens
  POST /v1/images/generations (OpenAI Images API)
  GET  /v1/models | GET /healthz (includes pool statistics)
  GET  /readyz                (readiness: 200 only with usable backend)
  GET  /media/<token>         (generated attachment bytes, no API key —
                               the 144-bit token is the capability)
```

## Protocol notes (reverse engineering)

- **Handshake**: `Noise_XX_25519_AESGCM_SHA256` with idiosyncrasies: `h`
  starts at `SHA256(pad32(name) || "")`; `mixKey` recreates the CipherState
  (nonce resets); AESGCM nonce = 4 zero bytes + big-endian counter; message 1
  payload is plaintext; message 3 = encrypted static key + empty payload.
- **Framing**: `ServiceFrame{stream_id, request}` ->
  `ServiceRequest{service: 0, payload}` -> 65489-byte chunks wrapped as
  `NoiseTransportFrame` -> one encrypted WS message each.
- **Chat**: `POST /chat/subscribe` (global for tools + per session, without
  `after_*_seq` fields) -> `POST /chat/stream` -> NDJSON deltas
  (`delta.text_append`, `delta.message_done`).
- **Session materialization**: `chat/stream` with a fresh UUID creates the
  session immediately; `chat/cancel` right after ends the throwaway turn
  cleanly (~1s).
- **Tool calls**: `device_commands` (model channel) — not `hatch_app_commands`
  (web app UI only). Registration requires a prior global subscribe on the
  same connection; capabilities are bound to the connection id, so
  re-registration is needed after reconnects. `client.invoke` routes by
  connection/node, not by session — the reason for the connection pool.
  Invoke timeout is ~125s (daemon-side).
- **Post-invoke continuation**: intermediate `delta.message_done` (text equal
  to the pre-invoke text) -> `message_start` -> final deltas -> final
  `message_done` whose `transcript` is the authoritative text fallback.
- **Sleepy VM**: idle VMs return WS 502; `POST /api/hatch/vm/wake` wakes them
  (the client handles it; waking can take minutes).
- **zstd**: avoided by sending `Accept-Encoding: identity`.
- **Headers**: `x-app-id`, `x-request-id` are injected per request;
  `Authorization`/`Cookie` are forbidden inside the Noise tunnel.
- **Dedup**: the global and session subscriptions deliver byte-identical
  NDJSON lines; the client dedupes per line.
- **ai-sdk gotchas**: `asyncio.wait_for(agen.__anext__(), ...)` cancels the
  generator on timeout — use `asyncio.wait` with a reused task. Tool results
  in ai-sdk v7 need `output: {type: "text", value}` — a raw string makes the
  SDK omit `content`.
