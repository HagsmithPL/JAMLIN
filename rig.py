"""Build two native 0.10 guitar scores using only caller-supplied local assets."""
from pathlib import Path
import wave

import fret


def _trim(name, source, db):
    if type(db) not in (int,float) or not -96 <= db <= 24:
        raise ValueError("trim must be -96..24 dB")
    return dict(id=name, op="mix", inputs=[dict(source=source, gain_db=db)])


def _path(path):
    if not isinstance(path, str) or not Path(path).is_file():
        raise ValueError("missing local asset")
    return str(Path(path).resolve())


def _score(q, plan):
    for flag in ("bank_unchecked","no_standard_shape","uncovered_attack","incomplete_round_robin"):
        if flag in plan["issues"]:
            raise ValueError(flag)
    fpb = 44100*60/q.get("bpm",120)
    frames = round(len(q["chords"])*q.get("beats_per_chord",2)*fpb + 44100)
    if frames > 44100*600:
        raise ValueError("native duration exceeds 600 seconds")
    art = q.get("articulation","default")
    notes = [dict(at=round(t*fpb),length=round(d*fpb),pitch=p,velocity=v,
                  string=s,articulation=art)
             for (t,d,p,v),s in zip(plan["notes"],plan["strings"])]
    strikes = {(n["pitch"],n["velocity"]) for n in notes}
    zones = []
    for r in q["regions"]:
        low,high = r.get("key",[0,127])
        lo,hi = fret._window(r)
        if r.get("articulation","default")!=art or not any(
                low<=p<=high and lo<=v<=hi for p,v in strikes):
            continue
        if "source" in r:
            raise ValueError("standalone rig requires path-backed regions")
        zone = dict(r, path=_path(r["path"]))
        zone.pop("recorded_string",None)
        zones.append(zone)
    nodes = [dict(id="di", op="performance", frames=frames, notes=notes, regions=zones),
             _trim("input","di",q.get("pre_db",-12))]
    if q.get("model"):
        model = _path(q["model"])
        if not model.lower().endswith(".nam"):
            raise ValueError("model must be a local .nam")
        nodes.append(dict(id="amp",op="nam",source="input",model=model))
    elif q.get("cab"):
        nodes.append(dict(id="amp",op="amp_model",source="input",drive=1.7,
                          stages=1,bias=.015,sag=.08,hp_hz=58,lp_hz=13500,
                          tone=-.12,bass_clean=.08,gain=.95,oversample=4))
    if q.get("cab"):
        path = _path(q["cab"])
        with wave.open(path,"rb") as w:
            if not (w.getnchannels() in (1,2) and 0 < w.getnframes() <= 4*w.getframerate()):
                raise ValueError("cab needs mono or stereo PCM WAV up to 4 s")
        nodes.extend([dict(id="ir",op="audio",path=path),
                      _trim("trim_ir","ir",q.get("cab_db",-16)),
                      dict(id="speaker",op="effect",source="amp",side="trim_ir",
                           effect="convolve",params=[0,0,0,32767])])
    return dict(schema="ai-instrument.score/0.8",sample_rate=44100,
                duration_frames=frames,tracks=[],graph=dict(nodes=nodes,output=nodes[-1]["id"]))


def pair(q):
    """Return (original score, reduced-doubling score, report). Missing sides are None."""
    model,cab,full = q.get("model"),q.get("cab"),q.get("amp_cab",False)
    if any(v is not None and (not isinstance(v,str) or not v) for v in (model,cab)):
        raise ValueError("model and cab must be nonempty local paths")
    if type(full) is not bool or full and (cab or not model):
        raise ValueError("amp_cab requires a model and excludes a second cabinet")
    if "sfz" in q and "regions" in q:
        raise ValueError("choose either sfz or regions")
    chain = ("nam_full" if full else "nam_cab" if model and cab else
             "nam_head" if model else "clean_cab" if cab else "di")
    report = dict(status="unrenderable",chain=chain,blocked={},
                  scope="Score plans only. Revoicing can change the top note. Match level and audition.",
                  pre_db=q.get("pre_db",-12))
    if model:
        report["requires"] = ["FFmpeg","AI_INSTRUMENT_NAM_RENDER"]
    if cab:
        report["cab_db"] = q.get("cab_db",-16)
    if "sfz" in q:
        import sfz
        try:
            q = dict(q,regions=sfz.load(_path(q["sfz"]))["regions"])
        except (ValueError,OSError) as e:
            report["blocked"]["bank"] = str(e)
            return None,None,report

    def build(side,item):
        p = fret.plan(item)
        report[side] = {k:v for k,v in p.items() if k not in ("strings","notes")}
        report[side]["chords"] = item["chords"]
        try:
            return _score(item,p)
        except (ValueError,OSError,EOFError,wave.Error) as e:
            report["blocked"][side] = str(e) or "invalid local audio"
            return None

    a = build("A",q)
    alt = list(q["chords"])
    for change in report["A"]["alternatives"]:
        alt[change["chord"]] = change["pitches"]
    b = None
    if alt == q["chords"]:
        report["blocked"]["B"] = "no_thinner_candidate"
    else:
        b = build("B",dict(q,chords=alt))
        report["cleared"] = sorted(set(report["A"]["issues"]) - set(report["B"]["issues"]))
        report["introduced"] = sorted(set(report["B"]["issues"]) - set(report["A"]["issues"]))
    report["status"] = "paired" if a and b else "only_a" if a else "only_b" if b else "unrenderable"
    return a,b,report
