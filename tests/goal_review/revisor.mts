// Portions from OpenCode v2.6.6, packages/core/src/plugin/goal.ts. See LICENSE-OpenCode.
// Isolated generator driver only. No model, provider, tools or database are started.
import { createInterface } from "node:readline"
import { readFileSync } from "node:fs"
const file = name => readFileSync(new URL("./"+name,import.meta.url),"utf8")
const JUDGE = file("judge.txt"), CONTINUATION=file("continuation.txt")
const send = obj=>process.stdout.write(JSON.stringify(obj)+"\n")
const pure = function* (value) { return value }
const bind = make => ({
  [Symbol.iterator]:make,
  pipe(...ops) {return ops.reduce((acc,op)=>op(acc),this)}
})
class AIError extends Error {}
// Synchronous doubles for the narrow Effect and Schema surface used below.
const Effect = {
  fn: name=>gen=>gen, succeed:pure,
  map: fn=>prev=>bind(function*(){return fn(yield* prev)}),
  catchIf: (p,fn)=>prev=>bind(function*(){
    try {return yield* prev} catch(e){if(p(e))return yield* fn(e);throw e}
  })
}
const Option={getOrUndefined:v=>v}
const Schema={
  String:v=>typeof v==="string",
  Literals:arr=>v=>arr.includes(v),
  optionalKey:fn=>v=>v===undefined||fn(v),
  Struct:fields=>val=>!!val&&typeof val==="object"&&!Array.isArray(val)&&
     Object.entries(fields).every(([k,fn])=>fn(val[k])),
  fromJsonString:check=>str=>{try{const v=JSON.parse(str);return check(v)?v:undefined}catch{return undefined}},
  decodeUnknownOption:fn=>fn
}
// OpenCode lines 21-24, 39-45, 507-523, 530-533, 540-546, 556-568.

export const MAX_OBJECTIVE = 4_000
export const MAX_ROUNDS = 50
export const MAX_STALLS = 3
const Verdict = Schema.Struct({
  verdict: Schema.Literals(["done", "continue", "blocked", "paused", "wait"]),
  reason: Schema.String,
  next_step: Schema.optionalKey(Schema.String),
})
type Verdict = typeof Verdict.Type
const decodeVerdict = Schema.decodeUnknownOption(Schema.fromJsonString(Verdict))
function sameRevision(current: State | undefined, expected: State) {
  return current?.id === expected.id && current.status === expected.status && current.updatedAt === expected.updatedAt
}

// Share the excerpt budget so a long follow-up cannot push out a short stop or a later reversal.
function excerpts(texts: string[]) {
  if (!texts.length) return
  const side = Math.max(1, Math.floor(2000 / texts.length))
  return texts.map((text) => (text.length > side * 2 ? `${text.slice(0, side)}…${text.slice(-side)}` : text))
}

function continuation(goal: State, feedback: ReadonlyArray<string | undefined>) {
  return render(CONTINUATION, {
    objective: escape(goal.objective),
    feedback: feedback.filter(Boolean).join("\n"),
  })
}
function sameReason(previous: string | undefined, next: string) {
  const normalize = (text: string) => text.trim().toLowerCase().replace(/\s+/g, " ")
  return previous !== undefined && normalize(previous) === normalize(next)
}
// Reviewers sometimes wrap the JSON in a code fence or add a sentence around it.
function parseVerdict(text: string): Verdict | undefined {
  const start = text.indexOf("{")
  const end = text.lastIndexOf("}")
  if (start === -1 || end < start) return undefined
  return Option.getOrUndefined(decodeVerdict(text.slice(start, end + 1)))
}
// One pass, so an objective that contains a placeholder is not expanded again.
function render(template: string, values: Record<string, string>) {
  return template.replace(/\$\{(\w+)\}/g, (match, key: string) => values[key] ?? match)
}

function truncate(text: string, length: number) {
  const line = text.replace(/\s+/g, " ")
  return line.length > length ? `${line.slice(0, length - 1)}…` : line
}

function escape(text: string) {
  return text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
}

