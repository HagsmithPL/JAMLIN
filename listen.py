"""Offline signal checks. Use dry, isolated vowels for hold times (seconds).
Absence of warnings says nothing about taste, diction, pitch or realism.
"""
import math
import operator
import sys
import wave
from array import array

_HINT = {
    "silence": "Verify source routing and trim before adding gain.",
    "sample_rails": "Samples reach PCM limits. Check upstream gain and inspect peaks.",
    "mono_cancellation": "Audition in mono. Compare polarity and width with stereo FX bypassed.",
    "gap_hiss_risk": "Inspect bright low-level passages for breathing, cymbals or hiss. Compare dry and processed tails.",
    "hold_dropout": "Inspect dips inside the dry vowel. Check gating, vowel duration and sample joins.",
    "hold_flutter": "Check repeated short level dips for tremolo or stretch artifacts. Compare an unprocessed sustain.",
    "hold_aperiodic": "Check weak periodicity for consonants, air or breakup. Retry the dry vowel in a comfortable register.",
}


def _db(value):
    # Floor keeps silence JSON-safe and comparable across renders.
    return round(20 * math.log10(max(1e-6, value)), 2)


def _power(samples):
    return sum(map(operator.mul, samples, samples))


def _samples(reader, n):
    x = array("h", reader.readframes(n))
    if sys.byteorder != "little":
        x.byteswap()
    if len(x) != n * reader.getnchannels():
        raise ValueError("truncated WAV")
    return x


def _periodicity(x, sr):
    # Box-average to ~8 kHz. Normalized lag similarity over 75-900 Hz.
    stride = max(1, round(sr / 8000))
    y = [sum(x[i:i+stride]) for i in range(0, len(x)-stride+1, stride)]
    mean = sum(y) / len(y)
    y = [v - mean for v in y]
    rate = sr / stride
    best = 0.
    for lag in range(round(rate / 900), round(rate / 75) + 1):
        a, b = y[:-lag], y[lag:]
        best = max(best, sum(map(operator.mul, a, b)) /
                   math.sqrt(max(1, _power(a) * _power(b))))
    return best


def _runs(mask, start, step, minimum):
    """Count flagged windows in contiguous runs, locate longest run."""
    total = best = run = 0
    at = None
    for i, flag in enumerate(mask + [False]):
        if flag:
            run += 1
        else:
            if run >= minimum:
                total += run
                if run > best:
                    best, at = run, round(start + (i - run)*step, 3)
            run = 0
    return {"windows": total, "longest_s": round(best * step, 3), "at_s": at}


def _hold(reader, lo, hi, sr, hop):
    reader.setpos(lo)
    levels, similarities = [], []
    ch = reader.getnchannels()
    previous = None
    for _ in range((hi-lo)//hop):
        block = _samples(reader, hop)
        levels.append(_power(block))
        if previous is not None:
            pair = previous + block
            voice = pair if ch == 1 else max((pair[::2], pair[1::2]), key=_power)
            similarities.append(_periodicity(voice, sr))
        previous = block
    reference = sorted(levels)[3*len(levels)//4]
    low = [p < max(1, reference * .016) for p in levels]  # -18 dB
    weak = [not low[i] and not low[i+1] and v < .60 for i, v in enumerate(similarities)]
    # A dip needs shoulders on both sides within 100 ms. Ignore the edges.
    dips = []
    for i in range(5, len(levels)-5):
        shoulders = min(max(levels[i-5:i]), max(levels[i+1:i+6]))
        if not low[i] and levels[i] <= shoulders * .398:  # -4 dB
            if not dips or i-dips[-1] > 5:
                dips.append(i)
    return {"span_s": [round(lo/sr, 4), round(hi/sr, 4)],
            "short_dips": len(dips), "first_dips_s": [round((lo+i*hop)/sr, 3) for i in dips[:4]],
            "dropouts": _runs(low, lo/sr, hop/sr, 2),
            "weak_periodicity": _runs(weak, lo/sr, hop/sr, 2)}


def inspect(path, holds=None):
    """Stream PCM16 mono/stereo. Holds are [start,end] seconds, >=80 ms.
    Reports sample peaks, not true peaks. Gap and hold checks are heuristics.
    """
    issues, levels, bright = [], [], []
    holds = [] if holds is None else holds
    if not isinstance(holds, (list, tuple)):
        raise ValueError("holds must be an array of intervals")
    try:
        reader = wave.open(str(path), "rb")
    except (wave.Error, EOFError) as e:
        raise ValueError("expected a PCM16 WAV") from e
    with reader:
        ch, sr, n = reader.getnchannels(), reader.getframerate(), reader.getnframes()
        if ch not in (1, 2) or reader.getsampwidth() != 2 or not 8000 <= sr <= 192000 or not n:
            raise ValueError("need nonempty PCM16 mono/stereo WAV at 8–192 kHz")
        hop = round(sr*.02)
        spans = []
        for pair in holds:
            if not (isinstance(pair, (list, tuple)) and len(pair) == 2 and
                    all(type(v) in (int, float) for v in pair)
                    and 0 <= pair[0] < pair[1] <= (n+.5)/sr):
                raise ValueError("hold must be [start_s,end_s] inside the file")
            a, b = [round(t*sr) for t in pair]
            if b-a < 4*hop:
                raise ValueError("hold too short for four 20 ms windows")
            spans.append((a, b))
        peak = e = mono = rails = 0
        for i in range(0, n, hop):
            x = _samples(reader, min(n-i, hop))
            peak = max(peak, max(x), -min(x))
            rails += x.count(-32768) + x.count(32767)
            p = _power(x)
            e += p
            if ch == 2:
                mono += _power(list(map(operator.add, x[::2], x[1::2])))
            level = _db(math.sqrt(p/len(x))/32768)
            levels.append(level)
            # First-difference energy is high for broad or high-frequency noise.
            bright.append(-60 <= level <= -27 and
                          _power(list(map(operator.sub, x[ch:], x))) > .60*p)
        windows = [_hold(reader, a, b, sr, hop) for a, b in spans]
    mono_loss = abs(_db(math.sqrt(mono/(2*e)))) if ch == 2 and e else 0.
    reference = sorted(levels)[int(.90 * len(levels))]
    active = sorted(l for l in levels if l >= reference-24 and l > -78)
    spread = round(active[int(.9*len(active))]-active[int(.1*len(active))],2) if len(active)>12 else None
    hiss = _runs([flag and l < reference-15 for l, flag in zip(levels, bright)],
                 0, hop/sr, 6)
    if not peak:
        issues.append("silence")
    if rails:
        issues.append("sample_rails")
    if mono_loss > 6:
        issues.append("mono_cancellation")
    if hiss["windows"]:
        issues.append("gap_hiss_risk")
    if any(w["dropouts"]["windows"] for w in windows):
        issues.append("hold_dropout")
    if any(w["weak_periodicity"]["windows"] for w in windows):
        issues.append("hold_aperiodic")
    if any(w["short_dips"] >= 2 for w in windows):
        issues.append("hold_flutter")
    return {"active_spread_db": spread,"duration_s": round(n/sr, 4), "peak_dbfs": _db(peak/32768),
            "rms_dbfs": _db(math.sqrt(e/(n*ch))/32768), "rail_samples": rails,
            "mono_loss_db": mono_loss, "bright_gaps": hiss, "holds": windows,
            "issues": issues, "hints": [_HINT[k] for k in issues],
            "scope": "PCM samples and 20 ms signal checks. Verify by ear. No naturalness or pitch verdict."}
