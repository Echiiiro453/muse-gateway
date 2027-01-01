# Files, voice and the web

[Documentation](../README.md) · [Português](../pt-BR/media.md) · [Clients](clients.md)

## Attachments

Send attachments with the **latest user message**. The gateway forwards the files and the instruction as native items. Earlier attachments become placeholders in the flattened history. Tool results in a continuation are text only. Send new attachments on the next user turn.

| Input | Chat / Responses | Messages |
| --- | --- | --- |
| Image | `image_url` / `input_image` | `image` |
| Document | `file` / `input_file` with `file_data` or `file_url` | `document` |
| Audio | `input_audio` or a file | `document` with audio MIME type |
| MP4 | `video_url` / `input_video` or a file | `document` with `video/mp4` |

The defaults are **20 attachments per message, 10 MiB each, 30 MiB total** after decoding. `MUSE_ATTACH_TOTAL_MAX` changes the aggregate byte limit. The HTTP body limit is 64 MiB including base64 and history. The client or provider may impose tighter limits.

Supported formats include PNG, JPEG, WebP, GIF, BMP, HEIC, AVIF, TIFF, PDF, TXT, Markdown, CSV, JSON, DOCX, XLSX and PPTX. SVG and ZIP are excluded. Remote attachments require public HTTP(S) URLs on standard ports. Do not include private credentials. There is no `/fs/upload` endpoint, provider `file_id` lookup or `file_ref` support. Invalid inputs may appear as `[file unavailable: ...]` in the model context. Passing local validation does not prove the provider read a file.

Example content item for Chat Completions, with the placeholder replaced by actual bytes encoded as base64:

```json
{"type":"image_url","image_url":{"url":"data:image/png;base64,<base64>"}}
```

<details>
<summary>Optional live format checks and historical results</summary>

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

</details>

## Audio

- Chat or Responses content item: `{"type":"input_audio","input_audio":{"format":"wav","data":"<base64>"}}`. Messages: `{"type":"document","source":{"type":"base64","media_type":"audio/wav","data":"<base64>"}}`.
- Audio formats: WAV, MP3, M4A, Ogg Vorbis, Opus in Ogg, FLAC and AAC ADTS. Validation checks structure without decoding every sample.
- `POST /v1/audio/transcriptions`: multipart `file`, `model=muse`, `response_format=json` or `text`. Transcription relies on chat and may paraphrase speech. No timestamps.
- `POST /v1/audio/speech`: `{"model":"muse","voice":"default","input":"Hello","response_format":"mp3"}`. Up to 4,096 characters. MP3, WAV or raw PCM16 little-endian, mono, 24 kHz.

## Voice

Audio goes to Meta. Use only recordings you have permission to share. For microphone input or playback, install `sounddevice` in the client environment.

| Mode | Route and example | Behavior |
| --- | --- | --- |
| Dictation | `WS /v1/realtime` · `python scripts/dictation.py --wav speech.wav` | Custom protocol. Use mono 16 kHz PCM16 WAV for this command. Transcripts arrive progressively. |
| Spoken reply | `python scripts/dictation.py --mic 15 --reply` | Validates the text before playback. `--reply-local` uses Windows speech. Choose `--enter` or `--pause-ms 480` for early stopping. |
| Direct call | `WS /v1/realtime/native` · `python scripts/native_call.py --mic --unfiltered` | Sends live microphone audio until Ctrl+C or disconnect. Direct playback can include preambles. One call per process. |

For direct calls, install `requirements-rtc.txt` on the gateway and set `MUSE_NATIVE_VOICE=1` before startup. WebRTC needs UDP connectivity. The [protocol and OpenCode desktop setup](../realtime.md) describe consent, optional call duration and the separate one-time credential. Project tools and chat history are not passed into a desktop call.

## MP4

Use `muse` with `{"type":"input_video","video_url":"https://example.org/clip.mp4"}`
in Responses, `{"type":"video_url","video_url":{"url":"..."}}` in Chat, or
a base64 `document` with `media_type: "video/mp4"` in Messages. Data URLs and
`file`/`input_file` work too. The gateway validates the container and video
track within the 10 MiB attachment limit. The live test covered reading,
cutting and reordering scenes from a short silent H.264 clip. Ask for the edited
MP4 as a chat attachment. Codec support and audio analysis depend on the provider.

## Web queries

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

With `web_url` pointing to HTML, set `web_links: true` for up to 100 visible same-origin links in `gateway_web.links`. These links are extracted locally without visiting them.

## Generated media

When the model generates an image or a video, the daemon emits a
`delta.presentation` event pointing at the VM's media host
(`<vm-id>.metaaivm.com`) — a host that only resolves **inside** the Noise
tunnel, so the URL in the raw event is useless to API clients. The gateway
rewrites it to a proxy URL and streams the attachment into the chat content
as markdown:

```text
![an old library](http://127.0.0.1:18081/media/<token>)
```

Video and audio are returned as links. Keep these URLs private.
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
