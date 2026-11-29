---
name: ralph-autonomous-development
description: "Run a complete Ralph-style autonomous coding workflow in any git repository: stress-test a plan, create a PRD and prd.json, prepare repository-local handoff files, orchestrate one-story-per-subagent loops with native subagents (harness-agnostic across Kimi Code, Claude Code, Codex, etc.) or a generic headless adapter, run bounded coder-reviewer rounds, validate, commit, and finish safely. Use when the user asks to set up, learn, create, run, or repair automated Ralph development."
---

# Ralph Autonomous Development

Use this skill to create or operate a repository-local autonomous development loop. Ralph is not a model or a specific CLI; it is a workflow:

```text
feature intent
  -> grill-me / grill-with-docs decision hardening
  -> PRD markdown (fine-grained numbered stories)
  -> prd.json story checklist
  -> scripts/ralph/AGENTS.md worker contract
  -> orchestrator spawns fresh coder subagent -> reviewer subagent (R1..Rn)
  -> orchestrator gates validation, flips prd.json, squashes one clean commit
  -> progress.txt + git history as durable memory
  -> scripts/ralph/final-validation.sh aggregate completion gate
```

## Core Principle: Harness-Agnostic Orchestration

**Do not branch the workflow on which harness (Kimi Code, Claude Code, Codex, Amp, etc.) is running.** Both execution modes share the same role prompts (`scripts/ralph/prompts/`), worker contract (`scripts/ralph/AGENTS.md`), and state files (`prd.json`, `progress.txt`).

Choose the mode by **run length**, not by vendor:

- **Long unattended runs (20+ stories, overnight) — Stateless Dual-Role Headless Mode:** `scripts/ralph/orchestrate.py` (Python 3 stdlib) runs the state machine in code, so the orchestrator has **zero context window to fill**. Every Coder, Reviewer, and Fixer turn is a fresh process invoked through one tiny user-configured adapter: `scripts/ralph/llm.sh <role> <prompt-file>`. Deterministic gates (`validate.sh`, `final-validation.sh`) and reviewer approval are enforced mechanically.
- **Supervised batches inside a session (3–10 stories) — Native Subagent Mode:** The *current* agent is the Orchestrator and uses the host harness's native subagent/task tool to spawn fresh Coder/Reviewer contexts. The Orchestrator itself is an LLM with a finite context, so keep batches bounded and resume from `prd.json` in a fresh session when context grows.

## First Decision

Identify the user's intent:

- **Learn/explain:** explain the workflow and point to the file contracts.
- **Set up in a repo:** create the Ralph files and templates.
- **Harden a plan:** use `grill-me` (or `grill-with-docs` if installed) before writing the PRD.
- **Convert an existing PRD:** use the `ralph` skill to produce `prd.json`.
- **Start from a rough idea:** use the `prd` skill first, then `ralph`.
- **Run the loop:** verify files, run the preflight check, then orchestrate fresh subagents in batches (or launch the headless runner if outside a session).
- **Repair a run:** inspect `prd.json`, `progress.txt`, recent commits, and failed validation.

Use this skill together with (core: `grill-me`, `prd`, `ralph`; others only if installed in the current environment):

- `grill-me` when the plan, scope, risk, or implementation boundaries are still fuzzy.
- `grill-with-docs` *(optional)* when installed and the repository has architecture docs, ADRs, or domain docs; otherwise run `grill-me` with those docs as context.
- `prd` when the source PRD markdown does not exist yet.
- `ralph` when converting a PRD markdown into `prd.json`.
- `write-a-skill` or `skill-creator` *(optional)* when improving this skill itself; if unavailable, edit the skill files directly and validate them.

## Repository Preflight

Before creating files or launching:

```bash
git status --short --branch
git rev-parse --is-inside-work-tree   # works in both normal repos and git worktrees (where .git is a file)
command -v jq || command -v node || command -v python3
```

Then inspect existing conventions:

```bash
find .. -name AGENTS.md -print
find . -maxdepth 3 -type f \( -name 'package.json' -o -name 'pyproject.toml' -o -name 'Cargo.toml' -o -name 'go.mod' \)
```

If the worktree is dirty, do not overwrite unrelated user changes. If an existing `prd.json` tracks another branch, archive it before starting a new run.

## Phase 0: Harden Decisions

Before writing the PRD, run a short but serious design interrogation.

Use `grill-me` when the project has mostly conversational context:

```text
Use grill-me to stress-test this plan before we write the Ralph PRD.
Ask one question at a time. Recommend an answer for each question.
Focus on scope, non-goals, validation, rollback, and hidden dependencies.
```

Use `grill-with-docs` *(if installed; otherwise feed the docs into `grill-me`)* when the repository has existing domain or architecture docs:

