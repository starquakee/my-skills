# Ralph File Contracts

## `prd.json`

Location: repository root.

Purpose: executable checklist and branch identity.

```json
{
  "project": "Feature Name",
  "branchName": "ralph/feature-name",
  "description": "Short summary",
  "userStories": [
    {
      "id": "US-001",
      "title": "Small story title",
      "description": "As a role, I want capability so that outcome.",
      "acceptanceCriteria": [
        "Concrete verifiable condition",
        "Typecheck passes",
        "Focused tests pass"
      ],
      "priority": 1,
      "passes": false,
      "notes": "",
      "ownedPaths": ["path/to/module/**"],
      "dependsOn": [],
      "validationCommands": ["go test ./path/to/pkg -run '^TestName$' -count=1"]
    }
  ]
}
```

Rules:

- `branchName` should usually be `ralph/[feature-name]`.
- `priority` defines execution order; dependencies must have a lower (earlier) priority number.
- `ownedPaths` (optional) lists the files/globs the story may modify; shared generated files (lockfiles, `prd.json`, `progress.txt`) are orchestrator-owned.
- `dependsOn` (recommended) lists story IDs that must pass first (`[]` for independent root stories). When omitted, a story requires **all** lower-`priority` stories to pass — so under the default rule, one quarantined story blocks the rest of the run. Declare explicit `dependsOn` to let independent stories continue past a quarantine or run in parallel worktrees (which also require disjoint `ownedPaths`).
- `validationCommands` (optional) adds story-specific shell checks alongside `scripts/ralph/validate.sh`.
- `commitFormat` (optional, root or per-story) defaults to `"{type}: {title}"`; supports `{type}`, `{title}`, `{scope}` (do NOT include story IDs like `(US-001)` in commit messages). Optional `commitType` (`feat`/`fix`/...) overrides title inference.
- `passes` is the state machine.
- `notes` is for short status only; durable learning belongs in `progress.txt`.
- `acceptanceCriteria` (in both `prd.json` and the markdown PRD) and all `scripts/ralph/` contract files (prompts, agent profiles, runner, orchestrator, `llm.sh`, `validate.sh`, `final-validation.sh`) are frozen during execution unless the user explicitly approves a change; never edit them to make a failing story pass.
- **State ownership:** Only the **Orchestrator** (the in-session agent in Native Mode, or `orchestrate.py` in Stateless Dual-Role Mode) sets `passes: true`, after deterministic validation passes and the reviewer approves. Workers never edit `prd.json`. (Legacy single-turn `--agent-command` mode lets the worker set it.)

## `scripts/ralph/` Runtime Files

- `prompts/{coder,reviewer,fixer}.md`: shared role prompts with `{{VAR}}` placeholders, used by both execution modes.
- `AGENTS.md`: repository worker contract, mandatory checks, and safety rules.
- `llm.sh <role> <prompt-file>`: user-configured single-turn LLM adapter (`role` = `coder | reviewer | fixer`). Runs in `RALPH_WORKDIR`, streams the final reply to stdout, exits nonzero on CLI/auth/quota failure. Receives `RALPH_ROLE`, `RALPH_STORY_ID`, `RALPH_ROUND`, `RALPH_WORKDIR`, `RALPH_BASE_SHA`, `RALPH_REPO_ROOT`. Give `reviewer` a read-only backend (Kimi `kimi --agent explore -p ...` or `kimi --agent-file scripts/ralph/reviewer-agent.md -p ...` — always place `--agent` / `--agent-file` before `-p`; Claude `--permission-mode plan`; Codex `--sandbox read-only`). Note `kimi -p` rejects `--plan`.
- `reviewer-agent.md` (optional): Kimi Code read-only reviewer agent profile (`tools: [Read, ReadMediaFile, Grep, Glob, Bash]`, no `Write`/`Edit`), copied from `references/reviewer-agent.md` for `kimi --agent-file scripts/ralph/reviewer-agent.md -p ...`.
- `validate.sh <STORY_ID>`: fast per-story deterministic gate (typecheck/lint + focused tests). Required for dual-role mode unless **every** story defines `validationCommands`.
- `orchestrate.py`: stateless dual-role state machine (Python 3.8+ stdlib; CLI flags in `--help`). Local runtime artifacts `.runner.lock`, `.last-*-prompt.md`, and `.last-branch` live under `<repo>/scripts/ralph/` (honoring `--repo-root`) and are git-ignored via the common git dir's `info/exclude`. Exit status is `0` only when all stories pass and `final-validation.sh` exits `0`; unfinished batches exit `1` unless `--allow-partial` is set and at least one story landed.
- `final-validation.sh`: aggregate completion gate run after every story passes.
- **Quarantine branches:** blocked story WIP is preserved on `ralph-wip/<slug>-<HHMMSS>-<hex>` (see `SKILL.md` Phase 5A for the land/quarantine flow).

