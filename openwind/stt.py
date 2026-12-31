# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Speech to text on this computer with faster-whisper. The model is freed when idle.

It writes along while you are still talking, so letting go leaves little or nothing to do.
"""
import gc
import math
import threading
import time

RATE = 16000
VOCABULARY = {"id": "Buka kalkulator. Buka Notepad, Chrome, WhatsApp, YouTube, Excel. Kecilkan suaranya.",
              "en": "Open Calculator. Open Notepad, Chrome, WhatsApp, YouTube, Excel."}


def hush(levels):
    """Below this a block is silence. It follows the speaker, so a weak microphone is not cut off."""
    return max(.003, .15 * max(levels, default=0))


class Ear:
    IDLE = 1800

    def __init__(self, cfg):
        self.cfg, self.model, self.lock, self.used = cfg, None, threading.Lock(), 0
        self.following, self.early, self.language = None, None, None

    @staticmethod
    def available():
        import importlib.util
        return importlib.util.find_spec("faster_whisper") is not None

    def _load(self):
        if not self.model:
            from faster_whisper import WhisperModel
            kw = dict(device="cpu", compute_type="int8", cpu_threads=0)
            try:  # the copy on disk first: no network, no waiting
                self.model = WhisperModel(self.cfg["whisper_model"], local_files_only=True, **kw)
            except Exception:
                self.model = WhisperModel(self.cfg["whisper_model"], **kw)
            threading.Thread(target=self._reaper, daemon=True).start()
        self.used = time.monotonic()
        return self.model

    def warm(self):
        with self.lock:
            self._load()

    def _reaper(self):
        while True:
            time.sleep(30)
            with self.lock:
                if time.monotonic() - self.used > self.IDLE:
                    self.model = None
                    gc.collect()
                    return

    def hear(self, pcm16, language=None):
        """16 kHz mono 16-bit samples -> (text, language)."""
        import numpy as np
        language = language or self.cfg["language"]
        audio = np.frombuffer(pcm16, dtype="<i2").astype("float32") / 32768
        if len(audio) < 4000 or float(np.sqrt((audio ** 2).mean())) < .0008:
            return "", language
        audio = audio * min(20, .9 / float(np.abs(audio).max()))  # a quiet voice reads as well as a loud one
        with self.lock:
            text, language = self._write(self._load(), audio, language if language in ("id", "en") else None)
            self.used = time.monotonic()
        return text, language

    @staticmethod
    def _write(model, audio, language):
        """Whisper always works through 30 seconds, even for a two-second command. Handing its encoder
        only the seconds that hold speech is about five times quicker and reads the same words."""
        from faster_whisper.audio import pad_or_trim
        from faster_whisper.tokenizer import Tokenizer
        out = []
        for at in range(0, len(audio), 28 * RATE):
            piece = audio[at:at + 28 * RATE]
            if len(piece) < 4000:
                break
            frames = max(600, min(3000, math.ceil(len(piece) / 160) + 150))
            heard = model.encode(pad_or_trim(model.feature_extractor(piece), frames))
            if not language:
                odds = {k.strip("<|>"): v for k, v in model.model.detect_language(heard)[0]}
                # Whisper likes to call Indonesian "Malay"; only choose between the two we support.
                language = "id" if odds.get("id", 0) + odds.get("ms", 0) > odds.get("en", 0) else "en"
            tok = Tokenizer(model.hf_tokenizer, True, task="transcribe", language=language)
            hint = tok.encode(" " + VOCABULARY[language])
            r = model.model.generate(heard, [[tok.sot_prev, *hint, *tok.sot_sequence, tok.no_timestamps]], beam_size=1, max_length=224,
                                     no_repeat_ngram_size=5, return_no_speech_prob=True)[0]
            if r.no_speech_prob < .7:
                out.append(tok.decode([t for t in r.sequences_ids[0] if t < tok.eot]).strip())
        return " ".join(out).strip(), language

    # ---- while the user talks -----------------------------------------------------------
    def follow(self, mic, on_text):
        """Listens along: writes at every small pause, and learns the language on the way."""
        self.early, self.language, token = None, None, object()
        self.following, self.levels = token, mic.levels

        def work():
            self.warm()
            done = 0
            while mic.on and self.following is token:
                time.sleep(.04)
                n = len(mic.blocks)
                still = hush(mic.levels[:n])
                spoke = any(v > still for v in mic.levels[done:n])
                pause = n >= 5 and max(mic.levels[n - 5:n]) < still
                if spoke and n - done > (8 if pause else 24):
                    text, self.language = self.hear(b"".join(mic.blocks[:n]), self.language)
                    self.early, done = (n, text), n
                    if text and self.following is token and mic.on:
                        on_text(text)
        threading.Thread(target=work, daemon=True).start()

    def cancel(self):
        self.following = None

    def finish(self, pcm):
        """The full text. Reuses what was written during the last pause if only silence came after."""
        from .mic import BLOCK, loudness
        self.following = None
        with self.lock:  # a pass that is already running may well be the last one needed
            pass
        if self.early:
            n, text = self.early
            rest = pcm[n * BLOCK * 2:]
            levels = [loudness(rest[i:i + BLOCK * 2]) for i in range(0, len(rest) - BLOCK, BLOCK * 2)]
            if text and not any(v > hush(self.levels) for v in levels):
                return text, self.language
        return self.hear(pcm, self.language)