```text
Use grill-with-docs to challenge this plan against the repo's existing domain language, ADRs, and architecture docs.
Update decision docs only when the user approves durable conclusions.
```

The output of Phase 0 should be a compact decision set:

- accepted approach
- rejected alternatives
- non-goals
- validation gates
- risky dependencies
- rollback or stop conditions
- terms that must be used consistently
- commit style (for example `type(scope): summary (US-001)` in the repo's preferred language, without AI co-author trailers)

Do not start Ralph execution until the user has accepted these decisions or the remaining open questions are explicitly recorded in the PRD.

For a reusable grilling checklist, read `references/decision-hardening.md`.

## Phase 1: Write The PRD

If no PRD exists, invoke the `prd` skill after Phase 0. The PRD should live at:

```text
tasks/prd-[feature-name].md
```

Require these sections for autonomous work:

- `Introduction`
- `References`
- `Decisions`
- `Goals`
- `Non-Goals`
- `User Stories`
- `Functional Requirements`
- `Validation`
- `Risks` or `Open Questions`

Write PRDs for agents, not only humans:

- prefer explicit constraints over vibes
- name code paths and docs to inspect
- state what must not be done
- copy hardened decisions into `Decisions`, `Non-Goals`, `Validation`, and `Risks`
- state which tests or real validations prove completion
- split risky work into small independently passing stories (high-throughput loops rely on fine-grained, numbered milestones rather than large epics)
- declare the primary paths/modules each story owns, so independent stories can optionally run in parallel worktrees

For PRD quality rules, read `references/prd-authoring.md`.

## Phase 2: Convert PRD To prd.json

Invoke the `ralph` skill to convert the markdown PRD into root `prd.json`.

Every story must be:

- small enough for one fresh subagent context
- dependency ordered by `priority` (optionally with explicit `dependsOn` story IDs and `ownedPaths` globs for deterministic parallel scheduling)
- initialized with `passes: false`
- concrete enough to validate
- independent enough to commit after completion

Always include validation criteria such as:

```text
Typecheck passes
Focused tests pass
Browser verification passes
Real integration validation passes
```

Use the exact `prd.json` shape in `references/file-contracts.md`.

## Phase 3: Create Ralph Handoff Files

Create or update:

```text
scripts/ralph/AGENTS.md
scripts/ralph/prompts/{coder,reviewer,fixer}.md
scripts/ralph/ralph.sh
scripts/ralph/orchestrate.py
scripts/ralph/llm.sh
scripts/ralph/validate.sh
scripts/ralph/final-validation.sh
progress.txt
archive/
```

- Copy `references/prompts/{coder,reviewer,fixer}.md` to `scripts/ralph/prompts/`. These are the **single source of truth** for role prompts in both modes (`{{VAR}}` placeholders are filled by `orchestrate.py` or by the in-session orchestrator).
- Copy `references/agents-template.md` to `scripts/ralph/AGENTS.md` (the worker contract + repo safety rules).
- Copy `references/runner-template.sh` to `scripts/ralph/ralph.sh`, `references/orchestrate-template.py` to `scripts/ralph/orchestrate.py`, and `references/llm-adapter-template.sh` to `scripts/ralph/llm.sh`. Uncomment exactly one CLI backend in `llm.sh`.
- Copy `references/validate-template.sh` to `scripts/ralph/validate.sh` and configure the repo's fast per-story gate (typecheck/lint + focused tests).
- Copy `references/final-validation-template.sh` to `scripts/ralph/final-validation.sh` and replace its placeholder with the PRD's aggregate validation.
- See `references/file-contracts.md` for state files, `validationCommands`, commit format, and quarantine branches; `references/subagent-prompts.md` for in-session orchestration and parallel worktrees.

Bootstrap a new repository with this shape:

```bash
mkdir -p tasks scripts/ralph/prompts archive
SKILL_DIR="<path-to-this-skill>"
cp "$SKILL_DIR/references/prompts/"*.md scripts/ralph/prompts/
cp "$SKILL_DIR/references/agents-template.md" scripts/ralph/AGENTS.md
cp "$SKILL_DIR/references/runner-template.sh" scripts/ralph/ralph.sh
cp "$SKILL_DIR/references/orchestrate-template.py" scripts/ralph/orchestrate.py
cp "$SKILL_DIR/references/llm-adapter-template.sh" scripts/ralph/llm.sh
cp "$SKILL_DIR/references/validate-template.sh" scripts/ralph/validate.sh
cp "$SKILL_DIR/references/final-validation-template.sh" scripts/ralph/final-validation.sh
chmod +x scripts/ralph/{ralph.sh,orchestrate.py,llm.sh,validate.sh,final-validation.sh}
test -f progress.txt || {
  printf '# Ralph Progress: [Feature Name]\n\n'
  printf 'Started: %s\n' "$(date +%Y-%m-%d)"
  printf 'Source PRD: tasks/prd-[feature].md\n'
} > progress.txt
```

Make `scripts/ralph/AGENTS.md` specific to the current repo. It must tell the fresh worker:

- what source PRD and architecture docs to read
- how the orchestrator assigns a single story (or how to pick the next story in headless mode)
- to implement exactly one story
- which validation commands are mandatory
- the exact commit format and ban on AI co-author trailers
- how to report validation evidence and durable learnings
- when to emit `<promise>COMPLETE</promise>` (headless mode only)

## Phase 4: Preflight Check

Run:

```bash
scripts/ralph/ralph.sh --dry-run
```

Dry-run verifies the repository-local contract without requiring any specific CLI agent:

- root `prd.json` is valid JSON with a non-empty `branchName` and a non-empty `userStories` array (unique `id`, numeric `priority`, boolean `passes` on each story)
- root `progress.txt` exists
- `archive/` exists
- `scripts/ralph/AGENTS.md` exists
- `scripts/ralph/final-validation.sh` exists, is executable, and does **not** still contain the unconfigured template placeholder
- at least one JSON reader is available: `jq`, `node`, or `python3`
- `scripts/ralph/prompts/{coder,reviewer,fixer}.md` exist
- when `scripts/ralph/llm.sh` is configured (or `--llm-command` is passed): `python3` and `orchestrate.py` exist, `llm.sh` and `validate.sh` are executable and configured (no placeholder); if `validate.sh` is omitted, **every** story must define `validationCommands`
- an unconfigured default `scripts/ralph/llm.sh` does **not** block `--dry-run` for Native Subagent Mode (it is only required when launching headless runs)

In Native Subagent Mode, additionally confirm that the current harness has subagent/task capability available. Fix preflight failures before launching.

## Phase 5A: Long Unattended Runs (Stateless Dual-Role Headless Mode)

Once `llm.sh` and `validate.sh` are configured and dry-run passes, launch in `tmux` / `nohup`:

```bash
scripts/ralph/ralph.sh 20
# Options: --max-review-rounds 3 --max-consecutive-blocks 2 \
#          --turn-timeout 1800 --validation-timeout 600 --on-block quarantine|stop
```

For every story, `orchestrate.py` mechanically executes:

1. **Select & baseline:** Pick the highest-priority ready story (`dependsOn`, else lower `priority`), verify a clean tree, record `BASE_SHA`, and hold `scripts/ralph/.runner.lock` against concurrent runs.
2. **Coder (fresh process):** Render `prompts/coder.md` → call `llm.sh coder <file>` with a per-turn timeout. Any tampering with `validate.sh`, `final-validation.sh`, or `prd.json` is reverted from `BASE_SHA` and recorded as a blocking finding.
3. **Deterministic gate + Reviewer (fresh process):** Run `validate.sh` + any story `validationCommands` (bounded by `--validation-timeout`, default 600s), then snapshot the tree and call `llm.sh reviewer <file>`. If the reviewer mutates any file despite its read-only contract, the orchestrator restores the pre-review snapshot and treats the round as rejected. **Red validation blocks landing even if the reviewer says `APPROVED`.** Ambiguous or template-echoed verdicts (`APPROVED | CHANGES_REQUESTED`) fail closed.
4. **Bounded R1..Rn fixes:** On validation failure or `CHANGES_REQUESTED`, call `llm.sh fixer <file>` and re-run gate + review (default cap: 3 fixer rounds).
5. **Land or Quarantine:**
   - **Approved + green:** `reset --soft BASE_SHA` → stage → flip `passes: true` → append `progress.txt` (including extracted learnings) → **one clean commit** with no AI trailers.
   - **Still blocked:** keep `passes: false`, preserve WIP on `ralph-wip/<slug>-<time>-<hex>` (no empty branch is created when there are zero changes), hard-reset the integration branch to `BASE_SHA`, and log the blocker in `progress.txt`. Each story is attempted at most once per run; a new run retries remaining stories.
   - **Dependency rule:** continuing to later stories after a quarantine requires those stories to declare explicit `dependsOn` (e.g. `[]` for independent root stories). Without `dependsOn`, the default priority rule treats all later stories as dependent and stops the run. Stops after `--max-consecutive-blocks` (default 2) consecutive quarantines, or immediately on CLI/auth errors.
6. **Finish:** When all stories pass, run `scripts/ralph/final-validation.sh` (with bounded fixer repair turns on failure).

## Phase 5B: Supervised Batches (Native Subagent Mode)

Run in small supervised batches (for example 3 stories, then 10). For each story, the **Orchestrator** (the current agent) executes the same loop using `scripts/ralph/prompts/{coder,reviewer,fixer}.md` and the host's native subagent tool:

1. **Select & baseline:** Pick the next ready story, verify a clean tree, and record `BASE_SHA="$(git rev-parse HEAD)"`.
2. **Code:** Spawn a fresh coder subagent with the rendered `coder.md` prompt, exact `story.id`, `BASE_SHA`, and working directory. The worker implements only that story and runs focused checks without pushing.
3. **Review (bounded R1..Rn):** Run the story's deterministic validation yourself, then spawn a fresh read-only **reviewer subagent** with `reviewer.md`. On blocking findings, spawn a fixer subagent with `fixer.md` (default cap: 3 fixer rounds). If still blocked, keep `passes: false`, restore/quarantine the changes, record the blocker in `progress.txt`, and stop or continue per user preference.
4. **Gate & Commit:** Only after validation passes and the reviewer approves: fold onto `BASE_SHA`, stage the approved story diff, flip `passes: true`, append `progress.txt`, and create **one clean commit**. Push only after squash, if auto-push is enabled.

**Orchestrator context hygiene:** Query only the next pending story with `jq`, read only `Codebase Patterns` + the tail of `progress.txt`, and inspect only tails of failing logs. Finish the current story cleanly before resuming in a fresh session when context grows.

### Optional: Parallel Worktree Mode

Only when the user asks for parallel execution (and the harness's parallel-agent mode is enabled):

- Group ready stories whose dependencies pass and whose `ownedPaths` are disjoint (excluding shared files like lockfiles, `prd.json`, `progress.txt`).
- Add `.ralph-worktrees/` to `.git/info/exclude`, then create one `git worktree` per worker on branch `ralph/<story-id>-<short-slug>`. Instruct workers to run all commands inside that worktree and never `git checkout`/`git switch`.
- Run coder + reviewer subagents inside each worktree. Workers **must not** edit `prd.json` or `progress.txt`.
- The Orchestrator integrates branches **serially** (`git merge --squash`): run validation on the integrated tree, commit once, flip `passes: true`, append `progress.txt`, then remove the worktree and delete the merged branch with `git branch -D` (squash merges do not satisfy `git branch -d`).

### Legacy Fallback: Single-Turn Headless Mode

`scripts/ralph/ralph.sh --agent-command scripts/ralph/adapter.sh N` remains available for minimal environments without `python3`. It runs one agent turn per iteration without an independent reviewer; prefer Phase 5A for unattended quality gates.

## Phase 6: Supervise

Between batches, inspect:

```bash
git log --oneline --decorate -20
git status --short --branch
jq '.userStories[] | select(.passes == false) | {id,title,priority}' prd.json
tail -120 progress.txt
```

Stop and repair if you see:

- the same story hitting the review-round cap repeatedly
- broad unrelated refactors
- stories marked passing without validation + review evidence
- skipped browser/real integration validation
- old forbidden behavior being reintroduced
- one story growing beyond one fresh subagent context
- multi-commit `R1..Rn` noise left unsquashed on the integration branch

Common repair actions:

- split a story into smaller stories
- add a residue/audit story for forbidden behavior
- strengthen `scripts/ralph/AGENTS.md` or the reviewer checklist
- add exact validation commands to acceptance criteria
- update `progress.txt` with durable gotchas

## Phase 7: Finish

When all stories pass:

```bash
jq -e 'all(.userStories[]; .passes == true)' prd.json
scripts/ralph/final-validation.sh
```

The run is complete only when every story passes **and** `scripts/ralph/final-validation.sh` exits 0 on the integrated branch. Always run it manually before merging, opening an MR/PR, tagging a release, or archiving the run.

In headless mode, `<promise>COMPLETE</promise>` on its own line merely requests the runner to execute `final-validation.sh`; the token alone never proves completion.

## Safety Rules

- Do not run Ralph against a dirty worktree unless the user explicitly accepts the risk.
- Do not spawn subagents unless the user asked for autonomous/subagent execution; do not enable parallel worktrees without user opt-in.
- Keep permission/sandbox choices in the host session (native mode) or in the reviewed adapter (headless mode); never bypass approvals outside an externally sandboxed environment.
- Do not let `prd.json` replace the markdown PRD; `prd.json` is only the executable checklist.
- Do not mark `passes: true` without validation and review evidence.
- Never weaken/delete existing tests, loosen assertions, or edit `scripts/ralph/final-validation.sh` / acceptance criteria mid-run to get green; if the spec itself is wrong, stop and ask the user.
- Do not make a story depend on a later story.
- Do not hide failures in `notes`; leave the story failing and record the blocker in `progress.txt`.
- Do not let parallel workers edit shared state files (`prd.json`, `progress.txt`); only the Orchestrator mutates them.
- Do not push secrets, temp homes, logs, or generated credentials from validation runs.
- Prefer narrow, deterministic checks over broad "works correctly" criteria.