## Commit Contract

- **One story = one clean commit** on the integration branch. Squash any `R1..Rn` review fixups before the story is considered landed.
- **Push after every commit** on the integration branch (`git push`, or `git push -u origin <branch>` when the branch has no upstream yet).
- Use the repository's agreed format, e.g. `feat(scope): concise summary` or `fix(scope): concise summary`, written in the repo's preferred language. Do NOT include story IDs like `(US-001)` or `US-001` in commit messages.
- Do not include AI co-author or `Generated by` trailers unless the repository explicitly asks for them.
- Workers in separate worktrees commit on their own `ralph/<story-id>-<slug>` branch without pushing; the orchestrator squashes/rebases onto `branchName` serially, commits once, and pushes.

## `progress.txt`

Location: repository root.

Purpose: durable memory between fresh subagent runs.

Suggested header:

```text
# Ralph Progress: [Feature Name]

Started: YYYY-MM-DD
Source PRD: tasks/prd-[feature].md

## Codebase Patterns

- [Durable reusable pattern.]
```

Iteration entry:

```text
## YYYY-MM-DD HH:mm TZ - US-001
- Implemented: ...
- Review: APPROVED at R2 (R1 fixed boundary check)
- Commit: <sha>
- Files changed:
  - `path/to/file`
- Validation:
  - `command` -> PASS
- **Learnings for future iterations:**
  - [Gotcha or reusable pattern.]
---
```

Rules:

- Append; do not rewrite history during normal execution.
- Record failed validation and review-round blockers honestly.
- If a story hits the review-round cap (default 3) without approval, keep `passes: false` and record the unresolved findings here.
- Promote repeated gotchas into `Codebase Patterns`.
- Only the Orchestrator writes `progress.txt` during parallel runs.
- Create this file before `scripts/ralph/ralph.sh --dry-run`; dry-run is a validator, not an initializer.

## `scripts/ralph/final-validation.sh`

Location: `scripts/ralph/final-validation.sh` in the target repository.

Purpose: executable aggregate validation for the completed story checklist.

Copy `references/final-validation-template.sh`, then replace its placeholder failure with the exact final commands from the PRD's `Validation` section. The script runs from the repository root and must exit 0 only when the integrated product passes those checks.

- **Native Subagent & Stateless Dual-Role Modes:** when every story has `passes: true`, the Orchestrator runs this script directly, logging failures to `progress.txt` and spawning bounded fixer repairs.
- **Legacy `--agent-command` Mode:** the worker emits `<promise>COMPLETE</promise>` on its own line to request this script; the runner executes it before reporting success.

Do not leave the placeholder failure in place, and do not replace real validation with a no-op such as `exit 0` or `true`.

## `archive/`

Location: repository root.

Purpose: preserve previous Ralph runs before replacing root `prd.json`.

Suggested layout:

```text
archive/YYYY-MM-DD-feature-name/
  prd.json
  progress.txt
  prd-feature-name.md
```

Archive before writing a new `prd.json` if the existing `prd.json.branchName` differs. The ralph converter does this before overwriting the file; the headless runner only warns when it detects an unarchived branch change, because by then the old `prd.json` content is already lost.

Create the directory before dry-run:

```bash
mkdir -p archive
```
