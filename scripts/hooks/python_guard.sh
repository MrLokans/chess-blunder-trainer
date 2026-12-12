#!/bin/sh
# Mirrors the `make lint/be` suppression ban at edit time, so an agent fixes the
# types instead of finding out at commit.

input=$(cat)
file_path=$(printf '%s' "$input" | jq -r '.tool_input.file_path // empty')

case "$file_path" in
  *.py)
    content=$(printf '%s' "$input" | jq -r '.tool_input.content // .tool_input.new_string // empty')
    if printf '%s\n' "$content" | grep -qE '(type|ty):[[:space:]]*ignore|no_type_check'; then
      printf '%s\n' 'Fix the type error instead of suppressing it (type: ignore, ty: ignore and no_type_check are banned). See docs/development/type-checking.md.' >&2
      exit 2
    fi
    ;;
esac