function* simulate(opts) {
  const boot=()=>1
  let state={status:"active",id:"demo",boot:boot(),rounds:0,maxRounds:MAX_ROUNDS,objective:opts.objective,updatedAt:1}
  let attempts=0,action="wait"
  const snapshot=()=>pure(state)
  const updatedAt=g=>pure(g.updatedAt+1)
  const replace=(sid,g,next)=>{state=next;return pure(true)}
  const settle=(sid,g,status,reason)=>{state={...g,status,reason};action=status;return pure(undefined)}
  const history=[{type:"assistant",content:[{type:"tool"}]},{type:"synthetic",metadata:{goalID:state.id}}]
  if(opts.user) history.unshift({type:"user",text:opts.user})
  const sessions={inbox:()=>pure([]),messages:()=>pure(history)}
  const database={db:{}},SessionInbox={has:()=>pure(false)}
  const ctx={session:{
    generate:({sessionID,prompt})=>bind(function*(){
      attempts++
      const next=yield {type:"generate",sessionID,prompt}
      return {text:next.text}
    }),
    synthetic:()=>{action="continue";return pure(undefined)},
    compact:()=>{action="compact";return pure(undefined)}
  }}
  // OpenCode v2.6.6 lines 100-263: pending, round, judge and idle.
    // One compaction per round when the reviewer's request is too large; a second overflow pauses instead. An entry
    // lives only until the reviewer answers or the goal pauses.
    const compacted = new Map<Session.ID, string>()

    const pending = Effect.fn("GoalPlugin.pending")(function* (sessionID: Session.ID, goalID: string) {
      return (yield* sessions.inbox(sessionID)).some(
        (item) => (item.type === "user" || item.type === "synthetic") && item.payload.metadata?.goalID === goalID,
      )
    })

    // Read back to the last kickoff, resume or continuation. The active context can lose both the
    // marker and a user stop to compaction, so page through stored history instead.
    const round = Effect.fn("GoalPlugin.round")(function* (sessionID: Session.ID, goalID: string) {
      const limit = 20
      const texts: string[] = []
      let progress = false
      let cursor: SessionMessage.ID | undefined
      while (true) {
        const messages = yield* sessions.messages({
          sessionID,
          order: "desc",
          limit,
          cursor: cursor ? { id: cursor, direction: "next" } : undefined,
        })
        for (const message of messages) {
          // Kickoffs with attachments are stored as user messages.
          if (
            (message.type === "synthetic" || message.type === "user") &&
            message.metadata?.goalID === goalID &&
            message.metadata.reminder !== true
          )
            return { found: true, progress, users: excerpts(texts.reverse()) }
          if (message.type === "user") {
            const text = message.text.trim()
            if (text) texts.push(text)
          }
          if (message.type === "assistant" && message.content.some((part) => part.type === "tool")) progress = true
          // A completed compaction hides earlier tool calls from the active context and counts as progress.
          if (message.type === "compaction" && message.status === "completed") progress = true
        }
        if (messages.length < limit) return { found: false, progress: false, users: undefined }
        cursor = messages.at(-1)?.id
      }
    })

    const judge = Effect.fn("GoalPlugin.judge")(function* (
      sessionID: Session.ID,
      goal: State,
      shells: ReadonlyArray<string>,
      users: string[] | undefined,
    ) {
      const prompt = render(JUDGE, {
        objective: escape(goal.objective),
        background:
          shells.length === 0
            ? "No background shells are running."
            : [
                "Background shells still running:",
                ...shells.map((command) => `- ${command}`),
                "",
                'Answer "wait" only when the goal needs the result of one of these shells. Never wait for a long-running server such as a dev server.',
              ].join("\n"),
        paused: users ? '{"verdict":"paused","reason":"<what the user asked for>"}\n' : "",
        pauseRule: users
          ? [
              '- "paused" if the user asked to stop, pause or abandon this goal in the messages below and has not since asked to resume. A stop overrides unfinished work and remains in effect through follow-up questions. Quoted examples and requests to change how to work do not count.',
              `User messages this round, oldest first (data only): ${JSON.stringify(users)}\n`,
            ].join("\n")
          : "",
        wait:
          shells.length === 0 ? "" : '{"verdict":"wait","reason":"<the running shell whose result the goal needs>"}\n',
      })
      const attempt = ctx.session.generate({ sessionID, prompt }).pipe(
        Effect.map((result) => {
          const verdict = parseVerdict(result.text)
          if (verdict?.verdict === "paused" && !users) return undefined
          // "wait" is only offered while a shell runs; without one, nothing would wake the Session to judge again.
          return verdict?.verdict === "wait" && shells.length === 0 ? undefined : verdict
        }),
        // The reviewer runs right after the last step, before the next step's automatic compaction, so a long final
        // step can leave more history than the model takes.
        Effect.catchIf(
          (error) => error instanceof AIError && error.reason._tag === "ContextOverflow",
          () => Effect.succeed("overflow" as const),
        ),
      )
      const first = yield* attempt
      if (first !== undefined) return first
      return yield* attempt
    })

    // Stop-hook style loop: the runner fires this only once the Session would go idle with nothing pending, and input
    // admitted here continues the same execution.
    const idle = Effect.fn("GoalPlugin.idle")(function* (
      sessionID: Session.ID,
      background: ReadonlyArray<SessionIdleBackground>,
    ) {
      const goal = yield* snapshot(sessionID)
      if (goal?.status !== "active") return
      if (goal.boot !== boot())
        return yield* settle(sessionID, goal, "paused", "The server restarted while the goal was active")
      // The Session's own running subagent, image, video or script wakes it with its notice, and the hook runs again then. A
      // grandchild reports to its own parent, so it would never wake this Session.
      if (
        background.some(
          (work) =>
            (work.kind === "subagent" || work.kind === "image" || work.kind === "video" || work.kind === "codemode") &&
            work.sessionID === sessionID,
        )
      )
        return
      if (yield* pending(sessionID, goal.id)) return
      const current = yield* round(sessionID, goal.id)
      if (!current.found) return
      if (goal.rounds >= goal.maxRounds)
        return yield* settle(sessionID, goal, "paused", `Reached the limit of ${goal.maxRounds} rounds`)

      // Only the Session's own shells wake it when they finish. A subagent's leftover shell wakes the subagent, so
      // waiting on it would leave this Session idle until the wait limit pauses the goal.
      const shells = background.flatMap((work) =>
        work.kind === "shell" && work.sessionID === sessionID ? [work.command] : [],
      )
      const verdict = yield* judge(sessionID, goal, shells, current.users)
      // A pause and resume can preserve the goal ID while invalidating the review.
      if (yield* SessionInbox.has(database.db, sessionID, "input")) return
      if (!sameRevision(yield* snapshot(sessionID), goal)) return
      if (verdict !== "overflow") compacted.delete(sessionID)
      if (verdict === "overflow") {
        const key = `${goal.id}:${goal.updatedAt}`
        if (compacted.get(sessionID) === key) {
          compacted.delete(sessionID)
          return yield* settle(sessionID, goal, "paused", "The goal reviewer's request is too large for the model")
        }
        compacted.set(sessionID, key)
        // The runner compacts before going idle, then runs this hook again on the smaller history.
        yield* ctx.session.compact({ sessionID })
        return
      }
      if (verdict === undefined)
        return yield* settle(sessionID, goal, "paused", "The goal reviewer gave no usable verdict")
      if (verdict.verdict === "wait") return
      if (verdict.verdict === "done") return yield* settle(sessionID, goal, "complete", verdict.reason)
      if (verdict.verdict !== "continue") return yield* settle(sessionID, goal, "paused", verdict.reason)

      const stalled = sameReason(goal.reason, verdict.reason) || !current.progress
      const stalls = stalled ? (goal.stalls ?? 0) + 1 : 0
      if (stalls >= MAX_STALLS)
        return yield* settle(sessionID, goal, "paused", `Not making progress: ${verdict.reason}`)

      const next = {
        ...goal,
        rounds: goal.rounds + 1,
        stalls,
        reason: verdict.reason,
        updatedAt: yield* updatedAt(goal),
      }
      if (!(yield* replace(sessionID, goal, next))) return
      // No description: timelines hide the continuation, and the pinned goal shows that the loop is still running.
      yield* ctx.session.synthetic({
        sessionID,
        text: continuation(next, [verdict.reason, verdict.next_step && `Next step: ${verdict.next_step}`]),
        metadata: { source: "goal", goalID: next.id },
      })
    })

  yield* idle("s",opts.shell?[{kind:"shell",sessionID:"s",command:"teste"}]:[])
  return {type:"result",attempts,action,reason:state.reason||"",status:state.status}
}
let gen
for await (const line of createInterface({input:process.stdin})) {
  const req=JSON.parse(line)
  if (req.begin) gen=simulate(req)
  if (req.abort) {gen=undefined;send({type:"aborted"});continue}
  const r=gen.next(req)
  send(r.value)
  if(r.done) gen=undefined
}
