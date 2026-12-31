"""Conservative low-to-high voicings. Fingering estimates never retag samples."""
from collections import defaultdict
from functools import lru_cache
from itertools import combinations
import re


def _shapes(chord, tuning):
    # Search non-crossing voicings. Muted strings may sit under a barre.
    for indices in combinations(range(len(tuning)), len(chord)):
        shape = [-1] * len(tuning)
        for i, pitch in zip(indices, chord):
            shape[i] = pitch - tuning[i]
        if any(not 0 <= shape[i] <= 24 for i in indices):
            continue
        held = {f for f in shape if f > 0}
        span = max(held, default=0) - min(held, default=0)
        if span > 4:
            continue
        fingers = 0
        for fret in held:
            barre = False
            for f in shape:
                if 0 <= f < fret:
                    barre = False
                if f == fret and not barre:
                    fingers += 1
                    barre = True
        if fingers <= 4:
            skips = indices[-1] - indices[0] + 1 - len(indices)
            cost = 6 * skips + 2 * span + fingers + max(held, default=0) * .35
            yield tuple(shape), cost


def _route(chords, shapes):
    # Dynamic programming over positions. A failed shape breaks the phrase.
    costs = {(): 0}
    steps = []
    for chord in chords:
        nxt = {}
        back = {}
        for shape, penalty in shapes(chord) or [((), 0)]:
            def transition(prev):
                motion = sum(abs(a-b) if min(a,b) >= 0 else 2 * (a != b)
                             for a,b in zip(prev,shape))
                return costs[prev] + .7 * motion
            best = min(costs, key=transition)
            nxt[shape] = penalty + transition(best)
            back[shape] = best
        costs = nxt
        steps.append(back)
    last = min(costs, key=costs.get)
    out = []
    for back in reversed(steps):
        out.append(last)
        last = back[last]
    return out[::-1]


def _asset(r):
    return (r.get("path", r.get("source")), r.get("start", 0), r.get("end"))


def _label(r):
    # Compare literal labels only. Physical numbering can run either way.
    path = re.split(r"[/\\]", str(_asset(r)[0]))[-1]
    m = re.search(r"(?:^|[_-])s(\d+)(?:[._-]|$)", path, re.I)
    return str(r.get("recorded_string", m[1] if m else ""))


def _window(r):
    a,b = r.get("velocity", (1,127))
    if "xf_in" in r:
        x,y = r["xf_in"]
        a = max(a, x + (x != y))
    if "xf_out" in r:
        x,y = r["xf_out"]
        b = min(b, y - (x != y))
    return a,b


def _bank(regions, pitches, art, issues):
    result = {}
    for p in pitches:
        rows = [r for r in regions if r.get("articulation","default") == art
                and r.get("key",[0,127])[0] <= p <= r.get("key",[0,127])[1]]
        attacks = [r for r in rows if r.get("trigger","attack") == "attack"]
        windows = [(_window(r),r) for r in attacks]
        sets = set()
        rr = []
        labels = set()
        for v in {1} | {k for (a,b),_ in windows for k in (a,b+1) if 1 <= k <= 127}:
            active = [r for (a,b),r in windows if a <= v <= b]
            if not active:
                continue
            sets.add(frozenset(map(_asset,active)))
            labels.update(map(_label,active))
            groups = defaultdict(dict)
            for r in active:
                if "rr" in r:
                    g,i,n = r["rr"]
                    groups[g,n].setdefault(i,set()).add(_asset(r))
            for (_,n),choices in groups.items():
                if len(choices) != n:
                    issues.add("incomplete_round_robin")
            rr.append(max((len({frozenset(x) for x in choices.values()})
                           for choices in groups.values()), default=1))
        if len(sets) == 1:
            issues.add("single_velocity_layer")
        if len(rows) == len(attacks) and attacks:
            issues.add("no_recorded_release")
        if "" in labels:
            issues.add("recorded_string_unknown")
        result[str(p)] = dict(velocity_sets=len(sets), min_rr=min(rr,default=0),
                              recorded_strings=sorted(labels-{""}),
                              release=len(rows)>len(attacks))
    return result


