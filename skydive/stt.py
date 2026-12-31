"""Speech to text on this computer with faster-whisper. The model is freed when idle."""
import gc
import threading
import time


class Ear:
    IDLE = 300

    def __init__(self, cfg):
        self.cfg, self.model, self.lock, self.used = cfg, None, threading.Lock(), 0

    @staticmethod
    def available():
        import importlib.util
        return importlib.util.find_spec("faster_whisper") is not None

    def _load(self):
        if not self.model:
            from faster_whisper import WhisperModel
            kw = dict(device="cpu", compute_type="int8", cpu_threads=4)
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

    def hear(self, pcm16, language="auto"):
        """16 kHz mono 16-bit samples -> (text, language)."""
        import numpy as np
        audio = np.frombuffer(pcm16, dtype="<i2").astype("float32") / 32768
        if len(audio) < 4000:
            return "", language
        with self.lock:
            model = self._load()
            kw = dict(beam_size=2, condition_on_previous_text=False)
            segments, info = model.transcribe(audio, language=language if language in ("id", "en") else None, **kw)
            if info.language not in ("id", "en"):
                # Whisper likes to call Indonesian "Malay"; only choose between the two we support.
                segments, info = model.transcribe(audio, language="id", **kw)
            language = info.language
            text = " ".join(s.text.strip() for s in segments if s.no_speech_prob < .7).strip()
            self.used = time.monotonic()
        return text, language
