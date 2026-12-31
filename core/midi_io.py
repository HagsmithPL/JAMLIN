"""Bounded SMF type 0/1 note and tempo interchange. Local authorized files only."""
import pathlib,struct,sys,json,collections,bisect,math
FS=44100
def need(ok,m):
    if not ok:raise ValueError(m)
def vlq(n):
    need(type(n)is int and 0<=n<=0xfffffff,"MIDI delta")
    a=[n&127];n>>=7
    while n:a.append(128|(n&127));n>>=7
    return bytes(reversed(a))
def read(path):
    path=pathlib.Path(path);need(14<=path.stat().st_size<=16*1024*1024,"MIDI size")
    b=path.read_bytes();need(b[:4]==b'MThd',"MIDI header")
    h=struct.unpack_from(">I",b,4)[0];need(6<=h<=4096 and h+8<=len(b),"MIDI header size")
    fmt,nt,ppq=struct.unpack_from(">HHH",b,8);need(fmt in (0,1) and 1<=nt<=128 and (fmt==1 or nt==1) and 1<=ppq<32768,"MIDI format/SMPTE unsupported")
    cursor=8+h;events=[];tempos=[(0,500000)];names={};programs={};dropped=0;count=0
    for track in range(nt):
        need(cursor+8<=len(b) and b[cursor:cursor+4]==b'MTrk',"MIDI track")
        size=struct.unpack_from(">I",b,cursor+4)[0];i=cursor+8;end=i+size;need(end<=len(b),"MIDI track bounds");cursor=end
        tick=0;running=0;held=collections.defaultdict(collections.deque)
        def byte():
            nonlocal i
            need(i<end,"truncated MIDI");v=b[i];i+=1;return v
        def var():
            n=0
            for _ in range(4):
                v=byte();n=(n<<7)|(v&127)
                if v<128:return n
            raise ValueError("MIDI variable length")
        while i<end:
            count+=1;need(count<=500000,"MIDI event budget");tick+=var();need(tick<=0xffffffff,"tick budget")
            status=byte()
            if status<128:need(0x80<=running<=0xef,"MIDI running status");i-=1;status=running
            if status==0xff:
                running=0;typ=byte();n=var();need(i+n<=end,"meta bounds");data=b[i:i+n];i+=n
                if typ==0x2f:break
                if typ==0x51:
                    need(n==3,"tempo size");q=int.from_bytes(data,"big");need(10000<=q<=60000000,"tempo range");tempos.append((tick,q))
                if typ==3:names[str(track)]=data.decode('utf-8',errors='replace')[:120]
            elif status in (0xf0,0xf7):
                running=0;n=var();need(i+n<=end,"sysex bounds");i+=n
            else:
                need(0x80<=status<=0xef,"unsupported status");running=status;kind=status>>4;ch=status&15;a=byte();c=byte() if kind not in (12,13) else 0
                need(a<128 and c<128,"MIDI data byte")
                if kind==9 and c:held[ch,a].append((tick,c))
                elif kind==8 or kind==9:
                    if held[ch,a]:
                        start,vel=held[ch,a].popleft()
                        if tick>start:events.append([track,ch,start,tick,a,vel]);need(len(events)<=30000,"MIDI note budget")
                    else:dropped+=1
                elif kind==12:programs[f"{track}:{ch}"]=a
        dropped+=sum(map(len,held.values()))
    tempo=dict(tempos);ts=sorted(tempo);timeline=[0.]
    for a,z in zip(ts,ts[1:]):timeline.append(timeline[-1]+(z-a)*tempo[a]/(1e6*ppq))
    def frame(t):
        k=bisect.bisect_right(ts,t)-1;return round((timeline[k]+(t-ts[k])*tempo[ts[k]]/(1e6*ppq))*FS)
    notes=[]
    for track,ch,a,z,p,v in sorted(events,key=lambda x:(x[2],x[0],x[1],x[4])):
        aa,zz=frame(a),frame(z);need(zz<=FS*300,"MIDI duration exceeds instrument");notes.append({"track":track,"channel":ch,"at":aa,"length":max(1,zz-aa),"pitch":p,"velocity":v})
    return {"schema":"ai-instrument.midi-notes/0.10","sample_rate":FS,"ppq":ppq,"tempo_map":[[t,tempo[t]] for t in ts],"track_names":names,"programs":programs,"notes":notes,"unmatched_events":dropped,"qualification":"Notes and tempo only; sustain/controller, bend and program changes not replayed. Local authorized file only."}
