"""AI-only phoneme scheduling and optional local non-neural text speech import."""
import json,pathlib,subprocess,tempfile,shutil,sys,wave
PHONES="A E I O U AE AH UH M N NG L R W Y S SH F H Z V TH P T K B D G CH J SIL".split()
VOWELS=set(PHONES[:8]);SONORANT=set(PHONES[8:15]);STOPS=set(PHONES[22:28])
def track(syllables,id="vocal",patch=None):
    """[frame,duration, MIDI,velocity,[symbols]] -> score track; no language guess."""
    notes=[];phones=[];end=0
    for s in syllables:
        if not isinstance(s,list) or len(s)!=5:raise ValueError("syllable: [frame,duration,note,vel,[phones]]")
        at,dur,note,vel,ph=s
        if not all(type(x) is int for x in (at,dur,note,vel)) or at<end or dur<32 or not 0<=note<=127 or not 1<=vel<=127 or not isinstance(ph,list) or not ph or any(x not in PHONES for x in ph) or dur<32*len(ph):raise ValueError("invalid syllable or overlapping articulation")
        # Consonants use bounded onset duration; vowels take the remaining time.
        weights=[6 if x in VOWELS else 2 if x in SONORANT else 1 for x in ph];total=sum(weights);offset=0
        for sym,w in zip(ph,weights):
            phone_at=at+round(offset*dur/total)
            if phones and (phone_at+31)//32<=(phones[-1][0]+31)//32:raise ValueError("phone control-block collision; increase syllable duration")
            phones.append([phone_at,sym]);offset+=w
        notes.append([at,dur,note,vel]);end=at+dur
    return {"id":id,"engine":"phoneme","notes":notes,"phonemes":phones,"adsr":[4,60,850,45],**({"patch":patch} if patch is not None else {})}
def speech(text,dest,voice="slt"):
    """Optional FFmpeg/libflite adapter; output WAV is caller-owned generated asset."""
    if not isinstance(text,str) or not 0<len(text)<=5000 or "\x00" in text:raise ValueError("text range")
    if voice not in {"kal","kal16","awb","rms","slt"}:raise ValueError("unsupported local Flite voice")
    exe=shutil.which("ffmpeg")
    if not exe:raise ValueError("optional ffmpeg/libflite unavailable")
    dest=pathlib.Path(dest).resolve()
    if dest.exists():raise ValueError("destination already exists")
    with tempfile.TemporaryDirectory() as d:
        root=pathlib.Path(d);(root/"text.txt").write_text(text)
        p=subprocess.run([exe,"-v","error","-nostdin","-f","lavfi","-i",f"flite=textfile=text.txt:voice={voice}","-ar","44100","-ac","1","-c:a","pcm_s16le",str(root/"speech.wav")],cwd=root,capture_output=True,text=True,timeout=60)
        if p.returncode:raise ValueError("Flite unavailable or failed: "+p.stderr[-1000:])
        with wave.open(str(root/"speech.wav"),"rb") as w:frames=w.getnframes()
        with dest.open("xb") as f:f.write((root/"speech.wav").read_bytes())
    return {"file":str(dest),"frames":frames,"sample_rate":44100,"source":"local Flite stock voice","language":"English","voice":voice}
if __name__=="__main__":
    try:
        cmd=sys.argv[1]
        if cmd=="speech":out=speech(pathlib.Path(sys.argv[2]).read_text(),sys.argv[3],sys.argv[4] if len(sys.argv)>4 else "slt")
        elif cmd=="track":out=track(json.loads(pathlib.Path(sys.argv[2]).read_text()))
        else:raise ValueError("voice.py speech TEXT_FILE NEW_WAV [VOICE] | track SYLLABLES.json")
        print(json.dumps(out))
    except Exception as e:print(json.dumps({"error":str(e)}),file=sys.stderr);sys.exit(1)
