# muse-gateway

Local gateway that exposes a logged-in [Muse](https://muse.ai) (Meta) session as an
**OpenAI- and Anthropic-compatible API** with **native tool calling**, **isolated
sessions** and **vision** — speaking the same channel the official Chrome extension
uses.

Language: **English** | [Portugues (BR)](README.pt-BR.md)

![OpenCode driving muse-gateway: reading a buggy file, fixing it with a Muse-powered edit, and running the tests until they pass — real session, no mock](docs/opencode-demo.gif)

![muse-gateway protocol demo: health check, streaming chat and a native tool call captured end-to-end](docs/demo.gif)

![CI](https://github.com/Echiiiro453/muse-gateway/actions/workflows/ci.yml/badge.svg)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Status: experimental](https://img.shields.io/badge/status-experimental-orange)

## Features

| Feature | Details |
|---|---|
| OpenAI-compatible API | `POST /v1/chat/completions` (stream + JSON), `GET /v1/models` |
| Anthropic-compatible API | `POST /v1/messages` (stream + JSON), `POST /v1/messages/count_tokens` |
| Native tool calling | Model invokes tools through the daemon's `device_commands` / `client.invoke` protocol — no prompt injection, no emulation |
| Session isolation | Each conversation gets its own Muse session and dedicated connection (validated with parallel subagents, zero cross-bleed) |
| Turn reliability | Agent-discipline injection + automated recovery turns when the model ends a turn on a preamble instead of the answer |
| Vision | Images in messages are delivered as native multimodal items; the model actually sees them |
| Media generation | Generated images/video arrive as markdown with gateway-proxied URLs (`GET /media/<token>` — the VM host only resolves inside the Noise tunnel); lazy fetch + content-addressed disk cache, plus `POST /v1/images/generations` (OpenAI Images API) |
| Live dashboard | `GET /live` (HTML, 1s refresh) — see what the model is doing right now: phase, TTFT, chunks, tool calls, raw daemon events |
| Cold-start pre-warm | Standby connections **with pre-materialized empty sessions** kept hot in the background; arriving conversations inherit both — no TLS + Noise handshake, no `open_session` round-trips |
| Local-first security | Loopback bind, mandatory API key, no CORS, host allowlist |
| Health check | `GET /healthz` with pool statistics |

Works with tools that speak the OpenAI or Anthropic wire protocols:
[OpenCode](https://opencode.ai), Claude Code, the OpenAI/Anthropic SDKs, curl, etc.

## How it works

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

Raw protocol flow:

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
  POST /v1/messages           (Anthropic, stream + JSON, native tool_use)
  POST /v1/messages/count_tokens
  POST /v1/images/generations (OpenAI Images API)
  GET  /v1/models | GET /healthz (includes pool statistics)
  GET  /readyz                (readiness: 200 only with usable backend)
  GET  /media/<token>         (generated attachment bytes, no API key —
                               the 144-bit token is the capability)
```

## Quick start

### Windows setup assistant

1. Extract the project and double-click **Muse.cmd**. Use Python 3.11+ with pip and Tcl/Tk.
2. Click **Procurar** to select your own private Netscape session file.
3. Click **Iniciar**. Keep the window open once it shows **Conectado ao Muse**.
   **Configurar OpenCode** optionally adds a provider or saves a separate example.

The assistant sets up the local `.venv`. Scheduling is optional.
[Windows guide in Portuguese](docs/muse-facil.md) · Manual setup follows.

### 1. Export your session cookies

Log in to the Muse web app in your browser and export cookies in Netscape
format (e.g. with the "Get cookies.txt LOCALLY" extension). Keep only the
cookies for the `muse.ai` / `hatch` domains and save them as
`cookies-muse.txt` in the project root.

The file grants full access to your account. Never share it, never commit it.

### 2. Install and run

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows (or: source .venv/bin/activate)
pip install -r requirements.txt

python server.py --port 18081
```

On first boot the gateway generates a random API key, persists it to
`gateway-api-key.txt` and prints it once when freshly generated in an
interactive terminal (it is never printed to captured/logged output). All
requests must send it as `Authorization: Bearer <key>` (OpenAI style) or
`x-api-key: <key>` (Anthropic style).

### 2b. Autostart on Windows (optional)

`scripts/start_gateway.cmd` runs the gateway with output redirected to
`%LOCALAPPDATA%\muse-gateway\gateway.log` (rotated at ~10 MB), suitable for
Task Scheduler. It checks `MUSE_GW_PYTHON` first, then the repository's
`.venv`, then the parent directory's `.venv`. Put `cookies-muse.txt` in the
repository root or set `MUSE_COOKIES` for the task. Register a logon task:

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
                       -Principal $principal -Settings $settings -Force
```

`ExecutionTimeLimit ([TimeSpan]::Zero)` matters: the Task Scheduler default
(72 h) would kill a long-lived gateway. `MultipleInstances IgnoreNew` keeps
a manual run from colliding with the scheduled one.

### 2c. Docker (any OS)

Runs the gateway in a container; requires Docker with Compose v2. Export your
Muse cookies as described in step 1 and save them as `cookies-muse.txt` in the
project root (or point `MUSE_COOKIES` at another host path). The file is
bind-mounted read-only at `/app/cookies-muse.txt` — it is **never** copied
into the image, and the gateway hot-reloads it on the next request.

The cookie file grants full access to your Muse account. Never share it, never
commit it.

```bash
docker compose up -d --build
```

The port is published on loopback only (`127.0.0.1:18081`): the gateway is
reachable from this machine and nowhere else. On first boot the gateway
generates a random API key into `/app/state/gateway-api-key.txt` (named volume
`gateway-state`, which also keeps `sessions.json` and the paired-device UUIDs
across `docker compose down` and rebuilds). Container stdout is not a TTY, so
the key is never printed in logs; read it with:

```bash
docker compose exec gateway cat /app/state/gateway-api-key.txt
```

### 3. Use it

OpenAI SDK (Python):

```python
import json
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:18081/v1",
                api_key=open("gateway-api-key.txt", encoding="utf-8").read().strip())
tools = [{
    "type": "function",
    "function": {
        "name": "read_file",
        "description": "Read a text file on the user's machine.",
        "parameters": {"type": "object",
                       "properties": {"path": {"type": "string"}},
                       "required": ["path"]}}}]

messages = [{"role": "user", "content": "Read C:\\temp\\notes.txt."}]
while True:
    resp = client.chat.completions.create(
        model="muse", messages=messages, tools=tools)
    msg = resp.choices[0].message
    if not msg.tool_calls:
        print(msg.content)
        break
    messages.append(msg)
    for tc in msg.tool_calls:
        result = open(json.loads(tc.function.arguments)["path"]).read()
        messages.append({"role": "tool", "tool_call_id": tc.id,
                         "content": result})
```

Vision (multimodal):

```python
messages = [{
    "role": "user",
    "content": [
        {"type": "text", "text": "What is in this image?"},
        {"type": "image_url",
         "image_url": {"url": "data:image/png;base64,<base64>"}},
    ],
}]
```

**OpenCode V2:** [configuration and migration](opencode-v2.example.jsonc).
Use `muse/muse` for chat and `muse/muse-compaction` only for summaries.

OpenCode V1 (`~/.config/opencode/opencode.json`):

```json
{
  "provider": {
    "muse": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "Muse Gateway",
      "options": {"baseURL": "http://127.0.0.1:18081/v1",
                  "apiKey": "{env:MUSE_API_KEY}"},
      "models": {
        "muse": {"name": "Muse", "tool_call": true,
                 "limit": {"context": 200000, "output": 32768}}
      }
    }
  }
}
```

Claude Code:

```bash
export ANTHROPIC_BASE_URL=http://127.0.0.1:18081
export ANTHROPIC_API_KEY=$(cat gateway-api-key.txt)
claude
```

Codex (Responses API — `/v1/responses`, stream + tools incl.
`apply_patch`):

```toml
# ~/.codex/muse.config.toml
model_provider = "muse"
model = "muse"
model_context_window = 128000
model_max_output_tokens = 16384
```

```toml
# ~/.codex/config.toml
[model_providers.muse]
name = "muse"
base_url = "http://127.0.0.1:18081/v1"
wire_api = "responses"
env_key = "MUSE_GATEWAY_API_KEY"
```

```bash
export MUSE_GATEWAY_API_KEY=$(cat gateway-api-key.txt)
codex --profile muse
```

The `user` you send (or `prompt_cache_key`) seeds the conversation key;
without any identifier each request runs stateless (safe — Codex
resends full history every turn). Known Responses-API limitations are
listed in `docs/agent-battery.md` §8 of the bridge spec: toolset is
frozen during a tool-result continuation, `parallel_tool_calls: false`
and `tool_choice: "none"` are not enforced, and function schemas are
flattened by the backend.

## Configuration

| Flag / Env | Default | Description |
|---|---|---|
| `--session` / `MUSE_SESSION` | `auto` | `auto` (isolated session + connection per conversation), `primary` (account's primary session) or a fixed session UUID |
| `--cookies` / `MUSE_COOKIES` | `cookies-muse.txt` | Path to the Netscape cookie file |
| `--host` | `127.0.0.1` | Listen host (do not expose outside loopback) |
| `--port` / `PORT` | `18081` | HTTP port |
| `--api-key` / `MUSE_API_KEY` | generated, persisted in `gateway-api-key.txt` | Gateway API key |
| `MUSE_MAX_CONNS` | `6` | Max simultaneous connections in the pool |
| `MUSE_DEVICE_NAME` | `muse-gateway` | Device display name shown in Muse settings |
| `MUSE_IDLE_CLOSE` | `900` | Seconds before idle pool connections are closed (node goes offline when unused; the prewarmed standby connection is exempt) |
| `MUSE_PREWARM` | `1` | Keep standby connections pre-warmed (TLS + Noise + empty session done in background); arriving conversations inherit them — removes ~3-5s from first-turn latency. `0` disables |
| `MUSE_PREWARM_N` | `2` | Number of standby connections. `2` covers the OpenCode pattern: a session's first run fires a title-generation request (no tools) and the main agent request together — each inherits one |
| `MUSE_AGENT_DISCIPLINE` | `1` | Inject an agent-discipline block into every prompt's system section (stops intent-only preamble turns; set `0` to disable) |
| `MUSE_KEEPALIVE_S` | `600` | Seconds between cookie-session renewals (`GET /api/session`, rotated cookies merged back into the cookie file atomically). `0` disables |
| `MUSE_SSE_KEEPALIVE_S` | `15` | Seconds between SSE `: keepalive` comments while waiting for the first token. `0` disables |
| `MUSE_PRESENCE` | `0` | Persistent paired presence node (read-only file access for Muse web/app chats) — `1` enables. See "Persistent presence" below |
| `MUSE_PRESENCE_ROOTS` | your `Downloads` | Semicolon-separated root allowlist for the presence node's file commands |
| `MUSE_WATCHDOG_S` | `120` | Seconds between internal watchdog `identity` probes and metrics snapshots. `0` disables |
| `MUSE_WATCHDOG_FAILS` | `3` | Consecutive internal watchdog failures before emitting a `watchdog_alerta` record |
| `MUSE_RATE_LIMIT_RPM` | `60` | Per-API-key token-bucket rate limit (requests/min) on heavy generation routes (`/v1/chat/completions`, `/v1/responses`, `/v1/messages`, `/v1/images/generations`); excess gets `429` + `Retry-After`. `/healthz`, `/metrics`, `/live` are never limited. In-memory, resets on restart. `0` disables |
| `MUSE_RATE_LIMIT_BURST` | = RPM | Token-bucket capacity (max burst) per API key |
| `MUSE_API_KEYS` | (empty) | Extra valid API keys, comma-separated, besides the main key (`gateway-api-key.txt`); each key has its own rate-limit bucket. Empty = main key only. `GET /metrics` also reports `rate_limit` counters and in-memory estimated token `consumption` (totals, per-day UTC buckets for 7 days, top 5 sessions; resets on restart) |
| `MUSE_STATE_DIR` | repo root | Directory for persistent state files (`gateway-api-key.txt`, `sessions.json`, `gateway-nodes.json`, `turns_journal.jsonl`, `responses_store.db`) |
| `MUSE_RESPONSES_DB` | `<MUSE_STATE_DIR>/responses_store.db` | Path to the SQLite database storing Responses API conversation history |
| `MUSE_TURNS_JOURNAL` | enabled | Set to `0`, `off`, or `false` to disable appending turns to `turns_journal.jsonl` |
| `MUSE_DEBUG_ROUTES` | (unset / off) | Set to `1` to enable `GET /debug/tasks` (dumps absolute paths; disabled by default) |
| `MUSE_TOOLS_LIST` | `0` | Experimental: inject registered tool list into the system prompt (`1` enables; off by default) |
| `MUSE_CHAT_TIMEOUT` | `300.0` | Total timeout in seconds for a Muse chat turn |
| `MUSE_CHAT_IDLE` | `90.0` | Idle stream timeout in seconds waiting for the next Muse event |
| `MUSE_INVOKE_TTL` | `110` | Seconds before an unanswered invoke notifies the backend as expired (phase 1) |
| `MUSE_INVOKE_TTL_FULL` | `360` | Seconds before an unanswered invoke record is purged completely (phase 2) |
| `MUSE_REVIEW_BUFFER` | `1` | Review mode for the OpenCode `goal` plugin's judge requests (marker `You are now the reviewer`): streaming turns are buffered into ONE delta, the verdict contract (`verdict`/`reason`/`next_step`) is validated before delivery, tool invokes are blocked and explicitly rejected to the backend (`review_forbidden`), and generation budget is capped at 2 per request (GOAL-REVIEW v3). Since 22/12 (v4) the verdict is bound to the ATTEMPT that produced it: a terminal status of `failed`/`cancelled`/`canceled`/`interrupted`, a missing terminal status or a transport truncation NEVER delivers a verdict (a note without JSON goes out when the consumer's parser could otherwise read one; a later clean recovery still decides on its own merits), only root-level objects count (nested fields/arrays, duplicated decision keys and conflicting top-level verdicts are never resolved by order), the JSON rescue shares the same 2-generation budget and is suppressed once an invoke was rejected, and buffer overflow yields a fixed note without JSON while tool calls remain visible. `0`, `false`, `no`, `off` or `disabled` disables the ENTIRE review mode (detection, buffering, invoke blocking and verdict validation) — the gateway returns to pre-GOAL-REVIEW behavior (live deltas, legitimized invokes, no validation). Surrounding whitespace is ignored |

`GET /healthz` (requires the API key) reports VM status, Noise state and pool
statistics. It always answers HTTP 200 with `ok=true/false`; the `status`
field separates what is happening: `ready` (backend answered), `busy`
(pool saturated by legitimate turns — `ok=false`, but NOT a session
illness nor "auth invalid") and `unavailable`. `build_sha` appears only
when a trusted source provides it (`MUSE_BUILD_SHA` env in the service
environment; never inferred from the repo directory, since the running
process may be older). **Readiness** for deploys/monitors: `GET /readyz`
(same API key) answers 200 only with a usable backend and 503 with
`status` `busy`/`unavailable` — an HTTP 200 alone only proves the
PROCESS is up. Every response carries an `x-request-id` header (short
random id) to correlate client/gateway logs. `GET /debug/tasks` (same
API key, disabled by default; enable with
`MUSE_DEBUG_ROUTES=1`) dumps suspended asyncio task stacks and per-entry pool
state — use it to diagnose hung handlers.

### Parameter contract (P08 inventory)

The backend exposes exactly one model; sampling knobs belong to it, not the
gateway. Honest inventory of request parameters:

| Parameter | What the gateway does |
|---|---|
| `model` | Accepted and normalized for labeling (single backend) |
| `messages` / `input` | Mapped (validated; missing/invalid → 400 in the OpenAI error shape) |
| `stream` | Mapped (SSE; review/JSON turns buffer into ONE delta by design) |
| `tools`, `tool_choice` | Mapped with validation: `required` without tools, forced unknown name and unsupported types are rejected with 400; judge turns have tools blocked |
| `response_format` (`json_object` / JSON Schema) | Mapped; unsupported schema keywords are rejected explicitly (never pretended as full validation) |
| `user` / `metadata.user_id` | Mapped to conversation identity (stable `conv:` key) |
| `metadata` (task envelope `gateway_task`) | Mapped for the opt-in task contract (`gateway_turn` signals) |
| image `size` | Accepted and ignored — the model picks the size (documented at the Images endpoint) |
| image `response_format` | Mapped (`url` default proxy / `b64_json`) |
| `temperature`, `top_p`, `max_tokens`, `n`, `seed`, `logprobs`, `frequency_penalty`, `presence_penalty` | Silently ignored — the backend does not expose them; the gateway never pretends otherwise |
| `stop` / `stop_sequences` | Not supported: the backend does not expose stop sequences (recorded limitation, not a gateway feature) |

Error contract: every denial/validation failure answers in the protocol's
own SDK shape (`/v1/messages` → Anthropic `{"type":"error","error":{...}}`,
others → `{"error":{"message","type","code"}}`), carries `x-request-id`,
and after SSE headers were sent the adapters emit a terminal event instead
of trying to change the HTTP status.

## Persistent presence (read-only paired node)

With `MUSE_PRESENCE=1` the gateway keeps a dedicated paired node online
(`muse-gateway-presence`, outside the connection pool) registered with
read-only commands: `list_dir`, `stat`, `read_text`, `zip_list`,
`zip_read_text` (zips are processed in memory — never extracted to disk).
Conversations in the Muse web/app can then read allowed folders on your
machine through Meta's paired-device routing — no chat needs to pass
through the gateway, and the node stays online while idle (automatic
reconnect with backoff).

Security model — the executor is the boundary: root allowlist
(`MUSE_PRESENCE_ROOTS`, semicolon-separated; default: your `Downloads`),
secret denylist (`.env*`, cookies, `.ssh`, browser profiles... rejected
even through symlinks), byte caps and zip-bomb protection, 30
invokes/min rate limit, 10s timeout, an audit log line per invoke and
`presence_invokes` / `presence_denied` counters in `/healthz`. Shell and
write are never registered on this node — if writing is ever added, it
will be a different node, a different flag, a different decision.
`MUSE_PRESENCE=0` (default) disables everything.

## Native tool calling

Muse has a native client-side tool protocol (the same channel the official
Chrome extension uses):

1. The client registers command schemas via
   `POST /client/register-capabilities` -> `capabilities.device_commands`,
   with a persistent node UUID (the daemon pairs it as a "device" of your
   account, visible in Settings as `muse-gateway #N`).
2. Registered tools enter the model's tool catalog — no prompt injection, no
   persona conflicts.
3. When the model wants a tool, the daemon emits `client.invoke` on the event
   stream: `{"command_id": "read_file", "invoke_id": "<uuid>", "params_json": "{...}"}`.
4. The gateway translates that to `tool_calls` (OpenAI) / `tool_use`
   (Anthropic) and returns it to the client.
5. The client executes the tool locally and sends the result back.
6. The gateway answers the daemon with `POST /client/invoke-result` through
   the same connection — the model continues the turn until the final answer
   (possibly calling more tools).

The `invoke_id` becomes the `tool_call_id`, so multi-step agent loops work
natively.

## Session isolation

Reverse-engineering showed that `client.invoke` events are routed **by
connection, not by session**: with parallel turns sharing one connection, one
listener can steal another's invoke. The fix (validated experimentally):

- Each conversation (stable `conv_key` derived from system + first user
  message, persisted in `sessions.json`) gets its own Muse session,
  materialized in ~1s via a throwaway `chat/stream` + `chat/cancel`, plus a
  dedicated pooled connection with its own node UUID
  (`gateway-nodes.json`, LRU eviction of idle entries).
- `invoke-result` always goes back through the connection that received the
  invoke; if that connection died, the gateway falls back to a fresh round
  with the flattened history.
- Pending invokes expire after 360s.

Parallel OpenCode subagents were validated with distinct secrets in memory
and distinct tool results — zero cross-bleed.

## Turn reliability (anti-preamble defense)

A recurring failure mode in agent loops: after receiving tool results, the
model ends the turn with a short announcement ("Let me read the file...")
instead of the final answer, or with silence. The harness sees a complete
assistant message and the loop dies. The gateway defends with three layers:

1. **Agent discipline** (on by default, `MUSE_AGENT_DISCIPLINE=0` disables):
   a block injected into the system section of every prompt stating that a
   turn must end with the deliverable itself, never with intent.
2. **Turn reminder**: a short directive appended to the end of every
   flattened prompt, because the model weights the tail of the context more
   than the head.
3. **Recovery nudge** (automated): when a post-tool-results turn ends with
   no tool calls and text that is empty, under 250 chars, or under 400
   chars matching a preamble pattern, the gateway issues up to 2 extra
   turns on the same Muse session asking for the final result (the prompt
   is idempotent — "if you already delivered it, repeat it in full" — so a
   false positive on a legitimately short answer just repeats it). The
   recovered text is delivered raw, replacing the stale announcement, and
   SSE keep-alive pings hold the client connection during the extra turns.

Recovery-turn text is deliberately delivered without the tool-call marker
filter: a completed turn with text is the deliverable. Filtering whole
recovered reports caused a bug where a report that merely mentioned the
tool protocol (`toolcall:`) anywhere in its body was silently swallowed in
full — the client stream ended cleanly with only the announcement, no
error anywhere.

## Vision

`chat/stream` accepts multimodal `items` alongside `message`:

```json
{"type": "image", "mime_type": "image/png", "data_base64": "<base64>", "filename": "photo.png"}
```

Attachments are forwarded as native items. Backend acceptance and actual
reading depend on the format; local validation alone proves neither.
The gateway extracts them from OpenAI (`image_url`/`input_image` data or
remote URLs, `file`/`input_file` with `file_data` data URL or raw base64, or
`file_url` -- Chat Completions and Responses shapes) and Anthropic (`image`
and `document` base64/url/text blocks) messages; attachments in the latest
user message are attached natively, older ones become placeholders in the
flattened history (the Muse session remembers them anyway). Remote URLs are
downloaded server-side (public IPs only, ports 80/443, connecting to the
validated IP). Limits: ~10 MB per attachment, 10 attachments and 25 MB total
per turn, and a MIME allowlist (png/jpeg/webp/gif/bmp/heic/avif/tiff, pdf,
txt/md/csv/json, docx/xlsx/pptx, mp4; svg/zip are excluded) validated by magic
bytes -- anything else, and provider `file_id`s
the gateway cannot resolve, become a visible `[file unavailable: ...]`
placeholder instead of being silently dropped.

What the gateway does **not** have: a `/fs/upload` route (or any local file
storage) — attachments are always inline in the message itself
(`file_data`/`file_url`). Likewise `file_ref` (the Muse native
post-upload reference format, not verified here) is neither produced nor accepted by the gateway; send
`file_data` or `file_url` instead. Continuation turns (after `tool_use`
/ `client.invoke`) carry results as text only — the continuation protocol
has no attachment channel, so send a new attachment in the next new-turn
message and it rides a fresh round.

Manual backend probe: `python scripts/probe_attachment_acceptance.py --only txt`
(or `--only all`). It creates isolated sessions with synthetic files and
checks a marker present only inside the attachment. `ACCEPTED_INGESTED`
means the marker was recovered; `ACCEPTED_IGNORED` means reading was not
proven, not that the backend necessarily discarded the file. `file_ref`
is `NOT_TESTED`. `--json-out probe-results.json` creates a new JSONL file;
existing output files are never overwritten.

Probe statuses: `ACCEPTED_INGESTED`/`ACCEPTED_IGNORED`, `REJECTED_HTTP`/
`REJECTED_EVENT`, `INCONCLUSIVE_*` (429/5xx is `INCONCLUSIVE_HTTP`, except
malformed 5xx = `REJECTED_HTTP`), `AUTH`/`NETWORK`/`TIMEOUT`, `NOT_TESTED`.
Exit `0` = conclusive run (rejections included); exit `2` = inconclusive/
error: `AUTH`/`NETWORK`/`TIMEOUT`/`INCONCLUSIVE_HTTP`/`INCONCLUSIVE_PARTIAL`
abort the remaining scenarios, `INCONCLUSIVE_TOOL`/`INCONCLUSIVE` let them
run but still exit `2`.

Backend probe (2026-12-17): TXT and a valid one-page PDF recovered their
hidden markers. A ZIP sent directly by the diagnostic client did too;
ZIP remains excluded from the gateway allowlist. Malformed base64 returned
HTTP 500. The PNG control completed without a marker; `file_ref` was not
tested. These observations do not establish support for every allowed MIME.

Backend probe (2026-12-18, stdlib-built fixtures): minimal DOCX, XLSX and
PPTX plus Markdown, CSV and JSON files had their content-only markers
recovered (`ACCEPTED_INGESTED`). A 666x66 PNG with the marker drawn **only
as pixels** (no text chunk) also had the marker recovered by the model —
visual reading proven. Malformed base64 still returns HTTP 500 and no
longer aborts the remaining scenarios. `file_ref` remains `NOT_TESTED`.

## Live dictation (experimental, 0.10.0)

[WebSocket protocol and example](docs/realtime.md): `ws://127.0.0.1:18081/v1/realtime`
accepts PCM16 or Ogg Opus and sends partial and final transcripts via Voyager.
Local native clients only. Add `--reply` to `scripts/dictation.py` to hear one
spoken response after dictation. Audio is sent to Meta. The custom protocol
does not implement OpenAI Realtime or continuous full-duplex calls.
For faster playback on Windows, `--reply-local` reads Muse's answer with a
Brazilian Portuguese Windows voice. `--enter` ends recording on Enter and
`--pause-ms 480` ends it on a pause. Choose one endpoint option.

## MP4 input and web queries (experimental, 0.10.0)

Use `muse` with `{"type":"input_video","video_url":"https://example.org/clip.mp4"}`
in Responses, `{"type":"video_url","video_url":{"url":"..."}}` in Chat, or
a base64 `document` with `media_type: "video/mp4"` in Messages. Data URLs and
`file`/`input_file` work too. The gateway validates the container and video
track within the 10 MiB attachment limit. The live test covered reading,
cutting and reordering scenes from a short silent H.264 clip. Ask for the edited
MP4 as a chat attachment. Codec support and audio analysis depend on the provider.

For a standalone public query, send a single user text message to `muse-web`
on any of the three routes. Example for `POST /v1/responses`:

```json
{"model":"muse-web","input":"What is the round number?","web_url":"https://api.drand.sh/public/6776197","web_quote":true}
```

With `web_url`, the gateway reads public HTTPS static HTML, plain text, Markdown or
JSON (up to 1 MiB), sends up to 32,000 extracted characters starting at `web_offset`
(default 0) and appends the requested URL. Up to three HTTPS redirects are
revalidated individually. No cookies or JavaScript. Never submit private URLs.
`gateway_web` includes the final host, redirects, hashes, charset and `truncated`.
For the next excerpt use `offset + excerpt_chars`; compare `sha256` across reads.
Optional `web_quote: true` requires a matching evidence line (`QUOTE: `, 12–500
characters, whitespace normalized) or returns 502. The match verifies the
excerpt's presence; factual interpretation still needs review.
Without `web_url`, Muse is asked to search and provide HTTPS sources. Links
and live retrieval remain unverified. Optional `tools: [{"type":"web_search"}]`
on this alias does not emit `web_search_call`. `gateway_web.citations` contains
up to eight distinct HTTPS citations from Muse with `via` set to `resource` or
`presentation`. When the answer lacks a link, up to three are appended. A
plain link card can prioritize an existing citation but cannot supply one.
`presented_links` lists up to three displayed links without matching citations.
The filter excludes queries, fragments and some private paths. Native responses
keep `retrieval_verified: false` because the gateway never fetches these links.
Each query opens a fresh session that may remain in Muse history. Native
account permissions still apply. Use public information only. History,
`previous_response_id`, attachments, local tools and structured output are
unsupported. Streaming buffers the answer until validation. Empty, interrupted
or unsourced answers return HTTP 502.

## Media generation (images and video)

When the model generates an image or a video, the daemon emits a
`delta.presentation` event pointing at the VM's media host
(`<vm-id>.metaaivm.com`) — a host that only resolves **inside** the Noise
tunnel, so the URL in the raw event is useless to API clients. The gateway
rewrites it to a proxy URL and streams the attachment into the chat content
as markdown:

```text
![an old library](http://127.0.0.1:18081/media/<token>)
```

The token is a 144-bit capability (no API key on that route — image
renderers can't send auth headers; the host allowlist still applies). On
the first `GET /media/<token>` the gateway pulls the bytes through the
tunnel (any pooled connection — the attachment is *not* private to the
connection that generated it, and it stays fetchable for minutes), caches
them content-addressed on disk and serves them with
`Cache-Control: immutable`. The chat request itself never waits for the
download.

- `MUSE_MEDIA_PROXY=0` — serve the original VM URL instead (debug)
- `MUSE_MEDIA_CACHE_DIR` — cache location (default
  `%LOCALAPPDATA%\muse-gateway\media`)
- `MUSE_MEDIA_TTL_S` — map/cache retention (default 30 days, pruned at boot
  and checked per request; `0` disables pruning)
- `MUSE_MEDIA_PUBLIC_BASE` — override the base URL embedded in the markdown
  (its hostname is added to the guard's host allowlist)
- `MUSE_MEDIA_MAX_BYTES` — per-attachment fetch cap (default 256 MB)

Notes: the gateway assumes a **single instance per state directory**
(both `media_map.json` and the cache are per-process); `MUSE_MEDIA_PROXY=0`
stops URL rewriting but `/media/<token>` keeps serving already-issued
tokens until they expire (debug-friendly); browsers may keep a fetched
attachment in their private cache for up to a year (`immutable`) even
after the 30-day server-side token expiry — attachments are
content-unique per generation, so this is intentional.

`POST /v1/images/generations` (OpenAI Images API) wraps a full chat turn:
`prompt`, `n` (sequential generations, max 10), `response_format` `url`
(default) or `b64_json`. `size` is accepted and ignored — the model picks
the resolution. Media is sourced from the turn's **structured events** only
(`delta.presentation` and, as fallback, the `resources[]` of the final
`message_done`), never from markdown text — a `/media/` URL that appears
only in the model's reply text (echoed token, external citation) or a
`video` attachment is not treated as a generated image. URLs are
deduplicated across sources and rounds, so no double-delivery.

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
                       -Trigger $trigger -Settings $settings -Force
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

## Security

The gateway exposes your entire Muse session, so it is locked down by
default:

1. **Loopback bind** — listens on `127.0.0.1` only.
2. **Mandatory API key** — `Authorization: Bearer` / `x-api-key`, random
   24-byte secret persisted locally, timing-safe comparison.
3. **No CORS** — a malicious website open in your browser cannot read
   gateway responses via `fetch`.
4. **Host allowlist** — requests with a foreign `Host` header (DNS
   rebinding) are rejected with 403.
5. **Cross-app invoke rejection** — the daemon pairs gateway nodes as account
   "devices" visible to other clients on the same account (e.g. the Muse web
   agent). If a `client.invoke` event carries its own `session_id` that does
   not match the current turn's session, the invoke is rejected and logged.
   Legitimate turn invokes match, blocking external invokes.
6. **Idle connection close** — pool connections unused for `MUSE_IDLE_CLOSE`
   seconds (default 900) are closed by a sweeper running every 60s (skipping
   connections with pending invokes or in-flight turns, and the prewarmed
   standby). Without a live connection, the node appears offline on the
   account, narrowing the cross-app execution window. Connections reopen on
   demand on the next conversation with automatic tool re-registration.
7. **Memory-dump guard** — the Muse backend curates a persistent memory about
   the account (~400 KB observed: identity, infrastructure, project state) and
   injects it into **every authenticated session**, regardless of which client
   or conversation originated it. The mandatory agent discipline injected into
   every prompt classifies that memory as internal state and forbids the model
   from dumping, enumerating or summarizing it — even under direct requests,
   "audits" or insistence (it is still allowed to use it to contextualize the
   current task). **Important:** this is prompt-level defense, not a hard
   guarantee — Meta stores this memory server-side and the gateway cannot
   delete it. If privacy matters, use a dedicated account with no personal
   history for the gateway, and manage stored memories from the Muse web app.
8. **No sensitive-memory accumulation** — the same discipline instructs the
   model not to store financial data, credentials, document/card numbers,
   health data or full identifiers in its memory unless you explicitly ask it
   to remember that specific item.

See [docs/SECURITY.md](docs/SECURITY.md) for the operator threat model,
the prompt-injection surface, existing controls and operational
recommendations. In short: the memory protection above is
instruction-based and is **not an absolute guarantee** — treat the local
API key as a credential for the whole Muse session.

`/docs`, `/redoc` and `/openapi.json` are disabled.

## Project structure

| File | Role |
|---|---|
| `server.py` | FastAPI app: ConnPool, OpenAI + Anthropic endpoints, auth, health, vision plumbing |
| `muse/noise.py` | Noise XX (AESGCM/SHA256) — faithful port of the extension's implementation |
| `muse/proto.py` | Minimal protobuf for `hatch.noise` frames + chunking |
| `muse/transport.py` | RPC over Noise: request/response, body chunks, reassembly |
| `muse/client.py` | Token, wake, WebSocket, handshake, dispatcher, session materialization, chat/continue_turn, per-connection tool registry, invoke-result |
| `muse/bridge.py` | OpenAI/Anthropic schema conversion, history normalization/flattening, image extraction |
| `muse/metrics.py` | Rotating JSONL metrics history, protocol-drift tripwire, internal watchdog loop |
| `scripts/watchdog.py` | External out-of-process watchdog probe (for Scheduled Task) |
| `opencode.example.json` | Example OpenCode provider config |
| `sessions.json` | Persistent `conv_key -> session` map (runtime, local) |
| `gateway-nodes.json` | Fixed node UUIDs for pool slots (runtime, local) |
| `gateway-api-key.txt` | Local API key (runtime, local) |

Runtime files with account data are gitignored — keep them out of version
control.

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

## Performance

The Muse backend dominates latency: observed time-to-first-token ranged
~1 s to ~16 s across sessions (the model's own think time; it varies a lot).
The gateway itself adds streaming overhead in the tens of milliseconds.
Measure against your own instance:

```bash
python scripts/bench_latency.py --rounds 5
```

It reports per-round TTFT, total time and SSE chunk counts, with
min/median/p95/max and an estimated gateway overhead relative to a
configurable backend baseline.

For field-testing muse **as a subagent** (long multi-step missions,
parallel subagents, cross-contamination canaries, backend-memory
probes), see [docs/agent-battery.md](docs/agent-battery.md) — includes
the 2026-12-15 measured results (3/3 parallel agents, zero
contamination, one transparent turn rescue).

## Known limitations

- Pool saturation: above `MUSE_MAX_CONNS` active turns (or pending invokes),
  new conversations get an error until a slot frees up.
- A reconnect in the middle of a tool turn invalidates the pending invoke in
  the daemon; the gateway falls back to a fresh round with flattened history.
- Unanswered invokes expire after 360s (the daemon has its own ~125s timeout).
- Token usage fields report estimated counts (`ceil(chars/4)`, marked `estimated: true` with a documented margin) when the backend does not report usage; real input counts are used when available.
- Images in older history messages are not re-sent (the Muse session already
  remembers them; they become placeholders in the flattened prompt).
- Model name: `muse` (any other name is accepted and mapped).

## Legal / responsible use

This is an **unofficial, experimental** personal project. It is not
affiliated with, endorsed by, or supported by Meta. It authenticates with
your own logged-in session and may conflict with the service's terms of use;
use it at your own risk, only with your own account, and do not use it to
overload or abuse the service. Sensitive local files (`cookies-muse.txt`,
`gateway-api-key.txt`) must never be shared or committed.

## License

[MIT](LICENSE)
