# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Speech without a person: a Windows voice reads a sentence in real time, as if someone held the key.

    python tests/voice.py
"""
import os
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["OPENWIND_HOME"] = tempfile.mkdtemp(prefix="openwind-voice-")
from openwind import config  # noqa: E402
from openwind.mic import BLOCK, Mic, loudness  # noqa: E402
from openwind.stt import Ear  # noqa: E402

wav = Path(os.environ["OPENWIND_HOME"]) / "say.wav"
said = "Open Notepad and write a shopping list for fried rice."
subprocess.run(["powershell", "-NoProfile", "-Command", "Add-Type -AssemblyName System.Speech;$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                "$f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono);"
                f"$s.SetOutputToWaveFile('{wav}',$f);$s.Speak('{said}');$s.Dispose()"], check=True)
with wave.open(str(wav)) as w:
    speech = w.readframes(w.getnframes())


class FakeMic:
    on, blocks, levels = True, [], []


ear, bad = Ear(dict(config.DEFAULTS)), []
for name, tail in (("first time, model not loaded", 0), ("letting go at once", 0), ("letting go after a breath", 1.2)):
    mic, seen = FakeMic(), []
    mic.blocks, mic.levels = [], []
    ear.follow(mic, lambda t: seen.append(t))
    pcm = speech + bytes(int(tail * 32000) // (BLOCK * 2) * BLOCK * 2)
    for i in range(0, len(pcm), BLOCK * 2):
        mic.blocks.append(pcm[i:i + BLOCK * 2])
        mic.levels.append(loudness(mic.blocks[-1]))
        time.sleep(.05)
    mic.on = False
    t = time.perf_counter()
    text, lang = ear.finish(b"".join(mic.blocks))
    ms = (time.perf_counter() - t) * 1000
    ok = lang == "en" and "shopping list" in text.lower()
    bad += [] if ok else [name]
    print("PASS" if ok else "FAIL", name, f"  {ms:.0f} ms after letting go, {len(seen)} live updates: {text}", flush=True)

m = Mic(lambda v: None)
t = time.perf_counter()
try:
    m.start()
    while not m.blocks and time.perf_counter() - t < 2:
        time.sleep(.005)
    print(f"PASS the microphone delivers sound {1000 * (time.perf_counter() - t):.0f} ms after the key" if m.blocks else "FAIL no sound from the microphone")
    m.stop()  # nothing is kept
except OSError as e:
    print("SKIP", e)
sys.stdout.flush()
os._exit(bool(bad))
