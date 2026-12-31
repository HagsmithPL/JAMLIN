"""Plan a single lyric line on a 960-PPQ grid. No speech synthesis or audio."""
from pathlib import Path
from struct import pack

PPQ = 960
_HINTS = {
    'speech_as_singing': 'Use the speech take for a spoken hook. For sustained melody, render this line with a singer or a score-driven singing voice.',
    'source_unverified': 'Check whether the intended source can sing the line at the written pitch and duration.',
    'range_unknown': 'Audition the extremes dry or supply the singer’s comfortable MIDI range.',
    'outside_range': 'Compare a key change for the whole arrangement, preserving the intervals.',
    'span_too_wide': 'No key fits. Revoice the outlier, split the line or choose a singer with a wider usable range.',
    'short_syllable': 'Check consonant clarity. Move the onset earlier or borrow time from the previous vowel.',
    'high_hold': 'Compare the exposed sustain dry and lightly processed. Try a lower key if it breaks up.',
    'long_phrase': 'Try a breath before a pickup or at a clause boundary.',
}


def _number(n):
    return type(n) in (int, float)


def _pitch(n):
    return type(n) is int and 0 <= n <= 127


def plan(q):
    """Input syllables [[quarter beat, beats long, MIDI note, UTF-8 lyric], ...].
    A rest is a gap. Suggested shifts are advisory and never applied to the score.
    """
    if not isinstance(q, dict):
        raise ValueError("expected a vocal part")
    bpm, rows = q.get('bpm', 120), q.get('syllables')
    limits, source = q.get('range'), q.get('source', '')
    if not _number(bpm) or not 4 <= bpm <= 1000:
        raise ValueError("bpm must be 4..1000")
    if not isinstance(rows, list) or not rows or not isinstance(source, str):
        raise ValueError("need syllables and an optional source string")
    flags = set()
    source = source.strip().lower().replace('_', '-')
    if source in ('tts', 'speech', 'spoken', 'text-to-speech', 'spoken-word'):
        flags.add('speech_as_singing')
    elif source not in ('singing', 'singer', 'recorded-singing', 'diffsinger'):
        flags.add('source_unverified')
    if limits is None:
        flags.add('range_unknown')
    elif not (isinstance(limits, list) and len(limits) == 2 and
              all(map(_pitch, limits)) and limits[0] <= limits[1]):
        raise ValueError("range must be [lowest, highest] MIDI pitches")
    tempo = round(60_000_000/bpm)
    sec = tempo/(1_000_000*PPQ)
    notes, timing, holds = [], [], []
    prior = phrase = 0
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != 4:
            raise ValueError("syllables require [beat, duration, pitch, lyric]")
        start, length, pitch, word = row
        if not (_number(start) and 0 <= start <= 0xfffffff/PPQ and
                _number(length) and 0 < length <= 0xfffffff/PPQ and _pitch(pitch)
                and isinstance(word, str) and word.strip()):
            raise ValueError("invalid syllable timing, pitch or text")
        a, b = round(start*PPQ), round((start+length)*PPQ)
        if a < prior or b <= a or b > 0xfffffff:
            raise ValueError("use ordered non-overlapping syllables of at least one tick within 28-bit timeline")
        rest, duration = (a-prior)*sec, (b-a)*sec
        if not phrase or rest >= .25:
            phrase += 1
            onset = a
            attack = 'entry'
        else:
            attack = 'legato' if rest < .04 else 'detached'
        if (b-onset)*sec > 8:
            flags.add('long_phrase')
        if duration < .11:
            flags.add('short_syllable')
        velocity = 79 + 7*(attack == 'entry') + 4*(a % PPQ == 0) + 5*(duration >= .45)
        notes.append([a/PPQ, (b-a)/PPQ, pitch, velocity])
        item = dict(lyric=word, at_s=round(a*sec, 6), end_s=round(b*sec, 6),
                    phrase=phrase, attack=attack)
        if duration >= .45:
            # Keep consonants near note edges out of the first diagnostic pass.
            item['hold_index'] = len(holds)
            holds.append([round(a*sec+.10, 6), round(b*sec-.12, 6)])
            if limits and pitch >= limits[1]-2:
                flags.add('high_hold')
        timing.append(item)
        prior = b

    pitches = [n[2] for n in notes]
    shift = None
    if limits:
        lower, upper = limits[0]-min(pitches), limits[1]-max(pitches)
        if lower > upper:
            flags.add('span_too_wide')
        else:
            shift = max(lower, min(0, upper))
            if shift:
                flags.add('outside_range')
    return dict(ppq=PPQ, tempo_us=tempo, notes=notes, timing=timing, holds=holds,
                suggested_shift=shift, issues=sorted(flags), hints=[_HINTS[f] for f in sorted(flags)],
                scope='One line, notes in beats. Align hold windows to actual vowels in the dry stem before checking. Rendering may add latency or change phoneme timing.')


def _delta(n):
    if not 0 <= n <= 0xfffffff:
        raise ValueError("MIDI length exceeds four bytes")
    data = [n & 127]
    while n >= 128:
        n >>= 7
        data.append(128 | (n & 127))
    return bytes(reversed(data))


def write_midi(q, path):
    """New type 0 SMF. Lyric events use UTF-8. Some editors need explicit charset."""
    p = plan(q)
    data = bytearray(b'\x00\xff\x51\x03' + p['tempo_us'].to_bytes(3, 'big'))
    prior = 0
    for (start, duration, pitch, velocity), item in zip(p['notes'], p['timing']):
        word = item['lyric'].encode('utf-8')
        a, n = round(start*PPQ), round(duration*PPQ)
        data += _delta(a-prior) + b'\xff\x05' + _delta(len(word)) + word
        data += bytes([0, 0x90, pitch, velocity]) + _delta(n) + bytes([0x80, pitch, 0])
        prior = a+n
    data += b'\x00\xff\x2f\x00'
    header = pack('>4sIHHH4sI', b'MThd', 6, 0, 1, PPQ, b'MTrk', len(data))
    with Path(path).open('xb') as stream:
        stream.write(header + data)
    return dict(path=str(path), ppq=PPQ, syllables=len(p['notes']),
                tempo_us=p['tempo_us'], issues=p['issues'])
