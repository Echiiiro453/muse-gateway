# ![Muse Gateway](docs/assets/muse-gateway.svg)

**English** · [Português do Brasil](README.pt-BR.md) · [Documentation](docs/README.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

[![CI](https://github.com/Echiiiro453/muse-gateway/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Echiiiro453/muse-gateway/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/Echiiiro453/muse-gateway?color=087c70)](https://github.com/Echiiiro453/muse-gateway/releases/latest)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-306998)](docs/en/setup.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-6552ad)](LICENSE)

Connect **OpenCode, Claude Code, Codex or your own app** to your [Muse](https://muse.ai) session. Muse Gateway translates OpenAI and Anthropic requests, streams replies and routes native tool calls back to your client.

The gateway runs on `127.0.0.1:18081` without a browser. **Muse processes your requests remotely.** This experimental project is independent of Meta. Use only your own account and check the service terms before connecting.

## Quick start

You need an active Muse session and a **private Netscape cookie file** for that session. Keep it outside the checkout. Both the file and the gateway key grant access to your account. [Security policy](SECURITY.md)

| Environment | Start here |
| --- | --- |
| Windows | Open [Muse.cmd](Muse.cmd) from the extracted project. Select **Procurar** → your cookie file → **Iniciar**. [Windows guide](docs/muse-facil.md) (PT-BR) |
| Linux | [Quick install](docs/en/setup.md#linux): `bash install.sh --cookies "$HOME/cookies-muse.txt" --start` |
| macOS | Follow the commands below with Python 3.11+ and pip. |
| Docker Compose | [Mount the cookie file, start the service and check readiness](docs/en/setup.md#docker-compose). |

```bash
git clone https://github.com/Echiiiro453/muse-gateway.git
cd muse-gateway
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py --cookies "$HOME/.config/muse-gateway/cookies-muse.txt"
```

Adjust the cookie path before starting. In a second terminal, run `python3 scripts/watchdog.py --verbose` from the project root. Look for `[watchdog] ok`. This checks the backend without generating a reply.

**Next:** [Send a first message](docs/en/clients.md) · [Set up OpenCode](docs/en/clients.md#opencode) · [Troubleshoot startup](docs/en/setup.md#troubleshooting)

## Choose an interface

| Task | Interface | Guide |
| --- | --- | --- |
| Chat, streaming and tools | `POST /v1/chat/completions` · `POST /v1/responses` · `POST /v1/messages` | [Clients and SDKs](docs/en/clients.md) |
| Analyze images, documents, audio or MP4 | Attach files to the latest user message | [Formats and limits](docs/en/media.md) |
| Generate or retrieve media | `POST /v1/images/generations` · `GET /media/{token}` | [Generated media](docs/en/media.md#generated-media) |
| Transcribe or synthesize speech | `POST /v1/audio/transcriptions` · `POST /v1/audio/speech` | [Audio](docs/en/media.md#audio) |
| Dictate or have a live voice call | `WS /v1/realtime` · `WS /v1/realtime/native` (opt-in) | [Voice modes](docs/en/media.md#voice) |
| Read a public page or request sources | `muse-web` in a standalone text request | [Web queries](docs/en/media.md#web-queries) |
| Check service health | `GET /readyz` · `GET /healthz` · `GET /metrics` | [Operations](docs/en/operations.md) |

Clients vary in the attachments and tools they can send. The default `muse` model supports conversation; reserve `muse-compaction` for [summaries](docs/COMPACTION.md). Your client controls whether a requested tool runs.

<details>
<summary><strong>Demo: OpenCode fixes a file and runs the tests</strong></summary>

![OpenCode reads a file, edits it and verifies the fix with tests](docs/assets/opencode-demo.gif)

</details>

<details>
<summary><strong>Demo: health check, streaming and a native tool call</strong></summary>

![Terminal showing an authenticated health check, streaming and a tool invocation](docs/assets/demo.gif)

</details>

## Project resources

[Configuration](docs/en/configuration.md) · [Architecture](docs/en/architecture.md) · [Report a bug](https://github.com/Echiiiro453/muse-gateway/issues/new/choose) · [Report a security issue privately](SECURITY.md#reporting-a-vulnerability) · [MIT license](LICENSE)
