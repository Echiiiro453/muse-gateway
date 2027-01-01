# Connect a client

[Documentation](../README.md) · [Português](../pt-BR/clients.md) · [Setup](setup.md)

Check [readiness](setup.md#verify-access) first. These examples use `MUSE_API_KEY` in the client process. Only give that key to software you trust. Keep local requests out of HTTP proxies and keep the gateway bound to loopback.

| Client | Base URL | Model |
| --- | --- | --- |
| OpenAI SDK, Codex | `http://127.0.0.1:18081/v1` | `muse` |
| Anthropic SDK, Claude Code | `http://127.0.0.1:18081` | `muse` |
| OpenCode | `http://127.0.0.1:18081/v1` | `muse/muse` |

## First message

Run `python -m pip install openai` in the **client** environment. This example sends one real prompt to Muse. Use `GET /v1/models` to inspect model names without generating text.

```python
import os
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:18081/v1",
                api_key=os.environ["MUSE_API_KEY"], max_retries=0)
reply = client.chat.completions.create(
    model="muse", messages=[{"role": "user", "content": "Say hello in Portuguese."}]
)
print(reply.choices[0].message.content)
```

For the Responses API, use `client.responses.create(model="muse", input="Hello")`. For streaming, pass `stream=True` and consume events. Both interfaces implement a [subset of the upstream APIs](configuration.md#request-parameters).

## OpenCode

Back up your config. Merge **only** the `muse` provider from the [V2 example](../../opencode-v2.example.jsonc) into `providers`, or use [V1](../../opencode.example.json) with `provider`. Keep existing entries. Start OpenCode with the key available, then select `muse/muse`.

`agents.compaction` is optional. Changing it can send the history of other projects to this provider. Review [compaction and rollback](../COMPACTION.md#opencode-v2) before choosing `muse/muse-compaction`. The [desktop voice provider](../realtime.md#opencode-v2) is separate. The OpenAI-compatible transport in OpenCode 2.6.7 can filter audio and video before the request reaches the gateway.

## Claude Code

In a dedicated Bash shell with the local key loaded:

```bash
ANTHROPIC_BASE_URL=http://127.0.0.1:18081 ANTHROPIC_API_KEY="$MUSE_API_KEY" claude --model muse
```

For direct HTTP, send `x-api-key` to `POST /v1/messages`. Tool names retain the spelling your client declares. `bash` can resolve to `Bash` if the match is unique. If both spellings exist, `BASH` is ambiguous and rejected.

## Codex

Merge these sections into `~/.codex/config.toml`. Keep any existing providers and profiles.

```toml
[model_providers.muse]
name = "Muse Gateway"
base_url = "http://127.0.0.1:18081/v1"
wire_api = "responses"
env_key = "MUSE_API_KEY"

[profiles.muse]
model_provider = "muse"
model = "muse"
model_context_window = 128000
model_max_output_tokens = 16384
```

Run `codex --profile muse`. These context and output budgets are client settings. See [task state](../TASK_STATE.md) for execution tracking.

## Responses history

By default, `/v1/responses` saves converted history in local SQLite. `store: false` disables this write for one turn. It does not erase earlier turns or control provider retention. Previous attachments become placeholders. `muse-web` does not support continuation by ID.

Send new input with `previous_response_id` and the same API key, `user` and `metadata.user_id`. Repeat any `instructions` that still apply. Use separate keys for clients requiring isolation: user fields are client assertions. After key rotation or an upgrade from before 0.11.6, resend full history without the old ID.

History expires one hour after its last authorized use. The 200-entry and 2 MiB total limits can evict records earlier, starting with older snapshots of the same conversation. If `gateway_history_available` is `false`, retain and resend the history on the next request. Summary persistence happens after sending the final event, so a subsequent write failure cannot update that event.

## Tools

For a safe first test, use [a fixed product catalog](../exemplos/tool_call.py) with the OpenAI SDK. It returns a synthetic price, accepts a single known SKU and caps the exchange at two requests. Run `python docs/exemplos/tool_call.py` from the project root. Both requests, when made, use your Muse account.

Your client validates arguments, requests approval and runs tools. Scope permissions to the task. Never pass a model-provided path or command straight to the filesystem or shell. After an uncertain timeout, inspect the destination before repeating a write.
