"""Frame-based loop expansion with bounded int16 buffers."""
from array import array
import math
from loop_expand import (DEFAULT_REPEATS, DEFAULT_FADE_SECONDS, DEFAULT_SEAM_MS,
                         MAX_REPEATS, MAX_SEAM_MS, MAX_FADE_SECONDS,
                         OUTPUT_MODES, MODE_LABELS, DEFAULT_MODE, mode_label,
                         _stats, describe)

EXCLUDED_TRACKS = frozenset()


def is_excluded(_track_no):
    return False


def expand(samples, channels, sample_rate, loop_start, repeats=DEFAULT_REPEATS,
           fade_seconds=DEFAULT_FADE_SECONDS, seam_ms=DEFAULT_SEAM_MS, mode=DEFAULT_MODE):
    src = array("h", samples)
    ch = int(channels)
    total = len(src) // ch
    if mode not in MODE_LABELS or mode == "original" or not total:
        return src, _stats("original", sample_rate, 1, ch, total, 0, 0, 0, total, 0.0)
    start = max(0, min(int(loop_start), total))
    length = total - start
    if not length:
        return src, _stats("original", sample_rate, 1, ch, total, 0, 0, 0, total, 0.0)
    passes = max(1, min(int(repeats), MAX_REPEATS))
    intro = 0 if mode == "loop_only" else start
    seam = max(0, min(round(max(0, min(float(seam_ms), MAX_SEAM_MS)) * sample_rate / 1000), length // 2))
    frames = intro + passes * length - (passes - 1) * seam
    if frames * ch * 2 > 512 * 1024 * 1024:
        raise ValueError("Expanded PCM exceeds 512 MiB per track; reduce target duration or repeats")
    out = array("h", [0]) * (frames * ch)
    if intro:
        out[:intro * ch] = src[:intro * ch]
    loop = src[start * ch:]
    for n in range(passes):
        base = (intro + n * (length - seam)) * ch
        overlap = seam * ch if n else 0
        if overlap:
            for f in range(seam):
                t = (f + 1) / (seam + 1) * math.pi / 2
                a, b = math.cos(t), math.sin(t)
                for c in range(ch):
                    i = f * ch + c
                    out[base + i] = max(-32768, min(32767, round(
                        out[base + i] * a + loop[i] * b)))
        out[base + overlap:base + len(loop)] = loop[overlap:]
    fade = min(frames, length, max(0, round(min(float(fade_seconds), MAX_FADE_SECONDS) * sample_rate)))
    for f in range(fade):
        gain = 0.5 * (1 + math.cos(math.pi * f / fade))
        p = (frames - fade + f) * ch
        for c in range(ch):
            out[p + c] = round(out[p + c] * gain)
    return out, _stats(mode, sample_rate, passes, ch, intro, length, seam, fade, frames, seam * 1000 / sample_rate)
