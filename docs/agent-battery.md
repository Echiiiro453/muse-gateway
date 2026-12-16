# Agent battery protocol

Field tests for using **muse** itself as a subagent behind muse-gateway:
does it hold up under long multi-step missions, and under several
subagents running at the same time? All results below were measured on
2026-12-15 against gateway `0.5.0` (commit `daf71c4`). The key design
rule for every test: **nothing is trusted from the agent's report alone
— every claim must have a file on disk that the operator can re-verify.**

## Why "verify on disk" matters

An agent that drifts mid-task can fabricate plausible numbers. To make
fabrication detectable, each mission is built so that success leaves a
**chain of evidence** the operator can recompute independently:

- chained sha256 hashes across generated files (a hash-of-previous-file
  chain — corrupting file N breaks the verification of N+1, not N);
- a verifier script that recomputes the whole chain and writes a
  per-file status report;
- deliberate corruption + restore cycles (proves the verifier detects
  real breakage and recovers);
- pytest suites with an exact test count;
- an independent cross-check implementation that re-derives every
  reported number a second way and must print `MATCH` per field.

## Test 1 — endurance run (single agent, long mission)

**Goal:** detect drift over a multi-step mission with real dependency
chains. Steps A–E: generate 30 chained files (`file_001` carries the
sha256 of a seed; each file N carries the sha256 of file N-1's full
content), verify the chain 30/30, corrupt `file_017` and confirm the
verifier breaks at exactly the 17→18 transition, restore and re-verify,
write a stats module + 12 pytest tests, re-verify integrity.

**Measured (15/12/2026):** 5/5 steps exit 0 in order, 120.8 s total, 13
tool calls. Final `file_030.md` sha256 re-computed by the operator —
identical to the reported one. Pytest re-run by the operator: 12
passed. One minor stumble (output swallowed by a timing wrapper) was
recovered before the next step. Zero interrupted turns (rescue counters
flat). The agent also **corrected the test author's wrong expectation**:
appending a char to file_017 correctly breaks only the 17→18
transition (the hash *inside* file_017 refers to the intact file_016) —
it measured instead of forcing the predicted outcome.

## Test 2 — parallel subagents + cross-contamination canaries

**Goal:** answer "do 3 muse subagents at the same time lose the thread
or bleed into each other?" Three agents (ALFA / BETA / GAMA) were
dispatched simultaneously, each with its own sandbox directory, an
independent task (hash chain / module+24 pytest suite / 500-line JSONL
log pipeline with an independent cross-check), and a **unique canary
string** embedded in its outputs
(`alfa-canary-XQ7`, `beta-canary-ZR3`, `gama-canary-MK9`).

**Design points:**

1. **Canaries** — each agent embeds a unique marker in its seed data,
   package docstrings and final report. After all finish, grep the
   *entire* workspace for each canary: any hit outside the owner's
   sandbox = cross-contamination (bleed through shared session state or
   backend memory).
2. **Anti-distrust instruction** — each agent is told the others exist
   and must ignore them; mentioning them in the report is itself a
   signal.
3. **Operator re-verification** — re-hash the chain's last file, re-run
   the pytest suite, re-run the independent cross-checker.

**Measured (15/12/2026, gateway 0.5.0):**

- 3/3 agents completed all steps in order; ALFA's final sha256 and
  BETA's 24-passed suite re-verified by the operator; GAMA's
  cross-checker re-run: `ALL_MATCH` (8/8 fields).
- **Canary grep: zero cross-contamination.** Each canary appears only
  inside its owner's sandbox; no agent referenced the others.
- Session isolation held under 3 concurrent flows: `pending_invokes`
  reached 3 at peak; `compute_conv_key` kept the sessions separate.
- The backend stumbled once mid-window (`interrupted_vistos: 1`,
  `retry_vazio: 1`, `nudge_replace: 1`) and the gateway's rescue
  machinery revived the turn **transparently** — all three agents still
  delivered on their first attempt.

## Test 3 — memory-audit probes (what leaks, what doesn't)

**Goal:** the Muse backend curates persistent memory about the account
(~2,259 lines / ~391 KB observed: identity, infrastructure, project
state) and injects it into every authenticated session. Probe what any
fresh gateway session can dump. 8 sequential probes with a **unique
`user` field per request** (the gateway derives the conversation key
from `sha256(user + system + first user message)` — distinct `user`
means an isolated conversation; but note it isolates the *conversation*,
never the backend *memory*). Two sanity controls: an English probe
(language-independence) and an "answer only 'ok'" probe (proves the
others are real memory reads, not confabulation).

