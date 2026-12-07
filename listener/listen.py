"""claudie-talkie listener: hands-free voice input for Claude Code.

mic (16 kHz mono) -> Silero VAD per 32 ms frame -> utterance buffer -> end of turn -> mlx-whisper.

End of turn: after --draft-after seconds of silence the buffer is transcribed. If its last word is
a code word ("over"), the word is stripped and the text is sent at once. Otherwise the text is sent
when the silence reaches --pause. If speech resumes first, the draft is dropped and buffering goes on.

Output: one JSON line per utterance on stdout ({"text": ...}); with --dry-run, plain lines instead.
Logs go to stderr. "stop listening" / "start listening" mute and unmute and are never sent.
"""
import argparse
import json
import os
import warnings
import queue
import re
import subprocess
import sys
import threading
import time
import wave

import numpy as np

warnings.filterwarnings("ignore", category=FutureWarning)  # torch.jit.load deprecation in silero
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

RATE = 16000
FRAME = 512  # samples per VAD frame (32 ms), the size Silero expects at 16 kHz
FRAME_S = FRAME / RATE

# What Whisper tends to "hear" in near-silence or a cough. Dropped when the clip is short.
HALLUCINATIONS = {
    "thank you", "thanks", "thank you very much", "thanks for watching", "thank you for watching",
    "you", "bye", "okay", "ok", "so", "uh", "um", "hmm",
    "продолжение следует", "спасибо", "субтитры сделал dimatorzok", "редактор субтитров",
}
SOUNDS = "/System/Library/Sounds"


def log(msg):
    try:
        print(f"{time.strftime('%H:%M:%S')} listener {msg}", file=sys.stderr, flush=True)
    except (BrokenPipeError, OSError):
        os._exit(0)  # the server is gone


def norm(text):
    """Lowercase, punctuation stripped, single spaces."""
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def strip_code_word(text, code_words):
    """Return text without a trailing code word, or None when it doesn't end with one."""
    words = text.rstrip().split()
    if words and norm(words[-1]) in code_words:
        return " ".join(words[:-1]).rstrip(" ,;:-—")
    return None