def plan(part):
    """chords are MIDI pitches. notes use beats. strings index tuning from zero."""
    tuning = part.get("tuning",[40,45,50,55,59,64])
    chords = part["chords"]
    step = part.get("beats_per_chord",2)
    bpm = part.get("bpm",120)
    if not (isinstance(tuning,list) and 1 <= len(tuning) <= 8 and
            all(type(p) is int and 0 <= p <= 127 for p in tuning)
            and all(a<b for a,b in zip(tuning,tuning[1:]))):
        raise ValueError("tuning needs 1..8 ascending MIDI pitches")
    if not (isinstance(chords,list) and 1 <= len(chords) <= 256 and
            all(isinstance(c,list) and 1 <= len(c) <= 12 and
                all(type(p) is int and 0 <= p <= 127 for p in c) for c in chords)):
        raise ValueError("expected 1..256 chords of 1..12 MIDI pitches")
    if not all(type(x) in (int,float) and lo <= x <= hi
               for x,lo,hi in [(step,.0625,64),(bpm,20,400)]):
        raise ValueError("beats_per_chord or bpm outside bounds")
    chords = [tuple(sorted(c)) for c in chords]
    regions = part.get("regions")
    if regions is not None and (not isinstance(regions,list) or len(regions)>4096):
        raise ValueError("expected at most 4096 regions")
    art = part.get("articulation","default")
    issues = set()
    pitches = sorted(set().union(*chords))
    stats = _bank(regions,pitches,art,issues) if regions is not None else {}
    if regions is None:
        issues.add("bank_unchecked")

    @lru_cache(512)
    def shapes(chord):
        return list(_shapes(chord,tuning))

    @lru_cache(4096)
    def active(p,v):
        return [r for r in regions if r.get("articulation","default")==art
                and r.get("key",[0,127])[0] <= p <= r.get("key",[0,127])[1]
                and r.get("trigger","attack")=="attack" and _window(r)[0] <= v <= _window(r)[1]]

    route = _route(chords,shapes)
    notes,strings,conflicts,alternatives = [],[],[],[]
    seen = set()
    for j,(chord,shape) in enumerate(zip(chords,route)):
        if not shape:
            issues.add("no_standard_shape")
        stroke = [(s,tuning[s]+f) for s,f in enumerate(shape) if f>=0]
        if j%2:
            stroke.reverse()
        lag = min(.009*bpm/60, .3*step/max(1,len(stroke)-1))
        used = defaultdict(list)
        for k,(s,p) in enumerate(stroke):
            v = (102,78,96,83)[j%4] - 2*k
            notes.append([round(j*step+k*lag,7),round(.92*step-k*lag,7),p,v])
            strings.append(s)
            if regions is None:
                continue
            rows = active(p,v)
            if not rows:
                issues.add("uncovered_attack")
                continue
            if p in seen and stats[str(p)]["min_rr"] < 2:
                issues.add("repeated_without_round_robin")
            seen.add(p)
            tags = set(map(_label,rows))
            if len(tags)==1 and "" not in tags:
                used[tags.pop()].append(p)
        collisions = {s:ps for s,ps in used.items() if len(ps)>1}
        if collisions:
            conflicts.append(dict(chord=j,recorded=collisions))
            issues.add("recorded_string_conflict")
        if not shape or collisions or any(stats.get(str(p),{}).get("velocity_sets")==1 for p in chord):
            # Try a thinner voicing. Keep bass and every pitch class.
            pcs = {p%12 for p in chord}
            if len(pcs) <= len(tuning):
                for alt in combinations(chord,len(pcs)):
                    if alt == chord or alt[0]!=chord[0] or {p%12 for p in alt}!=pcs:
                        continue
                    if regions is not None:
                        tags = [stats[str(p)]["recorded_strings"] for p in alt]
                        if any(stats[str(p)]["velocity_sets"] < 2 for p in alt) or any(
                                set(a)&set(b) for a,b in combinations(tags,2)):
                            continue
                    if shapes(alt):
                        alternatives.append(dict(chord=j,pitches=list(alt)))
                        break
    return dict(notes=notes, strings=strings, issues=sorted(issues), coverage=stats,
                positions=[[None if x<0 else x for x in s] for s in route],
                conflicts=conflicts, alternatives=alternatives)
