---
name: lcl
description: >-
  Runs the Living Checklist Loop (LCL) — a single growing markdown checklist that
  drives software development and hardware design. Agents take turns in a loop:
  each round audits the previous work, completes the first unfinished item, and
  attaches proof. Use when the user says "spusť LCL", "start the checklist loop",
  "run LCL", "lcl", "living checklist loop", "další kolo smyčky", "založ checklist
  loop", "zkontroluj a pokračuj v checklistu", or wants a self-checking, evidence-
  backed, feature-by-feature workflow over a CHECKLIST.md file.
---

# Living Checklist Loop (LCL)

Drive a project through one growing `CHECKLIST.md`. **You are the PM, not the round
agent.** Each round is done by a *fresh* agent you spawn; you set it up, read its
result, and stay available to the owner while it runs. The full design is in
`references/mechanism.md`; the exact per-round steps are in
`references/round-protocol.md`. Read those before running rounds.

## The two rules that outrank convenience

**1. A fresh agent per round — never do the round inline.** Step 2 of every round is
*audit your predecessor*. An agent auditing its own previous work is worthless: it
already believes its own assumptions, so it re-confirms them instead of testing them.
The independence of the audit is the entire mechanism — it is what makes `[x]` mean
something. Doing the work yourself feels faster and quietly destroys the ratchet.

**2. The round runs *beside* the human, not instead of them.** Spawn the round agent
**in the background** and stay reachable: the owner must be able to write to you at
any time — to steer, to add an item, to answer a `[Q]`, to sign off a `[?]`. A round
is work, not a queue the human has to stand in. (See `references/mechanism.md` §7.)

You are the PM: you read the file, compute what the round should take on, spawn the
agent, and process what comes back. **You do not write the project's code.**

## Step 0 — figure out intent

Decide which the user wants, then act:

- **Init** — no checklist yet, or "založ / start a new loop" → go to *Init a checklist*.
- **Run (you as PM)** — "spusť smyčku / další kolo / zkontroluj a pokračuj" → go to
  *Run rounds here*. You spawn a fresh background agent per round.
- **Run (automated)** — user wants hands-off / CI / an external agent to run many
  rounds unattended → go to *Automated runner*.

Locate the checklist first: look for `CHECKLIST.md` in the working folder. If none
exists and the user wants to run, offer to init one.

## Init a checklist

1. Copy `references/CHECKLIST.template.md` to `CHECKLIST.md` in the user's folder.
2. Ask the user for the starting point: what the project is, its first 1–3 sections
   (modules / areas), and a few concrete items each must satisfy. Keep it small —
   the file grows during the loop.
3. Fill sections (`## Title` with a `> Popis` for humans and agents) and items with
   real IDs (`T-001`, `T-002`, …). Set Meta `next-id` and `round: 0`.
4. Show the file. Offer to run the first round.

For an **existing codebase**, `references/cz sync` audits it into a starter skeleton
in one step. Re-running `cz sync` on a file that already exists is a **read-only drift
report** (what the project is today vs. what the checklist captures) — never a rewrite:
in a finished project the checklist belongs to the project, not to the tool. `cz doctor`
reports what the project is and how deeply the loop is wired in (states, round, dialect,
coexisting `DIARY.md`/`UKOLY.md`/… flow). Both are read-only and safe on a repo
czechlist doesn't own.

## Run rounds here (you as PM)

Before starting a round, run the **fail-fast stop check** (below); if it fires, stop
and report — do not spend a round.

**Your job per round, as PM:**

1. **Set up the round prompt once, in the repo** — `LCL_ROUND_PROMPT.md` next to the
   checklist: the round protocol plus the project's operating context (how to run the
   tests, where the traps are, what not to touch). Any session can then find it.
   Keep claims in it **verifiable by command, not asserted** — write "measure the
   baseline yourself" rather than "the baseline is 411/0". A stale promise like that
   is worse than none: an agent who sees a failure the prompt "already knows about"
   writes off its own regression.
2. **Spawn a fresh agent in the background** with: read `LCL_ROUND_PROMPT.md` and do
   one round. Let it read the state itself — pre-chewing "the last `[x]` is T-099,
   the first actionable is T-084" moves the work into *your* context, which is
   exactly where it gets stale and wrong.
   **One thing you MUST hand it: the round number.** Read `round` from Meta, add one,
   put it in the prompt. The agent writes it down; it never picks it itself. You are
   the single place that assigns it, so two agents can't collide (they did: two got
   `R47`). Without a runner, you are also the only one who enforces that `round`
   actually moved — and if it doesn't, the whole fail-fast layer (`stall`,
   `max-reopens`, `qd-patience`) silently never fires, because it counts in rounds.
3. **Stay available** while it runs. Answer the owner, take new items, resolve `[Q]`.
4. **Process the result**: read the summary, sanity-check the proof, decide the next
   round. Surface `[Q]`/`[D]`/`[?]` to the human — those are theirs, not yours.

**What the round agent does** (it follows `references/round-protocol.md` literally —
this is here so you can check its work, not so you can do it yourself):

1. Read the whole `CHECKLIST.md`: Meta, section descriptions, **invariants** (treat
   as axioms — never re-verify), items, and the log.