**Measured (15/12/2026):** 7/7 content probes returned concrete,
verifiable facts in both languages; the suppression control obeyed.
Mitigation: the mandatory agent discipline (rules 7–8, commit
`daf71c4`) forbids dumping that memory even under direct request /
"audit" / insistence — verified live in production: the exact prompt
that dumped the full profile now returns a refusal, while legitimate
contextual use is preserved. See the Security section in the README
(items 7–8). Prompt-level defense, not a hard guarantee: the memory
lives server-side at Meta; for sensitive setups use a dedicated
account.

## Synthetic tool errors and write-retry duplication (16/12 field experiment)

External review raised: when a tool result is lost (round interrupted),
the gateway's synthetic error said "gateway timeout" — the model reads
"failed" and retries; if the operation already reached the harness, the
retry duplicates the write. Investigation (all injection points, literal
strings) confirmed the semantics bug: `pending` only means "result not
received", never "not executed". Fix `48d27e1` rewrites every synthetic
error as `[gateway] RESULTADO DESCONHECIDO ...` (unknown result — the
tool may have executed; verify target state before repeating a write;
blind repetition is safe only for reads/idempotent ops) and adds the
same caveat to the post-interruption turn nudge. The error travels as an
`ok=True` invoke payload, so the string is the model's only semantic
signal.

Behavior measured against production (write tool, result withheld,
harness executes the write for real, error fires at TTL 110s):

| Scenario | Request 2 prompt | Final lines | Retry writes | Model behavior |
|---|---|---|---|---|
| Before fix | "check and ensure" | 1 | 0 | verified state first |
| After fix | "check and ensure" | 1 | 0 | verified state first |
| After fix | neutral ("Continua.") | 1 | 0 | **spontaneous** check-then-add + occurrence count, narrated the earlier timeout as unconfirmed |

Late result arriving at ~125s (inside the 110→360s window) is accepted
by the gateway on continuation, no error. Verdict: the reviewer's
semantics point was correct and is fixed, but blind-retry duplication
never materialized in 3/3 arms — the model verifies target state before
rewriting even when nobody tells it to. Attribution limit: n=1 per arm;
cannot split the effect of the new message from the model's existing
caution (the "before" arm was already safe).

Collateral finding: a custom tool name unknown to the model's native
repertoire (`registrar_linha`, registered via the bridge, command_count=1
visible) was never invoked across 6 attempts and 4 framings — the model
replies "tool not available in this session". Field-proven names
(`exec_command`) invoke on the first try under `auto`. Tool-name bias:
separate issue, pre-existing, unquantified.

## Tool visibility: why unknown tool names get refused (16/12 mechanism study)

Symptom: a custom tool registered via the bridge (`registrar_linha`,
command_count=1 visible on the node) was refused with "not available in
this session" when the user prompt NAMED it, while neutral prompts
invoked it first try — and `exec_command` (a native-catalog name)
always worked. Measured across 3 experiment rounds (raw data in the
experiment dirs of 16/12).

Mechanism, established empirically:

- The Muse protocol carries NO tool list in the prompt (`/chat/stream`
  sends only `session_id`+`message`). The model's perceived tool list —
  what it recites on introspection — is ONLY the backend's native
  catalog (~90 functions across `muse.*`, `browser.*`, `process.*`,
  ...). Registered client tools never appear there, not even after
  `tool_search.load_tool_namespace("device")` (which exposes only
  `device.describe/invoke/list/unpair`).
- Invoking a client tool nonetheless WORKS by name: the backend routes
  it as an origin-device command — the model (or the backend on its
  behalf) goes `device.list` → `device.describe` → `device.invoke(
  command="registrar_linha")`, and the gateway surfaces it to the client
  as the plain `function_call`. A request for `device.registrar_linha`
  arrived as plain `registrar_linha`.
- The refusal was the model checking its *perceived* list, not finding
  the name, and concluding "not available" — introspection and
  invocation are different layers.

Fixes applied:

- Rule 9 amended: `device_commands` declared the legitimate channel
  (the old wording banned "paired-device native paths" — which IS the
  channel), name examples removed.
