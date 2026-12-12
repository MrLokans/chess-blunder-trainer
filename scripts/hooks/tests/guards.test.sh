#!/bin/sh

set -u

root=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
hooks="$root/scripts/hooks"
fixtures="$root/scripts/hooks/tests/fixtures"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

check() {
  guard=$1
  fixture=$2
  expected_status=$3
  message=${4-}

  if "$hooks/$guard" < "$fixtures/$fixture" > "$tmp/stdout" 2> "$tmp/stderr"; then
    status=0
  else
    status=$?
  fi
  [ "$status" -eq "$expected_status" ] || {
    printf '%s: expected exit %s, got %s\n' "$fixture" "$expected_status" "$status" >&2
    exit 1
  }
  [ -z "$message" ] || grep -Fq -- "$message" "$tmp/stderr" || {
    printf '%s: missing error message\n' "$fixture" >&2
    exit 1
  }
}

check frontend_guard.sh catch-any.json 2 'Use catch (err: unknown)'
check frontend_guard.sh process-env.json 2 'Use import.meta.env'
check frontend_guard.sh ts-ignore.json 2 'Fix the type error'
check frontend_guard.sh clean.json 0
check frontend_guard.sh non-frontend.json 0

check python_guard.sh py-ty-ignore.json 2 'Fix the type error instead of suppressing it'
check python_guard.sh py-type-ignore.json 2 'Fix the type error instead of suppressing it'
check python_guard.sh py-no-type-check.json 2 'Fix the type error instead of suppressing it'
check python_guard.sh py-clean.json 0
check python_guard.sh non-python.json 0

# stop_check.sh runs make in the session's cwd and blocks only the first stop.
repo="$tmp/repo"
mkdir "$repo"
git -C "$repo" init -q
printf 'broken:\n\t@echo "type error here"; exit 1\n' > "$repo/Makefile"

stop() {
  printf '{"cwd":"%s","stop_hook_active":%s}' "$repo" "$1" \
    | sh "$hooks/stop_check.sh" broken > "$tmp/stdout" 2> "$tmp/stderr"
}

if stop false; then status=0; else status=$?; fi
[ "$status" -eq 2 ] && grep -Fq 'type error here' "$tmp/stderr" || {
  printf 'stop_check.sh: expected a blocking exit 2 with make output, got %s\n' "$status" >&2
  exit 1
}
stop true || {
  printf 'stop_check.sh: must not block again once stop_hook_active is set\n' >&2
  exit 1
}
