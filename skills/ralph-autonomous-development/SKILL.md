---
name: ralph-autonomous-development
description: "Run a complete Ralph-style autonomous coding workflow in any git repository: stress-test a plan, create a PRD and prd.json, prepare repository-local handoff files, orchestrate one-story-per-subagent loops with native subagents (harness-agnostic across Kimi Code, Claude Code, Codex, etc.) or a stateless dual-role runner via a single llm.sh adapter, run bounded coder-reviewer rounds, validate, commit, and finish safely. Use when the user asks to set up, learn, create, run, or repair automated Ralph development."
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
  -> orchestrator gates validation, flips prd.json, squashes one clean commit, and pushes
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

- **Learn/explain:** explain the workflow and point to `references/file-contracts.md`.
- **Start from a rough idea:** harden with `grill-me` (Phase 0), write the PRD with `prd` (Phase 1), convert with `ralph` (Phase 2).
- **Harden or convert an existing plan/PRD:** use `grill-me` (`grill-with-docs` if installed, for doc-heavy repos) and/or `ralph`.
- **Set up in a repo:** create the Ralph files and templates (Phase 3).
- **Run the loop:** run `--dry-run` (Phase 4), then launch headless (Phase 5A) or in-session subagents (Phase 5B).
- **Repair a run:** inspect `prd.json`, `progress.txt`, recent commits, and failed validation (Phase 6).

When improving this skill itself, use `write-a-skill` or `skill-creator` if installed; otherwise edit the files directly and validate them.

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

Before writing the PRD, run a short but serious design interrogation (checklist and prompts in `references/decision-hardening.md`):

- **Mostly conversational context:** use `grill-me` (one question at a time, with a recommended answer; cover scope, non-goals, validation, rollback, hidden dependencies).
- **Existing architecture docs / ADRs:** use `grill-with-docs` if installed; otherwise feed those docs into `grill-me`. Update decision docs only when the user approves durable conclusions.

The output of Phase 0 should be a compact decision set:

