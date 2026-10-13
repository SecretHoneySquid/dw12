# Print the loudness of a 16-bit stereo WAV per second (RMS and peak, in dBFS) to check native sound output without listening.
#   python wav_levels.py <file.wav> [seconds per row, default 1]
import math
import struct
import sys
from pathlib import Path


def main():
    d = Path(sys.argv[1]).read_bytes()
    step = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
    pos = d.index(b"data") + 8
    samples = struct.unpack_from(f"<{(len(d) - pos) // 2}h", d, pos)
    frames = len(samples) // 2
    n = int(44100 * step)
    print(f"{frames / 44100:.1f} s")
    for k in range(0, frames, n):
        chunk = samples[2 * k:2 * (k + n)]
        if not chunk:
            break
        rms = math.sqrt(sum(s * s for s in chunk) / len(chunk))
        peak = max(abs(s) for s in chunk)
        db = 20 * math.log10(rms / 32768) if rms > 0 else -120
        pk = 20 * math.log10(peak / 32768) if peak > 0 else -120
        bar = "#" * max(0, int((db + 60) / 2))
        print(f"{k / 44100:6.1f}s  rms {db:6.1f} dB  peak {pk:6.1f} dB  {bar}")


if __name__ == "__main__":
    main()
