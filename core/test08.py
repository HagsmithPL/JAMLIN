"""0.8 deterministic performance transformations. Generated fixtures, no network."""
from copy import deepcopy
from pathlib import Path
import json, sys, tempfile
import humanize as h, instrument as ins, test04

def test(build=False):
    if build:ins.build(True)
    checks=[]
    def check(name,fn):
        try:checks.append({"id":"feel."+name,"pass":True,"evidence":fn()})
        except Exception as e:checks.append({"id":"feel."+name,"pass":False,"error":type(e).__name__+" "+str(e)})
    def score(notes):
        return dict(schema="ai-instrument.score/0.8",sample_rate=44100,duration_frames=19000,
                    tracks=[dict(id="a",engine="analog",notes=notes,adsr=[3,10,800,30])])
    s=score([[2020,2100,60,85],[2020,1900,65,98],[5300,2600,60,77],[9841,3000,61,84]])
    def notes(x,i=0):return x["tracks"][i]["notes"]
    def bypass():
        y=h.apply(dict(s,humanize=0));assert y==s==h.apply(s)
        notes(y)[0][0]=0;assert notes(s)[0][0]==2020
        assert h.apply(dict(s,humanize=.5))==h.apply(dict(s,humanize={}))
        return "detached copy, zero bypass and scalar shorthand"
    check("bypass",bypass)
    def stable():
        x=dict(s,humanize=dict(seed=123,amount=.9));a=h.apply(x)
        assert a==h.apply(x) and a!=s and a!=h.apply(dict(s,humanize=dict(seed=124,amount=.9)))
        assert notes(a)[0][0]==notes(a)[1][0]
        y=deepcopy(x);notes(y).reverse();assert notes(h.apply(y))==notes(a)[::-1]
        assert [n[1:3] for n in notes(a)]==[n[1:3] for n in notes(s)]
        return notes(a)
    check("deterministic_chords",stable)
    def grouping():
        x=deepcopy(s)
        for k in ("b","c","d"):x["tracks"].append(dict(x["tracks"][0],id=k))
        x["humanize"]={"parts":{"c":{"group":"solo"},"d":{"amount":0}}}
        y=h.apply(x);assert notes(y)==notes(y,1)!=notes(y,2) and notes(y,3)==notes(s)
        assert all(abs(a[0]-b[0])<=171 and abs(a[3]-b[3])<=3 for a,b in zip(notes(y),notes(s)))
        return "linked, separated and locked parts"
    check("groups_and_lock",grouping)
    def strength():
        x=dict(s,humanize={"amount":.5,"timing_ms":0,"velocity":0,"parts":{"a":{"amount":.5,"offset_ms":20}}})
        v=notes(h.apply(x));assert all(b[0]-a[0]==224 and b[1:]==a[1:] for a,b in zip(notes(s),v))
        return "5 ms offset rounded to 7 native blocks"
    check("strength_and_offset",strength)
    def guard():
        x=score([[t,1 if t%2 else 2,60,127 if t%2 else 1] for t in range(0,500,2)])
        notes(x).append([17541,19,60,120]);x["humanize"]=dict(timing_ms=40,velocity=30,gate=.3,amount=1)
        for i in range(24):
            x["humanize"]["seed"]=i;v=notes(h.apply(x))
            assert all(a[0]+a[1]<=b[0] for a,b in zip(v,v[1:]))
            assert all(n[0]>=0 and n[1]>0 and 1<=n[3]<=127 for n in v)
            assert v[-1][0]+max(v[-1][1],32)<=32*(h.block(19000)-h.block(1323)-2)
        return "24 seeds, dense same-pitch and timeline boundaries"
    check("dense_boundaries",guard)
    def expression():
        ex=[[0,0,1000],[34,1,800],[63+32,0,550]]
        x=score([dict(at=3200,length=95,pitch=57,velocity=90,expression=ex),
                 dict(at=1,length=1,pitch=60,velocity=99,expression=[[0,0,990],[1,2,990]])])
        desc=ins.describe()
        for i in range(12):
            x["humanize"]=dict(amount=1,gate=.3,seed=i);y,text=ins.prepare(x,desc)
            assert notes(y)[0]["expression"]==ex and notes(y)[0]["length"]>=95
        return "unchanged knots, native release and block guards"
    check("native_expression",expression)
    def invalid():
        cases=[None,False,-.01,1.01,float("nan"),{"amount":True},{"bad":1},{"seed":1.5},{"velocity":1.1},
               {"timing_ms":41},{"gate":.31},{"parts":{"missing":{}}},{"parts":{"a":{"group":""}}},
               {"parts":{"a":{"offset_ms":-51}}},{"parts":{"a":{"seed":3}}}]
        for bad in cases:
            try:h.apply(dict(s,humanize=bad))
            except ValueError:continue
            raise AssertionError(str(bad))
        return len(cases)
    check("strict_controls",invalid)
    def render():
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);test04.make_fixture(p)
            n=[[2020,1800,60,85],[6200,1700,60,85]]
            g=[dict(id="wav",op="audio",path=str(p/"sample.wav")),
               dict(id="sam",op="sampler",notes=n,frames=19000,regions=[dict(source="wav",release=120)]),
               dict(id="sf",op="soundfont",notes=n,frames=19000,path=str(p/"fixture.sf2"),release=210),
               dict(id="perf",op="performance",notes=n,frames=19000,regions=[dict(source="wav",velocity=[85,85])]),
               dict(id="plucked",op="strings",notes=[dict(at=2020,length=3200,pitch=60,velocity=84,string=0)],frames=19000,tuning=[55]),
               dict(id="out",op="mix",inputs=[{"source":q,"gain_db":-16} for q in ["a","sam","sf","perf","plucked"]])]
            x=dict(s,graph={"nodes":g,"output":"out"});original=deepcopy(x)
            hashes=[]
            for label,score_ in [("off",x),("zero",dict(x,humanize=0)),("on",dict(x,humanize=dict(amount=1,seed=19,gate=.2)))]:
                result=ins.render(score_,p/label)
                assert result["graph"]["meter"]["peak_dbfs"]>-80
                hashes.append(ins.digest(p/label/"master.raw"))
            assert hashes[0]==hashes[1]!=hashes[2] and original==x
            take=json.loads((p/"on/take.json").read_text())
            assert take==h.apply(score_) and all(t["notes"][0][0]==notes(take)[0][0] for t in take["graph"]["nodes"][1:4])
            assert take["graph"]["nodes"][4]["notes"][0]["at"]==notes(take)[0][0]
            ins.render(take,p/"replay");assert ins.digest(p/"replay/master.raw")==hashes[2]
            return {"off_equals_zero":True,"take_replays_exactly":True,"sha256":hashes[2]}
    check("mixed_render_replay",render)
    return dict(schema="ai-instrument.test/0.8",checks=checks,check_count=len(checks),pass_count=sum(c["pass"] for c in checks),passed=all(c["pass"] for c in checks))
if __name__=="__main__":
    r=test("--build" in sys.argv);print(json.dumps(r,indent=2));sys.exit(not r["passed"])
