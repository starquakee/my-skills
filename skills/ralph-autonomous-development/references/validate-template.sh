#!/usr/bin/env bash
# Fast per-story deterministic validation gate.
# Called by the orchestrator as: scripts/ralph/validate.sh <STORY_ID>
# Runs from the repository root (or story worktree) and must exit 0 only when
# typecheck/build/lint and focused tests for this story pass.

set -euo pipefail

STORY_ID="${1:-unknown}"

echo "Error: per-story validation has not been configured." >&2
echo "Edit scripts/ralph/validate.sh with the repo's fast gate (typecheck + focused tests)." >&2
exit 2

# Examples (replace with the repo's commands; respect the repo's test safety rules):
# npm run typecheck
# npm test -- --bail
#
# Go example (run focused tests only, per repo rules):
# go build ./...
# go test ./path/to/touched/pkg -run '^TestFocused$' -count=1
