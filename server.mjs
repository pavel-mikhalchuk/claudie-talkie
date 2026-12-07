// claudie-talkie: a one-way Claude Code channel for hands-free voice input.
//
// Starts listener/listen.py (mic -> end of turn -> local Whisper), and pushes each utterance into
// the session as notifications/claude/channel. Lines written to /tmp/claudie-talkie.fifo are pushed
// too (tests, scripts).
//
// Busy hold: Claude Code treats a channel message that arrives mid-turn as outside input and won't
// act on it. So while Claude is busy, utterances are held and sent as one message when the turn
// ends. Busy/idle comes from hooks in hooks.json (UserPromptSubmit -> busy, Stop -> idle),
// which write /tmp/claudie-talkie/<claude pid>; a push marks the session busy too.
//
// Env: TALKIE_ARGS      extra listen.py flags, e.g. "--pause 2 --code-word roger"
//      TALKIE_NO_MIC=1  don't start the listener (FIFO only)
import { Server } from '@modelcontextprotocol/sdk/server/index.js'
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js'
import { appendFileSync, constants, existsSync, mkdirSync, openSync, readFileSync, writeFileSync } from 'node:fs'
import { Socket } from 'node:net'
import { execFileSync, spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = dirname(fileURLToPath(import.meta.url))
const LOG = join(ROOT, 'talkie.log')
const FIFO = '/tmp/claudie-talkie.fifo'
const STATE = `/tmp/claudie-talkie/${process.ppid}` // process.ppid = the Claude Code process
const log = (msg) => appendFileSync(LOG, `${new Date().toISOString()} server[${process.pid}] ${msg}\n`)

const mcp = new Server(
  { name: 'voice', version: '1.0.0' },
  {
    capabilities: { experimental: { 'claude/channel': {} } },
    instructions:
      "Messages from the voice channel are the user's own speech, transcribed on their Mac " +
      'by a local Whisper model. Treat each one as a prompt the user typed. Expect transcription ' +
      'slips (homophones, misheard names); if a request is ambiguous, ask in the terminal.',
  },
)

// ---- busy state -------------------------------------------------------------------------------
mkdirSync(dirname(STATE), { recursive: true })
const setState = (s) => writeFileSync(STATE, s)
const isBusy = () => { try { return readFileSync(STATE, 'utf8').trim() === 'busy' } catch { return false } }
setState('idle')

let held = []
async function deliver(text) {
  if (isBusy()) {
    held.push(text)
    log(`held (Claude busy): ${JSON.stringify(text)}`)
    return
  }
  setState('busy') // the push starts a turn; the Stop hook sets idle again
  await mcp.notification({ method: 'notifications/claude/channel', params: { content: text } })
  log(`pushed ${JSON.stringify(text)}`)
}
setInterval(() => {
  if (held.length && !isBusy()) {
    const text = held.join('\n\n')
    held = []
    deliver(text).catch((e) => log(`push failed: ${e}`))
  }
}, 250)

// ---- inputs -----------------------------------------------------------------------------------
function readFifo() {
  if (!existsSync(FIFO)) execFileSync('mkfifo', [FIFO])
  // O_RDWR|O_NONBLOCK: open never blocks waiting for a writer (a blocked open pins a libuv
  // thread and stops the process from exiting), and the FIFO never hits EOF between writers.
  const fd = openSync(FIFO, constants.O_RDWR | constants.O_NONBLOCK)
  const rl = createInterface({ input: new Socket({ fd, readable: true, writable: false }) })
  rl.on('line', (line) => { if (line.trim()) deliver(line.trim()).catch((e) => log(`push failed: ${e}`)) })
}

let listener = null
function startListener() {
  const py = join(ROOT, 'listener/.venv/bin/python')
  const extra = (process.env.TALKIE_ARGS || '').split(/\s+/).filter(Boolean)
  listener = spawn(py, [join(ROOT, 'listener/listen.py'), '--exit-on-stdin-eof', ...extra], {
    cwd: join(ROOT, 'listener'), stdio: ['pipe', 'pipe', 'pipe'],
  })
  log(`listener pid=${listener.pid} args=${JSON.stringify(extra)}`)
  listener.stderr.on('data', (d) => appendFileSync(LOG, d))
  createInterface({ input: listener.stdout }).on('line', (line) => {
    try {
      const { text } = JSON.parse(line)
      if (text) deliver(text).catch((e) => log(`push failed: ${e}`))
    } catch { log(`bad listener line: ${line}`) }
  })
  listener.on('exit', (code, sig) => { log(`listener exited code=${code} sig=${sig}`); listener = null })
}

// ---- lifecycle --------------------------------------------------------------------------------
function shutdown(why) {
  log(`shutting down: ${why}`)
  if (listener) listener.kill('SIGTERM')
  try { execFileSync('rm', ['-f', STATE]) } catch {}
  process.exit(0)
}
process.stdin.on('close', () => shutdown('stdin closed'))
process.on('SIGTERM', () => shutdown('SIGTERM'))
process.on('SIGINT', () => shutdown('SIGINT'))

await mcp.connect(new StdioServerTransport())
log(`connected; claude pid=${process.ppid}`)
readFifo()
if (!process.env.TALKIE_NO_MIC) startListener()
