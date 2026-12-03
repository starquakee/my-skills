# Native Subagent Prompts & Orchestration

Both execution modes use the **same canonical prompt templates** in the target repository:

```text
scripts/ralph/prompts/coder.md
scripts/ralph/prompts/reviewer.md
scripts/ralph/prompts/fixer.md
```

- **Stateless Dual-Role Headless Mode:** `scripts/ralph/orchestrate.py` fills the `{{VAR}}` placeholders automatically and invokes `scripts/ralph/llm.sh <role> <prompt-file>`.
- **Native Subagent Mode (in-session):** the current agent (Orchestrator) reads the same files, substitutes the placeholders below, and passes the rendered text to its harness's native subagent/task tool. Do not shell out to another CLI.

## Template Placeholders

| Placeholder | Value |
|---|---|
| `{{STORY_ID}}`, `{{STORY_TITLE}}`, `{{DESCRIPTION}}` | From the selected `prd.json` story |
| `{{WORKDIR}}` | Absolute repo root (or absolute worktree path in parallel mode) |
| `{{BASE_SHA}}` | `git rev-parse HEAD` recorded before the coder starts |
| `{{PRD_PATH}}` | `Source PRD:` from `progress.txt` (or `tasks/prd-<feature>.md`) |
| `{{ACCEPTANCE_CRITERIA}}` | Bulleted list from `story.acceptanceCriteria` |
| `{{OWNED_PATHS}}` | Backticked `story.ownedPaths` globs, or `(not restricted; stay within story scope)` |
| `{{VALIDATION_COMMANDS}}` | `scripts/ralph/validate.sh <ID>` plus any `story.validationCommands` |
| `{{ROUND}}` | Review round (1..N+1) or fixer round (1..N) |
| `{{BLOCKING_FINDINGS}}` | Reviewer blocking findings + any deterministic validation failures |
| `{{VALIDATION_RESULT}}` | Exact commands, exit codes, and tail of failing output |

Add concrete `Known related files` you already located to the coder prompt so the fresh worker does not waste turns rediscovering the repo.

## 1. Orchestrator Context Hygiene (Critical in Native Mode)

Unlike `orchestrate.py`, an in-session Orchestrator is an LLM with a finite context window. Across 10–50 stories, reading full files and logs will exhaust it:

- Query only the next story:
  ```bash
  jq -c '[.userStories[] | select(.passes == false)] | sort_by(.priority) | .[0]' prd.json
  ```
- Read only `Codebase Patterns` and `tail -n 40 progress.txt`, never the whole history.
- Run builds/tests with output redirected to a temp file; inspect exit codes and `tail -n 30` on failure.
- Extract only blocking findings from reviewer replies; never paste full transcripts forward.
- For 20+ story unattended runs, switch to `scripts/ralph/ralph.sh N` (stateless Python orchestrator) instead of holding a chat session open.

## 2. Story Loop (Native Mode)

1. Verify `git status --short` is clean and record `BASE_SHA="$(git rev-parse HEAD)"`.
2. Spawn a fresh **coder** subagent with rendered `coder.md`.
3. Run the deterministic validation commands yourself. Restore `prd.json`, `progress.txt`, the markdown PRD, or any `scripts/ralph/` contract file from `BASE_SHA` if the worker touched them (including newly staged files that were untracked at `BASE_SHA`).
4. Spawn a fresh read-only **reviewer** subagent with rendered `reviewer.md`. Red validation blocks landing even if the reviewer says `APPROVED`.
5. On blocking findings, spawn a **fixer** subagent with rendered `fixer.md` (or resume the coder if supported) and re-run validation + review. An explicit `Status: BLOCKED` handoff from coder/fixer stops the story early. Default cap: **3 fixer rounds**. On cap exhaustion, keep `passes: false`, move WIP to `ralph-wip/<story-id>`, reset the integration tree to `BASE_SHA`, and log the blocker in `progress.txt`.

## 3. Clean Commit & State Transition (Orchestrator Only)

Once approved and green, land exactly one clean commit:

```bash
git reset --soft "$BASE_SHA"  # fold any R1..Rn commits back to baseline
git reset                     # unstage everything, keep working tree intact
git add -A -- <story files>   # stage the reviewed story diff (never silently drop needed files)
```

- Inspect `git diff --cached --name-only`: if out-of-scope files remain, send them back for cleanup before committing rather than silently dropping part of an interdependent change.
- Set `<STORY_ID>.passes = true` in `prd.json`, append `progress.txt` (summary, review round, validation commands, learnings), stage tracked state files, commit, and push:
  ```text
  feat(scope): concise summary
  ```
  Use the repo's primary language. Do NOT include story IDs like `(US-001)` or AI co-author trailers. Immediately run `git push` (or `git push -u origin <branch>` if no upstream is set yet) after every commit.

## 4. Optional Parallel Worktree Mode

Use only when the user opts into parallelism and the harness allows concurrent subagents (or run separate `orchestrate.py` processes per worktree with `--repo-root`).

1. **Keep the main tree clean** (always write to the **common** git dir — in linked worktrees `.git` is a pointer file and per-worktree `info/exclude` is ignored by git):
   ```bash
   COMMON_DIR="$(git rev-parse --git-common-dir)"
   grep -qxF '.ralph-worktrees/' "$COMMON_DIR/info/exclude" 2>/dev/null || echo '.ralph-worktrees/' >> "$COMMON_DIR/info/exclude"
   git worktree add -b "ralph/<story-id>-<slug>" ".ralph-worktrees/<story-id>" <integration-branch>
   ```
2. **Select non-conflicting stories:** dependencies (`dependsOn`, else all lower `priority`) already pass, and `ownedPaths` do not overlap any in-flight story or shared generated files (lockfiles, `prd.json`, `progress.txt`).
3. **Isolate workers:** pass the **absolute worktree path** as `{{WORKDIR}}` and forbid `git checkout`/`git switch`. Workers treat `prd.json` and `progress.txt` inside their worktree as read-only.
4. **Integrate serially** from a clean integration tree:
   ```bash
   git merge --squash "ralph/<story-id>-<slug>"
   ```
   - **On conflict:** `git reset --hard HEAD` safely aborts a failed squash merge (only because the integration tree was clean beforehand). Rebase the worktree branch onto latest integration HEAD, resolve conflicts, re-validate, and retry.
   - **On clean merge:** run validation on the integrated tree, flip `passes: true`, append `progress.txt`, commit once (without story IDs), and push to remote immediately.
5. **Clean up after landing:** squash merges do not record a merge parent, so use `-D` only after the squash commit landed and passed validation:
   ```bash
   git worktree remove ".ralph-worktrees/<story-id>"
   git branch -D "ralph/<story-id>-<slug>"
   ```
