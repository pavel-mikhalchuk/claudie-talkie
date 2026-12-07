#!/usr/bin/env bash
# Self-test without a microphone: macOS `say` speaks test phrases into WAV files, and the listener
# must turn each one into the expected message.
set -euo pipefail
ROOT="$(cd -P "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

pass=0; fail=0
check() { # name, phrase for `say`, expected output ("" = nothing sent)
  say -o "$tmp/$1.wav" --data-format=LEI16@16000 "$2"
  got="$(cd "$ROOT/listener" && .venv/bin/python listen.py --wav "$tmp/$1.wav" --dry-run --quiet 2>/dev/null \
         | sed -n 's/^>>> //p' | paste -sd'|' -)"
  if [ "$got" = "$3" ]; then
    echo "  ok    $1: ${got:-(nothing sent)}"; pass=$((pass + 1))
  else
    echo "  FAIL  $1: expected '${3:-(nothing)}', got '${got:-(nothing)}'"; fail=$((fail + 1))
  fi
}

echo "Self-test (no mic needed):"
check code-word "List the files in this folder, over." "List the files in this folder"
check pause     "What is the weather like in Prague today?" "What is the weather like in Prague today?"
check thinking  "Please refactor the server [[slnc 1000]] so that it buffers messages while Claude is busy." \
                "Please refactor the server so that it buffers messages while Claude is busy."
check silence   "[[slnc 3000]]" ""
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