- accepted approach
- rejected alternatives
- non-goals
- validation gates
- risky dependencies
- rollback or stop conditions
- terms that must be used consistently
- commit style (for example `type(scope): summary` in the repo's preferred language, without story IDs like `(US-001)` or AI co-author trailers; push to remote after every commit)

Do not start Ralph execution until the user has accepted these decisions or the remaining open questions are explicitly recorded in the PRD.

## Phase 1: Write The PRD

If no PRD exists, invoke the `prd` skill after Phase 0. The PRD should live at:

```text
tasks/prd-[feature-name].md
```

The `prd` skill's default template omits `References`, `Decisions`, `Validation`, and `Risks` and may use stale browser-skill names; explicitly require the sections below and repo-appropriate validation wording when invoking it.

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

Invoke the `ralph` skill to convert the markdown PRD into root `prd.json`. The converter emits core fields (including `dependsOn`) but does not emit `ownedPaths`, `validationCommands`, or `commitFormat`/`scope`; copy those from each story's PRD `Owned Paths` and validation contract after conversion.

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
- Copy `references/runner-template.sh` to `scripts/ralph/ralph.sh`, `references/orchestrate-template.py` to `scripts/ralph/orchestrate.py`, and `references/llm-adapter-template.sh` to `scripts/ralph/llm.sh`. Uncomment exactly one CLI backend in `llm.sh`, and give `reviewer` a read-only backend (for Kimi, put `--agent explore` or `--agent-file scripts/ralph/reviewer-agent.md` **before** `-p`, because `kimi -p` consumes the next token as the prompt and rejects `--plan`).
- Copy `references/validate-template.sh` to `scripts/ralph/validate.sh` and configure the repo's fast per-story gate (typecheck/lint + focused tests).
- Copy `references/final-validation-template.sh` to `scripts/ralph/final-validation.sh` and replace its placeholder with the PRD's aggregate validation.
- **Frozen during execution:** `prd.json`, `progress.txt`, the source PRD markdown, and all `scripts/ralph/` contract files (prompts, agent profiles, runner, orchestrator, `llm.sh`, `validate.sh`, `final-validation.sh`) are restored to the story baseline if a worker modifies them — including files untracked at baseline. Put shared fast checks in `validate.sh` up front, and add story-specific shell checks via `validationCommands` on each story.
- See `references/file-contracts.md` for state files, `validationCommands`, commit format, exit codes, and quarantine branches; `references/subagent-prompts.md` for in-session orchestration and parallel worktrees.

Bootstrap a new repository with this shape:

```bash
mkdir -p tasks scripts/ralph/prompts archive
SKILL_DIR="<path-to-this-skill>"
cp "$SKILL_DIR/references/prompts/"*.md scripts/ralph/prompts/
cp "$SKILL_DIR/references/agents-template.md" scripts/ralph/AGENTS.md
cp "$SKILL_DIR/references/runner-template.sh" scripts/ralph/ralph.sh
cp "$SKILL_DIR/references/orchestrate-template.py" scripts/ralph/orchestrate.py
cp "$SKILL_DIR/references/llm-adapter-template.sh" scripts/ralph/llm.sh
cp "$SKILL_DIR/references/reviewer-agent.md" scripts/ralph/reviewer-agent.md  # optional: Kimi read-only reviewer (--agent-file)
cp "$SKILL_DIR/references/validate-template.sh" scripts/ralph/validate.sh
cp "$SKILL_DIR/references/final-validation-template.sh" scripts/ralph/final-validation.sh
chmod +x scripts/ralph/{ralph.sh,orchestrate.py,llm.sh,validate.sh,final-validation.sh}
test -f progress.txt || {
  printf '# Ralph Progress: [Feature Name]\n\n'
  printf 'Started: %s\n' "$(date +%Y-%m-%d)"
  printf 'Source PRD: tasks/prd-[feature].md\n'
} > progress.txt
```

Customize `scripts/ralph/AGENTS.md` for the current repo: fill in the source PRD path, architecture docs, repo-specific validation commands, safety boundaries, and commit convention. (Role rules and the worker handoff block live in `scripts/ralph/prompts/*.md`.)

## Phase 4: Preflight Check

Run:

```bash
scripts/ralph/ralph.sh --dry-run
```

Dry-run validates the repository-local contract:

- **Common:** valid `prd.json` (non-empty `branchName` and `userStories`, unique IDs, numeric `priority`, boolean `passes`), `progress.txt`, `archive/`, `AGENTS.md`, `prompts/{coder,reviewer,fixer}.md`, a JSON reader (`jq`/`node`/`python3`), and an executable, configured `final-validation.sh` (no placeholder).
- **When `llm.sh` is configured (or `--llm-command` is passed):** additionally checks `python3`, `orchestrate.py`, and `validate.sh` (or `validationCommands` on **every** story if `validate.sh` is omitted). An unconfigured default `llm.sh` does not block dry-run for Native Subagent Mode, but is required to launch headless runs.

In Native Subagent Mode, also confirm the current harness has subagent/task capability. Fix preflight failures before launching.

## Phase 5A: Long Unattended Runs (Stateless Dual-Role Headless Mode)

Once `llm.sh` and `validate.sh` are configured and dry-run passes, launch in `tmux` / `nohup`:

```bash
scripts/ralph/ralph.sh 20
# Options: --max-review-rounds 3 --max-consecutive-blocks 2 \
#          --turn-timeout 1800 --validation-timeout 600 --on-block quarantine|stop \
#          --allow-partial --no-push
```

For every story, `orchestrate.py` mechanically executes:

1. **Select & baseline:** Pick the highest-priority ready story (`dependsOn`, else lower `priority`), verify a clean tree (uncommitted `prd.json`/`progress.txt` are allowed for first-run bootstrap and committed when the first story lands), record `BASE_SHA`, snapshot all protected contract files, and hold `scripts/ralph/.runner.lock` against concurrent runs.
2. **Coder (fresh process):** Render `prompts/coder.md` → call `llm.sh coder <file>` with a per-turn timeout. Any tampering with `prd.json`, `progress.txt`, the PRD markdown, or `scripts/ralph/` contract files (working tree, index, or commits) is reverted to the story baseline — including files untracked at baseline — and recorded as a blocking finding. An explicit `Status: BLOCKED` handoff quarantines the story immediately.
3. **Deterministic gate + Reviewer (fresh process):** Run `validate.sh` + any story `validationCommands` (bounded by `--validation-timeout`, default 600s), then snapshot the tree and call `llm.sh reviewer <file>`. If the reviewer mutates any file despite its read-only contract, the orchestrator restores the pre-review snapshot and treats the round as rejected. **Red validation blocks landing even if the reviewer says `APPROVED`.** Ambiguous or template-echoed verdicts (`APPROVED | CHANGES_REQUESTED`) fail closed.
4. **Bounded R1..Rn fixes:** On validation failure or `CHANGES_REQUESTED`, call `llm.sh fixer <file>` and re-run gate + review (default cap: 3 fixer rounds). Fixer learnings are merged into `progress.txt`; `Status: BLOCKED` stops the story early.
5. **Land or Quarantine:**
   - **Approved + green:** `reset --soft BASE_SHA` → stage → flip `passes: true` → append `progress.txt` (including extracted learnings) → **one clean commit** (no story IDs like `(US-001)`, no AI trailers) → `git push` (setting upstream with `-u` if needed; pass `--no-push` only for local-only repos).
   - **Still blocked:** keep `passes: false`, preserve WIP on `ralph-wip/<slug>-<time>-<hex>` (no empty branch is created when there are zero changes), hard-reset the integration branch to `BASE_SHA`, and log the blocker in `progress.txt`. Each story is attempted at most once per run; a new run retries remaining stories.
   - **Dependency rule:** continuing to later stories after a quarantine requires those stories to declare explicit `dependsOn` (e.g. `[]` for independent root stories). Without `dependsOn`, the default priority rule treats all later stories as dependent and stops the run. Stops after `--max-consecutive-blocks` (default 2) consecutive quarantines, or immediately on CLI/auth errors.
   - **Exit status:** exits `0` only when every story passes and `final-validation.sh` exits `0`. If stories remain unfinished, exits `1` unless `--allow-partial` is passed and at least one story landed.
6. **Finish:** When all stories pass, run `scripts/ralph/final-validation.sh` (with bounded fixer + independent reviewer repair turns on failure).

## Phase 5B: Supervised Batches (Native Subagent Mode)

Run in small supervised batches (for example 3 stories, then 10). For each story, the **Orchestrator** (the current agent) executes the same loop using `scripts/ralph/prompts/{coder,reviewer,fixer}.md` and the host's native subagent tool:

1. **Select & baseline:** Pick the next ready story, verify a clean tree, and record `BASE_SHA="$(git rev-parse HEAD)"`.
2. **Code:** Spawn a fresh coder subagent with the rendered `coder.md` prompt, exact `story.id`, `BASE_SHA`, and working directory. The worker implements only that story and runs focused checks without pushing (the orchestrator commits and pushes after review and squash).
3. **Review (bounded R1..Rn):** Restore `prd.json`, `progress.txt`, the PRD markdown, or any `scripts/ralph/` contract file from `BASE_SHA` if the worker touched them, then run the story's deterministic validation yourself and spawn a fresh read-only **reviewer subagent** with `reviewer.md`. On blocking findings (or an explicit `Status: BLOCKED` handoff), spawn a fixer subagent with `fixer.md` (default cap: 3 fixer rounds). If still blocked, keep `passes: false`, restore/quarantine the changes, record the blocker in `progress.txt`, and stop or continue per user preference.
4. **Gate, Commit & Push:** Only after validation passes and the reviewer approves: fold onto `BASE_SHA`, stage the approved story diff, flip `passes: true`, append `progress.txt`, create **one clean commit** (without story IDs like `(US-001)`), and immediately run `git push` (using `git push -u origin <branch>` if no upstream is configured yet).

**Orchestrator context hygiene:** Query only the next pending story with `jq`, read only `Codebase Patterns` + the tail of `progress.txt`, and inspect only tails of failing logs. Finish the current story cleanly before resuming in a fresh session when context grows.

### Optional: Parallel Worktree Mode

Only when the user asks for parallel execution (and the harness's parallel-agent mode is enabled):

- Group ready stories whose dependencies pass and whose `ownedPaths` are disjoint (excluding shared files like lockfiles, `prd.json`, `progress.txt`).
- Add `.ralph-worktrees/` to `"$(git rev-parse --git-common-dir)/info/exclude"`, then create one `git worktree` per worker on branch `ralph/<story-id>-<short-slug>` (full commands in `references/subagent-prompts.md`). Workers run all commands inside that worktree, never `git checkout`/`git switch`, and never edit `prd.json` or `progress.txt`.
- Run coder + reviewer subagents inside each worktree.
- The Orchestrator integrates branches **serially** (`git merge --squash`): run validation on the integrated tree, flip `passes: true`, append `progress.txt`, commit once (without story IDs), push to remote immediately, then remove the worktree and delete the merged branch with `git branch -D` (squash merges do not satisfy `git branch -d`).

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

In legacy `--agent-command` mode, `<promise>COMPLETE</promise>` on its own line merely requests `final-validation.sh`; in dual-role mode `orchestrate.py` runs the gate directly. Neither accepts completion without the script exiting 0.

## Safety Rules

- Do not run Ralph against a dirty worktree unless the user explicitly accepts the risk.
- Do not spawn subagents unless the user asked for autonomous/subagent execution; do not enable parallel worktrees without user opt-in.
- Keep permission/sandbox choices in the host session (native mode) or in the reviewed adapter (headless mode); never bypass approvals outside an externally sandboxed environment.
- Do not let `prd.json` replace the markdown PRD; `prd.json` is only the executable checklist.
- Do not mark `passes: true` without validation and review evidence.
- Never weaken/delete existing tests, loosen assertions, or edit acceptance criteria (in `prd.json` or the markdown PRD) or any `scripts/ralph/` contract file mid-run to get green; if the spec itself is wrong, stop and ask the user.
- Respect repo-level `AGENTS.md` approval gates (such as pre-commit confirmation or read-only production rules) before enabling autonomous commits; record any required override explicitly in Phase 0 decisions.
- Do not make a story depend on a later story.
- Do not hide failures in `notes`; leave the story failing and record the blocker in `progress.txt`.
- Do not let parallel workers edit shared state files (`prd.json`, `progress.txt`); only the Orchestrator mutates them.
- Do not push secrets, temp homes, logs, or generated credentials from validation runs.
- Prefer narrow, deterministic checks over broad "works correctly" criteria.