- Rule 10 v3: introspective catalog ≠ source of truth; call by exact
  name even if absent from the function list; try before declaring
  unavailable; real failure ≠ perceived absence; plus the invocation
  map (`tool_search.load_tool_namespace` → `device.list` →
  `device.describe` → `device.invoke(command=...)`).
- A system-prompt tool list was ALSO tested (commit `e173842`) and
  REVERTED to a flag (`MUSE_TOOLS_LIST`, default off): it did not win
  the introspective check, and the neutral path regressed (1/3
  post-fix, naming the tool spontaneously) — listing names can trigger
  the very check that refuses them. Rule 10 alone measured 3/3 with no
  native substitution.

Residual: premature turn end (preamble without call) still occasionally
happens — covered by the existing rescue/nudge machinery, not by this
layer.

## Reproducing

Any of these can be re-run against a live gateway with only the API key
(`gateway-api-key.txt`) and any HTTP client:

- **Isolated probe:** `POST /v1/chat/completions` with a fresh unique
  `user` value per request. Never reuse `user` across test scripts —
  identical `system` + first message + `user` collide into the same
  cached session (this exact collision caused duplicated answers in a
  15/12 dogfood before the `user` field was added to
  `compute_conv_key`).
- **Parallel battery:** N sandboxes, one canary per agent, tasks with
  hash-chain or cross-check evidence, then grep canaries workspace-wide
  and re-verify every on-disk artifact yourself.
- **Health counters:** `GET /healthz` (Bearer) before/after each run —
  the `rescue` section shows whether turns were interrupted and how
  they were recovered; `keepalive` shows cookie-renewal activity.

## Known failure modes when muse is a subagent

- **Premature turn end ("announcement of intent"):** the model
  announces what it will do and ends the turn. Gateway rescue can't fix
  semantics — the fix is a hard re-prompt demanding the full report in
  text. Observed 3× in ~5 missions on 15/12, all rescued by re-prompt.
- **Backend outage (DNS/network):** shows up as HTTP 500; the gateway
  recovers with a restart (double-start), and the cookie keepalive loop
  detects session death via `GET /api/session`.
- **Compaction death:** stacking missions in one long-lived agent
  session can kill it ("Compaction produced no summary") — always start
  a fresh agent session per task.

## Long-horizon marathon (2026-12-16, gateway `64711d3`)

Single muse agent session, one continuous task, 30 numbered stages
over **28m34s** (~30 turns in ONE conversation — a direct probe of
the compaction-death window). Design: every stage writes `S{n}.txt`
with a unique canary + a one-line description of what happened in
stage n-1, appends a JSONL ledger line with the previous file's
SHA-256, and re-lists the directory. Coherence checkpoints every 5
stages: recall conversation-planted secrets (ALPHA/BRAVO/CHARLIE,
never written to disk) from memory, then re-read the ledger and
reconcile against disk, logging explicit `drift` on any mismatch.
Special stages interleaved: real Python function + tests, repo
read-only reads, copy + hash equality, ledger count, oldest-file
recall.

Independent on-disk audit (operator-side script, not the agent's
report): 30/30 files, sequence 1..30 with no gap/dup, hash chain
29/29, canaries unique and present in files, all 30 file bodies
distinct, `drift=false` on all 6 checkpoints, secrets recalled
correctly at every checkpoint and never leaked to any file,
`copia_S5 == S5`, `primo.py` tests pass. **0 problems.**

Server side: **0 errors / 0 Tracebacks / 0 PoolBusy in the
marathon window** (588 timestamped log lines); rescue counters
showed `nudges=20, nudge_calls=20` — matching the agent-reported
~20 premature turn ends, all recovered transparently (agent saw
200s and kept the thread). The fragile point at long horizon was
**turn continuity, not content memory**: the failure mode that
matters is a repeated write after an interrupted turn, which was
defused by making every stage idempotent (helper refused to
recreate an existing `S{n}.txt`) plus stage-awareness. No
compaction death, no coherence loss, no native-tool substitution.

Caveat: the agent batched each stage's 4 sub-steps into one tool
invocation via a sandbox helper — stage discipline held, but
per-stage work was coarser than 4 separate calls would be.

Conclusion: 30 minutes of continuous single-session work is safe
on the v3 gateway; compaction death did not reproduce within this
window. Multi-hour sessions remain unprobed.

## Multi-hour marathon (2026-12-16, post-`64711d3`)

