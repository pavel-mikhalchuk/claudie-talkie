# claudie-talkie 📻

**Hands-free voice input for [Claude Code](https://code.claude.com).** Just talk. When you pause, or
say **"over"**, your words go straight into your Claude Code session, with no keys to press.

Speech-to-text runs on your Mac (Whisper on Apple Silicon), so your audio never leaves your machine.

![Demo: talking to Claude Code hands-free with claudie-talkie](docs/demo.gif)
<sub>The captions show what was said. The waits are sped up 2×.</sub>

> An unofficial fan project, not affiliated with or endorsed by Anthropic.

## How it feels

- 🗣️ **"List the files in this folder, over."** *Pop!* Claude is already on it.
- ⏸️ **Or just stop talking.** After a 1.5-second pause, your message is sent.
- 🤔 **Thinking pauses are fine.** A shorter pause mid-sentence doesn't cut you off.
- ⏳ **Talk while Claude works.** What you say is held and sent the moment Claude finishes.
- 🤫 **"Stop listening"** mutes it, and **"start listening"** turns it back on.

## What you need

- A Mac with **Apple Silicon** (M1 or newer)
- **Claude Code** (tested with v2.1.332), signed in with a claude.ai account or a Console API key.
  - claudie-talkie is built on [Channels](https://code.claude.com/docs/en/channels), a Claude Code research preview.
  - Channels aren't available through Bedrock, Vertex or Foundry.
  - On a Team or Enterprise plan, an admin has to switch channels on first.
- **Node.js 18+** and **[uv](https://docs.astral.sh/uv/)**. The installer gets both with Homebrew if they're missing.
- About **1.6 GB of disk** for the speech model, and about **2.4 GB of memory** while a voice session is open (measured on an M3).

## Install

```bash
git clone https://github.com/pavel-mikhalchuk/claudie-talkie.git
cd claudie-talkie
./install.sh
```

The installer:
- checks your Mac,
- installs the dependencies,
- downloads the Whisper model (once),
- runs a quick self-test (no mic needed),
- adds a `claudie-talkie` command to `~/.local/bin`.

If that folder isn't on your `PATH`, the installer tells you the line to add to `~/.zshrc`.

## Use

```bash
cd ~/your-project
claudie-talkie
```

That's it: start talking. `claudie-talkie` is just `claude` with the voice channel switched on, so
any `claude` options still work (`claudie-talkie --continue`, `claudie-talkie --model opus`, …).

![A voice message arriving in a Claude Code session](docs/screenshot.png)
<sub>What a voice message looks like in Claude Code: it arrives as `voice: …` and Claude gets to work.</sub>

**First launch:**
- **Confirm loading the development channel.** Claude Code asks because claudie-talkie isn't an
  official plugin. You'll see this every launch.
- **Allow microphone access** for your terminal app (Terminal, iTerm2, Warp, …) when macOS asks.
- A yellow `server:voice · no MCP server configured with that name` line may appear at startup.
  It's harmless: the voice server connects a moment later.

## Talking to it

| You do | What happens |
|---|---|
| Talk, then pause for 1.5 s | Message sent (*pop*) |
| End with **"over"** | Sent right away, and "over" is removed |
| Pause briefly mid-sentence | Nothing yet, keep going |
| Talk while Claude is working | Held, then sent when Claude finishes |
| Say **"stop listening"** / **"start listening"** | Mute / unmute (*tink*) |

## Tuning

Pass listener options through `TALKIE_ARGS`:

```bash
TALKIE_ARGS="--lang ru --code-word roger --pause 2" claudie-talkie
```

| Option | Default | What it does |
|---|---|---|
| `--lang` | `en` | Language you speak (`ru`, `de`, …). Use `auto` to detect it for each message (about 2× slower). |
| `--code-word` | `over` | Word that sends at once. Repeat it for several (`--code-word over --code-word roger`). |
| `--pause` | `1.5` | Seconds of silence that send a message |
| `--min-speech` | `0.4` | Sounds shorter than this (clicks, coughs) are ignored |
| `--model` | `mlx-community/whisper-large-v3-turbo` | Any MLX Whisper model. `mlx-community/whisper-small-mlx` is ~4× faster and lighter, but less accurate. |
| `--quiet` | off | No sound cues |

To keep your settings, add `export TALKIE_ARGS="…"` to `~/.zshrc`.

Speed on an M3 MacBook Air: transcribing a short sentence takes about **1.0 s** with the default model
in a fixed language, **2.0 s** with `--lang auto`, and **0.25 s** with `whisper-small-mlx`. Your
message is sent about that long after you stop talking.

## How it works

![Diagram: your voice goes through a local listener (voice detection, end of turn, Whisper) and a channel server into Claude Code](docs/how-it-works.svg)

- **The listener** (`listener/listen.py`):
  - listens to the mic,
  - uses [Silero VAD](https://github.com/snakers4/silero-vad) to tell when you're talking,
  - waits for a pause or the code word,
  - turns your speech into text with [MLX Whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper).
- **The channel server** (`server.mjs`) is a tiny MCP server that declares itself a
  [Claude Code channel](https://code.claude.com/docs/en/channels-reference). It pushes each message
  into your session.
- **Hooks** (`hooks.json`) tell the server when Claude is busy. Claude Code doesn't act on
  channel messages that arrive mid-task, so the server holds them until the turn is over.

`claudie-talkie` passes all of this to `claude` on the command line, so nothing is written to your
Claude Code config. Plain `claude` sessions stay exactly as they were.

**Bonus:** anything written to `/tmp/claudie-talkie.fifo` is pushed into the session too, so your
scripts can talk to Claude as well:

```bash
echo "the build is green, deploy it" > /tmp/claudie-talkie.fifo
```

## Good to know

- **One voice session at a time.** Every session hears the same mic. `claudie-talkie` warns you if
  one is already listening.
- **The mic is only on while a `claudie-talkie` session is open.** Quitting closes the listener and
  frees its memory. That holds even if the session is killed. Plain `claude` sessions never touch
  the mic.
- **Anyone in the room gets heard.** Their words are sent as your prompt. Say "stop listening" when
  you're not at your desk.
- **"Over" at the very end of a normal sentence** ("…move it over") sends the message and drops the
  word. Pick another code word if that bites you.
- **Tool approvals** still happen on the keyboard.
- **After you interrupt Claude with Esc,** held speech is sent when Claude Code next reports it's
  waiting for input, or as soon as you type something.
- **Logs** go to `talkie.log` in the repo folder. They show what was heard, the timings, and what
  was sent.

## Try it without a microphone

```bash
./scripts/selftest.sh
```

macOS's `say` speaks four test phrases into audio files, and the listener has to get each one right:
the code word, a pause, a thinking pause, and silence.

## Uninstall

```bash
./uninstall.sh                 # removes the claudie-talkie command
./uninstall.sh --purge-model   # ...and the downloaded Whisper model (~1.6 GB)
```

Then delete the folder.

## Thanks

[Whisper](https://github.com/openai/whisper) by OpenAI,
[MLX Whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper) by Apple's MLX team,
[Silero VAD](https://github.com/snakers4/silero-vad), and the
[Model Context Protocol SDK](https://github.com/modelcontextprotocol/typescript-sdk).

## License

[MIT](LICENSE)