def score(data,engine="analog",mapping=None):
    import instrument
    groups=collections.defaultdict(list)
    for n in data["notes"]:groups[(n["track"],n["channel"])].append([n["at"],n["length"],n["pitch"],n["velocity"]])
    need(1<=len(groups)<=16,"MIDI group budget")
    tracks=[];duration=0
    for (t,c),notes in sorted(groups.items()):
        # Imported MIDI can violate native voice limits. Preserve notes, reject on rendering rather than silently dropping.
        id=f"t{t}c{c}";en=(mapping or {}).get(id,"drum" if c==9 else engine)
        tracks.append({"id":id,"engine":en,"notes":notes,"adsr":[5,100,700,80]});duration=max(duration,max(a+l for a,l,_,_ in notes))
    s={"schema":"ai-instrument.score/0.8","sample_rate":FS,"duration_frames":duration+FS,"tracks":tracks}
    instrument.compile_score(s,instrument.describe());return s
def write(score,path,bpm=120):
    need(20<=bpm<=400,"MIDI BPM");ppq=960;tempo=round(60e6/bpm);tracks=score["tracks"];need(1<=len(tracks)<=16,"MIDI native tracks")
    def tick(f):return round(f*ppq*bpm/(60*FS))
    def chunk(events):
        prev=0;data=bytearray()
        for t,_,ev in sorted(events,key=lambda x:(x[0],x[1])):
            data+=vlq(t-prev)+ev;prev=t
        data+=b'\x00\xff\x2f\x00';return b'MTrk'+struct.pack(">I",len(data))+data
    tb=[chunk([(0,0,b'\xff\x51\x03'+tempo.to_bytes(3,'big'))])]
    for i,tr in enumerate(tracks):
        ch=9 if tr["engine"]=="drum" else i if i<9 else (i+1)%16
        title=tr["id"].encode()[:120];events=[(0,-1,b'\xff\x03'+vlq(len(title))+title)]
        # MIDI note-on/off does not distinguish overlapping same-channel/same-key voices.
        for n in tr["notes"]:
            a,l,p,v=[n[k] for k in ("at","length","pitch","velocity")] if isinstance(n,dict) else n
            start=tick(a);end=max(start+1,tick(a+l));events.extend([(start,1,bytes([0x90|ch,p,v])),(end,0,bytes([0x80|ch,p,0]))])
        tb.append(chunk(events))
    with pathlib.Path(path).open("xb") as f:f.write(b'MThd'+struct.pack(">IHHH",6,1,len(tb),ppq)+b''.join(tb))
    return {"path":str(path),"tracks":len(tracks),"bpm":bpm,"ppq":ppq,"qualification":"Notes only, native patch/FX graph/automation not representable in SMF."}
if __name__=="__main__":
    try:
        cmd=sys.argv[1]
        if cmd=="read":r=read(sys.argv[2])
        elif cmd=="score":r=score(read(sys.argv[2]),sys.argv[3] if len(sys.argv)>3 else "analog")
        elif cmd=="write":r=write(json.loads(pathlib.Path(sys.argv[2]).read_text()),sys.argv[3],float(sys.argv[4]) if len(sys.argv)>4 else 120)
        else:raise ValueError("midi_io.py read FILE | score FILE [ENGINE] | write SCORE NEW.mid [BPM]")
        print(json.dumps(r,separators=(",",":")))
    except Exception as e:print(json.dumps({"error":str(e)}),file=sys.stderr);sys.exit(1)