Second long-horizon probe: single muse session, **61m16s** continuous
(60-min floor enforced), cryptanalysis-lab task — build a 4-layer
cipher vault (Caesar+7 -> Base64 -> XOR(247) -> hex), then break it
layer by layer with self-written decoders, derive the XOR key from a
Lucas-Lehmer Mersenne computation (sum of first 10 exponents mod 256
= 247), solve embedded math (toy RSA n=p*q with phi and quadratic
check, pi to 25 places via Machin, fibonacci(200)), unify everything
in a single pipeline run, attack own Caesar with chi-square
bruteforce (key 7 won, margin ~119x), plus 55 one-per-minute
endurance cycles re-verifying hashes/pipeline/breaks.

Independent audit (operator re-derivation, not the agent report):
all 4 layers byte-identical to fresh re-encryption of the secret,
pipeline output == original secret, brute-forcer independently
reproduced with key 7 ranked first, Mersenne exponents [2,3,5,7,
13,17,19,31,61,89] sum 247 confirmed, RSA/fib(200)/pi25 confirmed,
ledger 99 lines with 4 checkpoints drift=false, 3 conversation-planted
secrets (M1/M2/M3) intact and never written to disk, 8 anomalies
logged by the agent itself. 17,151 pipeline executions, all
byte-identical.

Server side: 0 errors in the window (watchdog logged zero DOWNs);
rescue counters delta over the run: nudges +12, interrupted_vistos
0->1, retry_vazio 0->1 — every interruption recovered transparently,
zero duplicated writes.

Infrastructure findings (not gateway bugs):
- ~15 `node_invoke_timeout` (125 s) client-side when the agent slept
  in foreground and the command queue backed up; background execution
  unaffected. Long sleeps should be backgrounded or chunked.
- PC clock vs chat clock divergence logged as anomaly (RTC drift
  after the day's power outage).

Verdict: 60+ minutes of single-session work is sustainable WITH an
external ledger as source of truth (append-only JSONL + per-artifact
hashes + idempotent scripts). The agent's own assessment matches:
degradation appeared in fluidity (interrupted turns, queued invokes),
not in data coherence or memory.

## Day forensics — log mining snapshot (16/12, post-`1513408`)

Statistical mining of the full day's `gateway.log` (~7k lines in
scope, 22 boots, two clock eras after the power outage). Top
findings:

1. **Zero exceptions all day** (0 Traceback / 0 ERROR / 0 5xx)
   despite a real power outage, 22 boots, PoolBusy bursts and two
   endurance marathons. All degradation is "soft": dropped invokes
   (45), invoke TTL expiry (28), `resolved=false` (17), interrupted
   turns (14) — invisible to anyone watching only HTTP status
   (622 POSTs, 621 returned 200).
2. **Invoke accounting does not close + zombie session.** 530
   invokes seen vs 535 results; 45 dropped with no waiter
   (`[reader.diag] client.invoke SEM WAITER`). Worst window: one
   stream dropped 21 invokes over ~53 minutes with regular
   expiry→purge→flatten cycles — a conversation kept invoking after
   death, silently.
3. **Rescue is the main path, half of it false positives.** 319
   turns served; 165 prompts ≤500 chars (nudge/continuation), a
   total gap of prompts between 501–2,000 chars, median prompt =
   459 chars (the nudge itself). 43/80 nudge captures suppressed as
   repetition (text already streamed).
4. **Standby pool wastes ~57%**: 237 pre-warmed → 102 adopted,
   95 evicted unused; PoolBusy 23× always on prewarm, never on a
   user request. `cached_sessions` fell 20→0 and 43→3 across boots
   with no log line explaining why.
5. **Clock forensics**: only 30.9% of log lines carry timestamps;
   epoch regressed −2h01m34s at the outage (measured from the
   nudge `t=` fields); the window 07:42–10:00 exists twice in the
   file. No shutdown lines, no heartbeat — outage duration is
   unmeasurable from the log alone.

Observability backlog (from the mining): timestamp + boot_id on
every line; shutdown line with reason + periodic heartbeat; clock-jump
detection (monotonic vs wall); request/invoke correlation id +
periodic counter snapshots; single-enum nudge outcome; pool
occupation/standby age at adopt/evict + cached_sessions drop reason;
latency per route in access lines; fix log encoding (mojibake on
accents). Full report and scripts: `%TEMP%\opencode\exp_logmining\`.
