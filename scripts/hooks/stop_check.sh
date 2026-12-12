#!/bin/sh
# Claude Code Stop hook: runs the given make targets in the checkout Claude is
# working in (the session's cwd, which may be a worktree entered mid-session) and
# blocks the stop once on failure. The second attempt passes (`stop_hook_active`),
# so errors in work nobody asked about are reported, not looped on.
# Usage: stop_check.sh TARGET...

input=$(cat)
if [ "$(printf '%s' "$input" | jq -r '.stop_hook_active // false')" = true ]; then
  exit 0
fi
cwd=$(printf '%s' "$input" | jq -r '.cwd // empty')
root=$(git -C "${cwd:-$CLAUDE_PROJECT_DIR}" rev-parse --show-toplevel) || exit 0
cd "$root" && make -s -k "$@" 1>&2 || exit 2
