#!/usr/bin/env bash
# Single-LLM-turn adapter for the stateless Ralph orchestrator.
#
# Contract:
#   scripts/ralph/llm.sh <role> <prompt-file>
#     <role>:        coder | reviewer | fixer
#     <prompt-file>: absolute path to the rendered markdown prompt
#
# Environment provided by the orchestrator:
#   RALPH_ROLE, RALPH_STORY_ID, RALPH_ROUND, RALPH_WORKDIR, RALPH_BASE_SHA, RALPH_REPO_ROOT
#
# Requirements:
#   - Run ONE non-interactive agent turn in the current working directory ($RALPH_WORKDIR).
#   - Print the agent's final reply to stdout (orchestrator parses Verdict / Status from it).
#   - Exit nonzero on CLI/auth/quota failure so the orchestrator stops instead of hallucinating progress.
#   - Keep sandbox/approval flags bounded; never use bypass-approvals flags outside a disposable container/VM.
#   - Give the reviewer a read-only toolset/sandbox whenever the CLI supports it. Git snapshots can
#     restore repo files, but cannot undo pushes, network writes, or edits outside the repository.
#
# Configure exactly ONE backend below, then `chmod +x scripts/ralph/llm.sh`.

set -euo pipefail

ROLE="${1:-coder}"
PROMPT_FILE="${2:?usage: llm.sh <role> <prompt-file>}"

echo "Error: scripts/ralph/llm.sh has not been configured yet." >&2
echo "Edit scripts/ralph/llm.sh and uncomment one CLI backend below." >&2
exit 2

# --- Option A: Kimi Code CLI ---
# NOTE: `kimi -p` runs with `auto` permissions, REJECTS `--plan` / `--auto` / `--yolo`,
# and parses `--agent` / `--agent-file` BEFORE `-p` (placing them after `-p` treats the
# argument as an unknown subcommand).
# For a read-only reviewer, either use the built-in read-only `explore` agent:
#   if [[ "$ROLE" == "reviewer" ]]; then
#     exec kimi --agent explore -p "$(cat "$PROMPT_FILE")"
#   fi
#   exec kimi -p "$(cat "$PROMPT_FILE")"
# Or copy references/reviewer-agent.md to scripts/ralph/reviewer-agent.md for an explicit
# read-only tool allowlist (Read/Grep/Glob/Bash, no Write/Edit):
#   if [[ "$ROLE" == "reviewer" ]]; then
#     exec kimi --agent-file scripts/ralph/reviewer-agent.md -p "$(cat "$PROMPT_FILE")"
#   fi
#   exec kimi -p "$(cat "$PROMPT_FILE")"

# --- Option B: Claude Code CLI ---
# Give the reviewer read-only tools (keeps Bash for `git diff` / `git status`):
# if [[ "$ROLE" == "reviewer" ]]; then
#   exec claude --permission-mode plan --disallowedTools "Edit,Write,NotebookEdit" --print < "$PROMPT_FILE"
# fi
# exec claude --permission-mode acceptEdits --print < "$PROMPT_FILE"

# --- Option C: Codex CLI (top-level flags must precede `exec`) ---
# if [[ "$ROLE" == "reviewer" ]]; then
#   exec codex --sandbox read-only --ask-for-approval never exec - < "$PROMPT_FILE"
# fi
# exec codex --sandbox workspace-write --ask-for-approval never exec - < "$PROMPT_FILE"

# --- Option D: Route roles across CLIs (e.g. Kimi coder + Codex read-only reviewer) ---
# if [[ "$ROLE" == "reviewer" ]]; then
#   exec codex --sandbox read-only --ask-for-approval never exec - < "$PROMPT_FILE"
# fi
# exec kimi -p "$(cat "$PROMPT_FILE")"
