"""Deterministic symbolic music primitives. Knowledge is guidance, not constraints."""
import json,pathlib,math,sys
from fractions import Fraction
ROOT=pathlib.Path(__file__).resolve().parent;FS=44100
def knowledge():return json.loads((ROOT/"music-knowledge.json").read_text())
def scale(root,mode,low=0,high=127):
    if type(root) is not int or not 0<=root<=127 or not 0<=low<=high<=127:raise ValueError("pitch range")
    iv=knowledge()["scales"][mode];return [n for n in range(low,high+1) if (n-root)%12 in iv]
def chord(root,quality,inversion=0):
    notes=[root+x for x in knowledge()["chords"][quality]]
    if not 0<=inversion<len(notes):raise ValueError("inversion")
    for i in range(inversion):notes.append(notes.pop(0)+12)
    if not all(0<=n<=127 for n in notes):raise ValueError("chord range")
    return notes
def frame(beat,bpm):
    b=Fraction(str(beat));t=Fraction(str(bpm))
    if not 20<=t<=400 or b<0:raise ValueError("tempo/beat range")
    return round(b*60*FS/t)
def compile_beats(intent):
    """Absolute beat positions with rational strings, integer velocity, optional swing.
    No note creation or genre restriction: event content is supplied by the agent."""
    if set(intent)-{"bpm","beats","tracks","graph","tail_seconds","swing","humanize"}:raise ValueError("unknown beat score field")
    bpm=intent["bpm"];end=frame(intent["beats"],bpm);tail=float(intent.get("tail_seconds",1))
    sw=Fraction(str(intent.get("swing",0)))
    if not 0<=sw<=Fraction(1,2) or not math.isfinite(tail) or not 0<=tail<=10:raise ValueError("swing/tail range")
    def swing(b):
        n=Fraction(str(b));return n+sw/2 if n%1==Fraction(1,2) else n
    tracks=[]
    for t in intent["tracks"]:
        t=dict(t);notes=t.pop("beat_notes");t["notes"]=[]
        for at,dur,note,vel in notes:
            at2=swing(at);f=frame(at2,bpm);le=frame(at2+Fraction(str(dur)),bpm)-f
            if le<1 or f+le>end:raise ValueError("beat event outside score")
            t["notes"].append([f,le,note,vel])
        tracks.append(t)
    out={"schema":"ai-instrument.score/0.8","sample_rate":FS,"duration_frames":end+round(tail*FS),"tracks":tracks}
    if "humanize" in intent:out["humanize"]=intent["humanize"]
    if "graph" in intent:out["graph"]=intent["graph"]
    return out
if __name__=="__main__":
    try:
        cmd=sys.argv[1]
        if cmd=="knowledge":out=knowledge()
        elif cmd=="ideas":
            path=ROOT/"optional/producer/producer.py"
            if len(sys.argv)==2:
                out={"reflect":["What would I keep if everything else went quiet?","Where does the feel break?","What if one player left space there?"],
                     "if_stuck":"Try another take, check an authorized reference at matched level or look up one playing technique. Keep either take or neither.",
                     "tools":["instrument.py soundcheck SCORE.json","external_sounds.py list","instrument.py take","music.py acoustic","music.py knowledge","sample_sources.py search","meter.py"],
                     "optional":None}
                if path.is_file():
                    data=json.loads(path.with_name("moves.json").read_text())
                    out["optional"]={"ideas":list(data["paths"]),"moves":list(data["moves"]),"cli":"python3 optional/producer/producer.py"}
            else:
                if not path.is_file():raise ValueError("optional producer folder absent")
                import runpy
                out=runpy.run_path(str(path))["run"](["get"]+sys.argv[2:])
        elif cmd=="acoustic":out=json.loads((ROOT/"acoustic-knowledge.json").read_text())
        elif cmd=="scale":out=scale(int(sys.argv[2]),sys.argv[3],int(sys.argv[4]),int(sys.argv[5]))
        elif cmd=="chord":out=chord(int(sys.argv[2]),sys.argv[3],int(sys.argv[4]) if len(sys.argv)>4 else 0)
        elif cmd=="compile":out=compile_beats(json.loads(pathlib.Path(sys.argv[2]).read_text()))
        elif cmd=="roles":out=knowledge()["roles"][sys.argv[2]]
        else:raise ValueError("music.py knowledge|ideas [KEYS...]|acoustic|scale ROOT MODE LOW HIGH|chord ROOT QUALITY [INVERSION]|compile INTENT.json|roles ROLE")
        print(json.dumps(out,separators=(",",":")))
    except Exception as e:print(json.dumps({"error":str(e)}),file=sys.stderr);sys.exit(1)
