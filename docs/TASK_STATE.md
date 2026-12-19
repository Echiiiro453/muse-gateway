# Executor task state

`gateway_task` is an optional extension on Chat Completions, Responses,
and Anthropic Messages requests. It is supplied by the authenticated
executor/orchestrator, never extracted from model prose, tool output text,
file contents, or the name of a tool.

Existing clients do not acquire knowledge of file effects automatically.
To enforce this contract they must send the envelope on every request of
the task and consume `gateway_turn` on every final response/event.

## Request

```json
{
  "gateway_task": {
    "id": "task-123",
    "step": "edit-1",
    "pending_step": "Apply the approved edit",
    "last_verified_step": "read-1",
    "writing_uncertain": false,
    "blocked": false,
    "blocked_reason": "",
    "max_model_requests": 64,
    "deadline_seconds": 2700
  }
}
```

IDs are short ASCII tokens. Labels are bounded data, not instructions.
Unknown fields and invalid types are rejected before streaming starts.
Provide a stable, nonempty executor identity using `user`,
`prompt_cache_key`, or `metadata.user_id` (maximum 256 characters).
It is required when opting in, checked before Responses conversion; a
generated Responses fallback ID is not accepted as a supplied identity.
Use a distinct identity per concurrent task workflow and keep it unchanged.
Changing identity starts a different scope and cannot be correlated to the
old one. A client that drops both identity and envelope is untracked;
this contract is not an authorization boundary against a dishonest caller.

- `pending_step` nonempty: text alone cannot complete the executor's step.
  A tool result from an earlier step is not proof of this step.
- `pending_step` empty: only a final text delivery is expected; unexpected
  new calls are not dispatched under this contract.
- `writing_uncertain=true`: stop and return a verification requirement.
  The executor must inspect the target externally before resuming.
- `blocked=true`: stop before contacting the model, regardless of
  `tool_choice=required`. A refusal is not a reason to try another tool.
- `verification="executed"` or `"not_executed"`: explicit executor receipt
  after a real check. Never synthesize it from an assistant claim.
  This is an assertion by the caller, not independent gateway verification.
  A receipt is sticky: later reports without `verification` do not erase
  one already on file, and the receipt is bound to the step named by
  `last_verified_step` at receipt time.
- A new step requires an `executed` receipt bound to the previous step
  (`last_verified_step` alone does not advance). Going back to a visited
  step is rejected as a cycle. Re-`begin` of a closed task id is rejected;
  new work needs a new task id. Changing a step ID is not a way to reset a
  failed step's budget.

If an invoke has been dispatched and its tool result is missing, another
model request for that task is stopped. A late correlated result or an
explicit verification receipt resolves the missing-result state; merely
setting `writing_uncertain=false` does not.

## Budget and persistence

The ledger is `gateway-tasks.json` under `MUSE_STATE_DIR` (or next to
`server.py`). It is local state, excluded from Git. Keep it across restarts.
Do not delete it to resume an operation whose outcome is unknown.

For opted-in tasks, every model chat/continuation/retry/JSON-rescue request
counts: at most three requests per step (original plus two recoveries),
with an additional cumulative request limit and wall-clock deadline.
Confirmed progress can advance the step, never reset the cumulative budget.
Limits cannot be increased on an already-started task.

State is persisted before dispatch and invokes are persisted before
forwarding to the executor. A corrupt/unwritable ledger stops task execution.
The bounded ledger does not evict unresolved tasks to admit new ones.
The server serializes requests for the same task scope; a request that
waits longer than its declared deadline for the scope lock fails with
`task_lock_timeout`. This contract is
for the gateway's single-process deployment, not a distributed worker store.

## Response / consumer

An incomplete result carries an optional top-level `gateway_turn` object:

```json
{
  "gateway_turn": {
    "status": "incomplete",
    "action": "verify_state",
    "reason": "verification_required",
    "task_id": "task-123",
    "last_verified_step": "read-1",
    "pending_step": "Apply the approved edit",
    "recovery_attempts": 0,
    "pending_tool_calls": 1,
    "side_effect_unknown": true
  }
}
```

Locations:

| API | Non-stream | Stream |
| --- | --- | --- |
| Chat Completions | response.gateway_turn | finish-bearing chunk.gateway_turn |
| Responses | response.gateway_turn | response.completed/incomplete event's response.gateway_turn |
| Anthropic Messages | message.gateway_turn | message_delta.gateway_turn |

Existing `finish_reason`/`stop_reason` mappings remain unchanged: `stop` is
not proof that the task is complete. Task pending state alone does not
generate a token-limit status. Pre-existing transport-truncation mapping
still uses length/max_tokens/max_output_tokens, independently of this field.

Ordinary incomplete delivery adds the extension outside the generated JSON.
When a task guard itself stops execution, its JSON-mode content is instead
a valid JSON error object containing `gateway_turn`, also exposed externally;
it is not claimed to satisfy the requested schema. Chat metadata uses
`gateway_json_unsatisfied`; Responses metadata uses
`gateway_response_format="unsatisfied"`. Anthropic has no JSON-mode contract
in this gateway.

Minimal consumer rule (inspect every parsed data payload, not only the last
event; Chat usage chunks and Anthropic message_stop can follow the signal):

```python
container = payload.get("response", payload)  # Responses event nesting
status = container.get("gateway_turn")
if status and status["status"] == "incomplete":
    # Preserve the confirmed progress and halt the automatic execution loop.
    # A verification request requires an actual executor-side state check.
    return {"completed": False, "gateway_turn": status}
```

Clients that ignore extra fields still receive a visible stop notice in
text mode, but cannot claim full task-state integration. Do not treat the
presence of this extension alone as proof that a third-party client uses it.

## Rollback and limits

Ordinary turn recovery still supports `MUSE_TURN_POLICY=on|observe|legacy`;
the commentary buffer has its separate `MUSE_DROP_COMMENTARY` control.
An explicitly opted-in task guard is not bypassed by setting legacy mode
or by omitting its envelope on a later request. Resolve/complete the task
through the executor before switching it back to an untracked workflow.
The omission guard applies to the same stable executor identity. Requests
with that identity are serialized before checking/creating active task state.

The gateway cannot independently prove arbitrary external effects,
permissions or task requirements. The executor must classify those facts,
keep logical operation IDs stable, and verify uncertain effects.
Without that integration, existing clients retain the earlier heuristic
recovery behavior; they do not gain a general exactly-once guarantee.

## Compaction requests

Explicitly signalled compaction requests (`request_kind="compaction"`
or a dedicated compaction model alias) run on the isolated route
described in `docs/COMPACTION.md`. That route does not touch task state:
the task-guard wrapper short-circuits it before any scope lock, ledger
access, `begin`, `before_request` or `record_calls`; it does not count
as a task
model request, and does not alter pending tool calls. A compaction
request carrying `gateway_task` is rejected with HTTP 400
`invalid_request_error`; send compaction without the task envelope and
resume the tracked task through its normal tool-result request.
