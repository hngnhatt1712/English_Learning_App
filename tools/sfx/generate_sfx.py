"""Reproducible original Owla SFX. Standard library only; no external recordings.
Run --generate to create WAV assets, or --validate to inspect committed assets.
"""
import argparse
import math
import struct
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "app/src/main/res/raw"
RATE = 44100
# Frequency sequences in Hz; per-note durations leave a short, soft envelope.
SOUNDS = {
    "tap": ([620], 0.065),
    "correct": ([523.25, 659.25], 0.27),
    "wrong_soft": ([261.63, 220], 0.32),
    "star_pop": ([784], 0.14),
    "pass": ([523.25, 659.25, 783.99], 0.51),
    "fail_soft": ([329.63, 293.66], 0.42),
    "flip": ([390, 440], 0.10),
    "unlock": ([659.25, 783.99, 1046.5], 0.45),
}


def synthesize(notes, seconds):
    frames = int(RATE * seconds)
    per_note = frames / len(notes)
    values = []
    for i in range(frames):
        note = min(int(i / per_note), len(notes) - 1)
        t = (i - note * per_note) / RATE
        length = per_note / RATE
        # Zero at both ends of every note, with a rounded transient and long release.
        envelope = math.sin(math.pi * min(t / length, 1)) ** 2
        tone = math.sin(2 * math.pi * notes[note] * t)
        overtone = 0.12 * math.sin(2 * math.pi * notes[note] * 2 * t)
        values.append(envelope * (tone + overtone))
    peak = max(abs(v) for v in values)
    return [round(v / peak * 0.45 * 32767) for v in values]


def generate():
    RAW.mkdir(parents=True, exist_ok=True)
    for name, (notes, seconds) in SOUNDS.items():
        samples = synthesize(notes, seconds)
        with wave.open(str(RAW / f"sfx_{name}.wav"), "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(RATE)
            output.writeframes(struct.pack(f"<{len(samples)}h", *samples))


def validate():
    for name in SOUNDS:
        path = RAW / f"sfx_{name}.wav"
        with wave.open(str(path), "rb") as source:
            assert (source.getnchannels(), source.getsampwidth(), source.getframerate()) == (1, 2, RATE)
            frames = source.getnframes()
            duration = frames / RATE
            samples = struct.unpack(f"<{frames}h", source.readframes(frames))
            peak = max(abs(v) for v in samples)
            rms = math.sqrt(sum(v * v for v in samples) / len(samples))
            assert 0 < duration <= 1
            assert peak < 32767 and abs(samples[0]) <= 1 and abs(samples[-1]) <= 1
            assert path.stat().st_size <= 50000
            print(f"{path.name}: PCM16 WAV mono {RATE}Hz; {duration:.3f}s; "
                  f"{path.stat().st_size} bytes; peak={20 * math.log10(peak / 32767):.2f} dBFS; "
                  f"rms={20 * math.log10(rms / 32767):.2f} dBFS; no clipping")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--generate", action="store_true")
    parser.add_argument("--validate", action="store_true")
    args = parser.parse_args()
    if args.generate:
        generate()
    if args.validate:
        validate()
