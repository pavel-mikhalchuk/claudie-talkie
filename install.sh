#!/usr/bin/env bash
# claudie-talkie installer: checks the basics, installs dependencies, downloads the speech model,
# runs a self-test and puts the `claudie-talkie` command on your PATH.
set -euo pipefail
ROOT="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODEL="mlx-community/whisper-large-v3-turbo"
BIN_DIR="${BIN_DIR:-$HOME/.local/bin}"

say_step() { printf '\n\033[1m==> %s\033[0m\n' "$1"; }
die() { printf '\033[31m%s\033[0m\n' "$1" >&2; exit 1; }

say_step "Checking your Mac"
[ "$(uname -s)" = "Darwin" ] || die "claudie-talkie runs on macOS only (it uses Apple's MLX for speech-to-text)."
[ "$(uname -m)" = "arm64" ] || die "claudie-talkie needs an Apple Silicon Mac (M1 or newer)."
command -v claude >/dev/null || die "Claude Code isn't installed: https://code.claude.com/docs/en/setup"
echo "  Claude Code $(claude --version 2>/dev/null | awk '{print $1}')"

if ! command -v node >/dev/null; then
  if command -v brew >/dev/null; then brew install node; else die "Node.js 18+ is needed: https://nodejs.org"; fi
fi
node -e 'process.exit(+process.versions.node.split(".")[0] >= 18 ? 0 : 1)' \
  || die "Node.js 18+ is needed (you have $(node --version))."
echo "  Node $(node --version)"

if ! command -v uv >/dev/null; then
  if command -v brew >/dev/null; then
    brew install uv
  else
    die "uv (Python package manager) is needed. Install it with:
  curl -LsSf https://astral.sh/uv/install.sh | sh
then run ./install.sh again."
  fi
fi
echo "  $(uv --version)"

say_step "Installing the channel server (Node)"
(cd "$ROOT" && npm install --no-audit --no-fund --silent)

say_step "Installing the listener (Python 3.12, MLX Whisper, Silero VAD)"
(cd "$ROOT/listener" && uv sync --quiet)

say_step "Downloading the speech model (~1.6 GB, once)"
(cd "$ROOT/listener" && HF_HUB_DISABLE_PROGRESS_BARS= .venv/bin/python -c \
  "from huggingface_hub import snapshot_download; snapshot_download('$MODEL')" 2>&1 \
  | grep -v -i "unauthenticated\|HF_TOKEN" || true)

say_step "Self-test"
"$ROOT/scripts/selftest.sh" || die "Self-test failed. Please open an issue with the output above."

say_step "Adding the claudie-talkie command"
mkdir -p "$BIN_DIR"
chmod +x "$ROOT/bin/claudie-talkie" "$ROOT/scripts/"*.sh "$ROOT/uninstall.sh"
ln -sf "$ROOT/bin/claudie-talkie" "$BIN_DIR/claudie-talkie"
echo "  $BIN_DIR/claudie-talkie -> $ROOT/bin/claudie-talkie"
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) printf '\n  %s is not on your PATH. Add this line to ~/.zshrc:\n    export PATH="%s:$PATH"\n' "$BIN_DIR" "$BIN_DIR" ;;
esac

printf '\n\033[1;32mDone!\033[0m Open a project folder and run:  claudie-talkie\n'
printf 'macOS will ask your terminal for microphone access the first time.\n'
