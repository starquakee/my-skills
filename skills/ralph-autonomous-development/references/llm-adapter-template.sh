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
#
# Configure exactly ONE backend below, then `chmod +x scripts/ralph/llm.sh`.

set -euo pipefail

ROLE="${1:-coder}"
PROMPT_FILE="${2:?usage: llm.sh <role> <prompt-file>}"

echo "Error: scripts/ralph/llm.sh has not been configured yet." >&2
echo "Edit scripts/ralph/llm.sh and uncomment one CLI backend below." >&2
exit 2

# --- Option A: Kimi Code CLI (-p applies auto permission policy; static deny rules still apply) ---
# exec kimi -p "$(cat "$PROMPT_FILE")"

# --- Option B: Claude Code CLI ---
# exec claude --permission-mode acceptEdits --print < "$PROMPT_FILE"

# --- Option C: Codex CLI (top-level flags must precede `exec`) ---
# exec codex --sandbox workspace-write --ask-for-approval never exec - < "$PROMPT_FILE"

# --- Option D: Route roles to different models/tools (e.g. stronger or read-only reviewer) ---
# Tip: give reviewer a read-only backend where your CLI supports one. Even if it
# edits files, orchestrate.py snapshots the tree and restores any reviewer mutations.
# if [[ "$ROLE" == "reviewer" ]]; then
#   exec codex --sandbox read-only --ask-for-approval never exec - < "$PROMPT_FILE"
# else
#   exec kimi -p "$(cat "$PROMPT_FILE")"
# fi
