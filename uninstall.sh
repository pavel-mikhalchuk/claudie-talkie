#!/usr/bin/env bash
# Removes the claudie-talkie command. With --purge-model it also deletes the downloaded speech model.
# The repo folder itself is left alone: delete it yourself when you're done.
set -euo pipefail
BIN_DIR="${BIN_DIR:-$HOME/.local/bin}"
MODEL_DIR="$HOME/.cache/huggingface/hub/models--mlx-community--whisper-large-v3-turbo"

rm -f "$BIN_DIR/claudie-talkie" && echo "Removed $BIN_DIR/claudie-talkie"
rm -rf /tmp/claudie-talkie /tmp/claudie-talkie.fifo

if [ "${1:-}" = "--purge-model" ]; then
  rm -rf "$MODEL_DIR" && echo "Removed the speech model ($MODEL_DIR)"
else
  echo "The speech model (~1.6 GB) is still in $MODEL_DIR"
  echo "Run ./uninstall.sh --purge-model to delete it too."
fi
