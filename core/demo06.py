"""Reproducible original electronic sample/vocal integration demo; no bundled assets."""
import pathlib,sys,math,json,copy
import audio,graph,instrument as ins,sample_tools,demo_score
def make(out):
    out=pathlib.Path(out).resolve();out.mkdir(parents=True,exist_ok=False)
    # Generate stereo tuned percussion and synthetic sung source independently.
    sample=out/"generated-pluck.wav";fs=44100
    data=[]
    for i in range(15435):
        t=i/fs;env=min(1,t/.002)*math.exp(-13*t)
        for det in (0,0.006):
            data.append(round(10000*env*(math.sin(2*math.pi*261.626*(1+det)*t)+.32*math.sin(2*math.pi*525*t)*math.exp(-20*t))))
    sample_tools.write(sample,data,2,fs)
    score=demo_score.make();f=demo_score.f;length=score["duration_frames"]
    v=copy.deepcopy(score["tracks"][-1]);vscore={"schema":ins.SCHEMA_VERSION,"sample_rate":fs,"duration_frames":length,"tracks":[v]}
    ins.render(vscore,out/"vocal-source")
    raw=graph.arr((out/"vocal-source"/"stem-00.raw").read_bytes())
    vox=out/"generated-vocal.wav";sample_tools.write(vox,[max(-32768,min(32767,x)) for x in raw],1,fs)
    score["tracks"].pop()
    nodes=score["graph"]["nodes"]
    nodes[:0]=[{"id":"plucksrc","op":"audio","path":str(sample)},
               {"id":"voxsrc","op":"audio","path":str(vox)},
               {"id":"vocal","op":"warp","source":"voxsrc","frames":length,"map":[[0,0],[f(8),f(8.1)],[length,len(raw)]],"pitch":[[0,0],[f(8),0],[f(12),2],[length,0]],"formant":.8},
               {"id":"plucks","op":"sampler","frames":length,"regions":[{"source":"plucksrc","root":60,"attack":32,"release":1024},{"source":"plucksrc","root":60,"reverse":True,"velocity":[95,127],"gain_db":-9,"pan":-.5}],"notes":[{"at":f(b+.25),"length":f(.32),"pitch":p,"velocity":v,"expression":[[0,0,1,-.3],[f(.30),1.5,0.5,.3]]} for b,p,v in [(0,72,110),(2,67,90),(4,75,100),(6,70,90),(8,79,110),(10,74,90),(12,77,100),(14,72,105)]]}]
    for n in nodes:
        if n["id"]=="bus":n["inputs"].append({"source":"plucks","gain_db":-11})
    nodes[-1]={"id":"master","op":"mastering","source":"bus","target_lufs":-15,"peak_db":-1}
    return ins.render(score,out/"mix",True,san=True)
if __name__=="__main__":print(json.dumps(make(sys.argv[1]),indent=2))