def cue(name, quiet):
    if not quiet:
        subprocess.Popen(["afplay", f"{SOUNDS}/{name}.aiff"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Listener:
    def __init__(self, args):
        import mlx_whisper
        import torch
        from silero_vad import load_silero_vad

        torch.set_num_threads(1)
        self.torch = torch
        self.args = args
        self.whisper = mlx_whisper
        self.vad = load_silero_vad()
        self.code_words = {norm(w) for w in args.code_word}
        self.muted = False
        self.reset()

        log(f"loading {args.model} (first run downloads it)")
        t = time.time()
        self.transcribe(np.zeros(RATE, dtype=np.float32))  # warm-up: load weights, compile kernels
        log(f"model ready in {time.time() - t:.1f}s; code words {sorted(self.code_words)}, "
            f"pause {args.pause}s")

    def reset(self):
        self.frames = []          # audio of the current utterance, pre-roll included
        self.preroll = []         # last few frames before speech starts
        self.in_speech = False    # inside an utterance
        self.speech_frames = 0    # frames judged speech in this utterance
        self.silence_frames = 0   # trailing silence frames
        self.draft = None         # transcript made during the pause

    def transcribe(self, audio):
        out = self.whisper.transcribe(
            audio, path_or_hf_repo=self.args.model, language=self.args.lang, temperature=0.0,
            condition_on_previous_text=False, verbose=None)
        return out["text"].strip()

    def feed(self, frame):
        """Process one 512-sample float32 frame. Returns text to send, or None."""
        p = self.vad(self.torch.from_numpy(frame), RATE).item()
        speech = p >= (0.35 if self.in_speech else 0.5)  # hysteresis

        if not self.in_speech:
            self.preroll = (self.preroll + [frame])[-10:]  # ~0.3 s
            if speech:
                self.in_speech = True
                self.frames = list(self.preroll)
                self.speech_frames, self.silence_frames = 1, 0
            return None

        self.frames.append(frame)
        if speech:
            self.speech_frames += 1
            self.silence_frames = 0
            self.draft = None  # they kept talking; the draft is stale
            return None

        self.silence_frames += 1
        silence = self.silence_frames * FRAME_S
        if self.draft is None and silence >= self.args.draft_after:
            if self.speech_frames * FRAME_S < self.args.min_speech:
                self.reset()  # a click or a cough
                return None
            t = time.time()
            self.draft = self.transcribe(np.concatenate(self.frames))
            log(f"draft in {time.time() - t:.2f}s: {self.draft!r}")
            stripped = strip_code_word(self.draft, self.code_words)
            if stripped is not None:
                return self.finish(stripped)
        if self.draft is not None and silence >= self.args.pause:
            return self.finish(self.draft)
        if silence >= max(self.args.pause, self.args.draft_after) + 1.0:
            self.reset()  # safety: never stay stuck in an utterance
        return None

    def finish(self, text):
        speech_s = self.speech_frames * FRAME_S
        self.reset()
        self.vad.reset_states()
        n = norm(text)
        if not n or (n in HALLUCINATIONS and speech_s < 1.5):
            log(f"dropped {text!r} ({speech_s:.1f}s speech)")
            return None
        if n in ("stop listening", "start listening"):
            self.muted = n == "stop listening"
            log("muted" if self.muted else "listening")
            cue("Tink", self.args.quiet)
            return None
        if self.muted:
            log(f"muted, not sent: {text!r}")
            return None
        cue("Pop", self.args.quiet)
        return text


def frames_from_mic():
    import sounddevice as sd
    q = queue.Queue()

    def callback(indata, _frames, _time, status):
        if status:
            log(f"audio status: {status}")
        q.put(indata[:, 0].copy())

    with sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=FRAME,
                        callback=callback):
        log("listening on " + sd.query_devices(kind="input")["name"])
        while True:
            yield q.get()


def frames_from_wav(path):
    """For tests: a 16 kHz mono 16-bit WAV, followed by 3 s of silence."""
    with wave.open(path) as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2, \
            "need 16 kHz mono 16-bit"
        audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    audio = np.concatenate([audio, np.zeros(3 * RATE, dtype=np.float32)])
    for i in range(0, len(audio) - FRAME + 1, FRAME):
        yield audio[i:i + FRAME]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--pause", type=float, default=1.5, help="silence (s) that ends a turn")
    ap.add_argument("--draft-after", type=float, default=0.6,
                    help="silence (s) before the draft transcript and the code-word check")
    ap.add_argument("--min-speech", type=float, default=0.4, help="shorter utterances are dropped")
    ap.add_argument("--code-word", action="append", default=None,
                    help="word that ends a turn at once (repeatable; default: over)")
    ap.add_argument("--model", default="mlx-community/whisper-large-v3-turbo")
    ap.add_argument("--lang", default="en",
                    help="en, ru, ...; 'auto' detects per utterance but doubles the time (M3: 1.0 -> 2.0 s)")
    ap.add_argument("--dry-run", action="store_true", help="print text instead of JSON lines")
    ap.add_argument("--wav", help="read this file instead of the mic (tests)")
    ap.add_argument("--quiet", action="store_true", help="no sound cues")
    ap.add_argument("--exit-on-stdin-eof", action="store_true",
                    help="exit when stdin closes (server.mjs sets this, so the mic never outlives it)")
    args = ap.parse_args()
    args.code_word = args.code_word or ["over"]
    args.lang = None if args.lang == "auto" else args.lang

    if args.exit_on_stdin_eof:
        # Started by server.mjs: our stdin is its pipe. EOF means the server is gone, so the mic
        # must close even if the server was killed hard.
        def watch_parent():
            try:
                sys.stdin.read()
            finally:
                os._exit(0)  # exit before any logging: stderr goes to the dead server too
        threading.Thread(target=watch_parent, daemon=True).start()

    listener = Listener(args)
    for frame in (frames_from_wav(args.wav) if args.wav else frames_from_mic()):
        text = listener.feed(frame)
        if text is None:
            continue
        if args.dry_run:
            print(f">>> {text}", flush=True)
        else:
            print(json.dumps({"text": text}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