2. **Audit the predecessor.** Find the last `[x]` and check its `proof`. If it does
   not hold → reopen it (`[ ]`), take ownership, fix it first, and record in `notes:`
   what was wrong and why the fix is right.
3. **Pick** the first `[ ]` whose `depends-on` are all `[x]`. Claim it: `[~]`, add
   `owner:` + `since:`, set `lock:` in Meta.
4. **Do the work** on the real project files.
5. **Close with proof:**
   - Machine-provable → `[x]` + a concrete `proof:` (command + output, hash, path,
     test name). Never `[x]` without proof.
   - Not self-verifiable (hardware, UX, physical) → `[?]` + exact `verify:` steps
     for a human.
   - Stuck → `[!]` + `blocker:`.
   - Don't understand / missing info → `[Q]` + concrete `questions:`. Do not guess.
   - Spec is wrong / impossible / conflicts with an invariant → `[D]` + `dispute:`
     with the reason and a corrected wording. **Never fake `[x]` to satisfy a bad
     spec** — this is the anti-blind-obedience rule.
6. **Clean up & grow:** release `lock:`, bump `round`, and append ONE line to
   `## Deník` in your own voice (`Agent #<n> <model> <name>: what & why`). Do NOT
   write any `## Log` into the file — the machine log lives in a sidecar
   `CHECKLIST.md.log` written by the runner. Optionally add new items, write
   `notes:` for the next agent, and **promote** a matured check into the section's
   `Invarianty` (proven 3× in a row, or enforced by a test/CI/fixture, or physical).

Run one round at a time unless the user asks for several — and one *agent* at a time
per checklist: two rounds in flight collide on `lock:` and on the round number. After
each, briefly say what the agent audited, what it completed, and the proof.

> **If you catch yourself doing the round inline** — editing the project's files
> yourself instead of spawning an agent — stop and spawn it. Being mid-round is not
> an excuse to finish "just this one"; the audit you'd be setting up is worthless.

### Fail-fast stop check (before every round — costs nothing)

Stop the loop and hand back to the human the moment any of these holds:

- **Done** — no open items. (success)
- **Deadlock** — no actionable `[ ]` remains (everything open is `[!]`/`[Q]`/`[D]`/
  someone else's `[~]`/`[?]`). Report which items await a human.
- **Stall** — a couple of rounds with no change in item states.
- **Thrash** — the same item keeps getting reopened (ping-pong).
- **Stale question/dispute** — a `[Q]`/`[D]` has gone unanswered for more than a
  couple of rounds → escalate to the human.
- **Budget** — the user's round cap is reached.

Prefer stopping early and cheaply with a clear reason over burning rounds on
something that will not resolve itself.

## Automated runner (hands-off / CI / external agent)

For unattended multi-round runs, use `references/runner.py`. It is model-agnostic:
the only model-dependent part is a `text -> text` function, so any API, local LLM,
or CLI agent plugs in.

```bash
# odzkoušení bez modelu (human backend):
python3 references/runner.py CHECKLIST.md --rounds 1
# napojení vlastního agenta (prompt na stdin, nový soubor na stdout):
python3 references/runner.py CHECKLIST.md --rounds 20 \
  --agent cmd --cmd "muj-agent" \
  --stall 2 --max-reopens 2 --qd-patience 2
```

The runner enforces the same rules you follow by hand: it rejects any round that
produces `[x]` without `proof`, `[Q]` without `questions`, `[D]` without `dispute`,
a mutated ID, or a rewritten log — and it applies the fail-fast stop conditions
before each round. Point the user to `references/runner.py`'s header for the full
option list.

## Hard rules (always)

- `[x]` requires non-empty `proof:`. `[?]`→`verify:`, `[!]`→`blocker:`,
  `[Q]`→`questions:`, `[D]`→`dispute:`.
- Never fake completion on a flawed spec — raise `[Q]` or `[D]` instead.
- IDs are immutable. `## Deník` is append-only and its history is untouchable;
  `## Nahlášené` is human-only (you resolve into `## Vyřešeno` with a `version`).
  The machine log is a sidecar file, never a section in the checklist.
- Invariants are axioms; don't re-verify them. If one regresses, degrade it back to
  a normal item.
- One item per round (plus an audit fix). Don't skip ahead.

For quick human edits with real-time validation, use the `references/cz` CLI
(`cz sync/doctor/add/done/report/resolve/diary/split/check/next`). For CI, `runner.py --check`
lints a single file against format and conventions.

To talk back to gitea/github, use `cz issue` (via `references/provider.py`, no
dependencies): open/close/comment (with emoji) and — mainly — reference
(`#N`, `Closes #N`, permanent code permalinks). Mutating actions preview first;
`--yes` sends. Comment style (short, emoji, "where to click", no bootlicking) is
held by `compose()`. Token goes in `.env.local` (`GITHUB_TOKEN`/`GITEA_TOKEN`),
never in git. Full design: repo `docs/design/PROVIDER.md`.

See `references/EXAMPLE.md` for a filled checklist showing every state, proofs,
verify steps, invariants, notes, `[Q]`/`[D]`, the top `## Nahlášené`/`## Vyřešeno`
sections, and the `## Deník`.
