"""Optional local monophonic note transcription and pitch confidence. No model bundled."""
import json,sys,math,pathlib,array,statistics,tempfile
import sample_tools,audio,graph
FS=44100
def mono(path,decoder="pcm"):
    # Native/explicit FFmpeg decoding of authorized local file; length bounded to two minutes.
    with tempfile.TemporaryDirectory() as td:
        raw=pathlib.Path(td)/"mono.raw";audio.decode(path,raw,decoder)
        if raw.stat().st_size>FS*120*8:raise ValueError("transcription <=120 seconds")
        x=graph.arr(raw.read_bytes())
    a=[(x[i]+x[i+1])*.5 for i in range(0,len(x),2)]
    # 15ms frame hop, ~64ms analysis window; gate and stable-pitch grouping.
    hop=FS*15//1000;win=FS*64//1000;frames=[];notes=[];active=[]
    def close():
        if len(active)<3:return
        p=round(statistics.median(v[1] for v in active));start=max(0,active[0][0]-hop//2);end=min(len(a),active[-1][0]+hop//2)
        if end>start:notes.append({"at":start,"length":end-start,"pitch":p,"velocity":max(1,min(127,round(110*math.sqrt(statistics.mean(v[3] for v in active))))),"confidence":round(statistics.mean(v[2] for v in active),4),"pitch_semitone":round(statistics.median(v[1] for v in active),3)})
    for i in range(0,len(a),hop):
        z=a[max(0,i-win//2):min(len(a),i+win//2)]
        rms=math.sqrt(sum(v*v for v in z)/max(1,len(z)))/32768
        f,c=sample_tools.pitch(z,FS) if rms>.008 else (None,0)
        p=69+12*math.log2(f/440) if f else None
        if p is not None and c>=.78 and 0<=p<=127:
            if active and abs(p-statistics.median(v[1] for v in active[-4:]))>.75:close();active=[]
            active.append((i,p,c,min(1,rms)))
        else:close();active=[]
    close()
    return {"schema":"ai-instrument.transcription/0.10","sample_rate":FS,"frames":len(a),"notes":notes,"qualification":"Monophonic confidence-gated autocorrelation; approximate timing/pitch, not polyphonic, no lyrics or exact performance reconstruction. Local authorized input only."}
def polyphonic(path):
    """Optional Basic Pitch installed separately; only local authorized audio."""
    source=audio.local(str(path))
    try:from basic_pitch.inference import predict
    except ImportError:raise ValueError("Optional Basic Pitch runtime/model not installed; use mono or install separately")
    _,_,events=predict(str(source))
    notes=[]
    for start,end,pitch,amp,bends in events:
        if 0<=start<end<=300 and 0<=pitch<=127:
            at=round(start*FS);length=max(1,round((end-start)*FS))
            notes.append({"at":at,"length":length,"pitch":int(pitch),"velocity":max(1,min(127,round(float(amp)*127)))})
    if len(notes)>30000:raise ValueError("note budget")
    return {"schema":"ai-instrument.transcription/0.10","backend":"external Basic Pitch","sample_rate":FS,"notes":notes,"qualification":"Estimated note events on local authorized audio; pitch bends and source separation not converted."}
if __name__=="__main__":
    try:
        if len(sys.argv) not in (2,3):raise ValueError("transcribe.py LOCAL_AUDIO [pcm|ffmpeg]")
        print(json.dumps(polyphonic(sys.argv[1]) if len(sys.argv)==3 and sys.argv[2]=="basic-pitch" else mono(sys.argv[1],sys.argv[2] if len(sys.argv)==3 else "pcm"),separators=(",",":")))
    except Exception as e:print(json.dumps({"error":str(e)}),file=sys.stderr);sys.exit(1)
