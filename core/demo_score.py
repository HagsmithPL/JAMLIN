"""Original short electronic integration probe, no reference-song material."""
import json,math
import music,voice,control
BPM=128
def f(b):return music.frame(b,BPM)
def make():
    beats=16;end=f(beats);kick=[];hat=[];clap=[];bass=[];lead=[];chord=[]
    for i in range(beats):
        kick.append([f(i),f(.18),36,115])
        hat.append([f(i+.5),f(.14),42,72+(i%4)*3])
        if i%4 in (1,3):clap.append([f(i),f(.12),39,96])
    for bar,root in enumerate([36,39,43,41]):
        for offset,p in [(.25,root),(.75,root+12),(1.5,root),(2.25,root+7),(3,root+12),(3.5,root)]:
            bass.append([f(4*bar+offset),f(.28),p,97])
    for start,pitches in [(0,[72,75,74,70]),(4,[67,70,77,75]),(8,[72,79,77,74]),(12,[70,72,75,67])]:
        for offset,p in zip([.5,1.25,2.5,3.25],pitches):lead.append([f(start+offset),f(.32),p,83])
    for bar,pitches in enumerate([[60,63,67],[63,67,70],[55,62,67],[53,60,65]]):
        for p in pitches:chord.append([f(bar*4),f(3.5),p,58])
    vocals=voice.track([[f(0.75),f(.7),60,92,["S","A"]],[f(1.55),f(.8),63,95,["M","A"]],[f(4.75),f(.8),67,90,["N","E","O"]],[f(6),f(.7),65,93,["N","I"]],[f(8.75),f(.7),60,92,["S","A"]],[f(9.55),f(.8),63,95,["M","A"]],[f(12.75),f(.8),65,93,["SH","I"]],[f(14),f(.9),60,94,["N","E","Y"]]],patch={"2":2,"3":65,"4":18,"5":32,"6":18})
    tracks=[{"id":"kick","engine":"drum","notes":kick,"adsr":[0,300,500,40]},
      {"id":"hats","engine":"drum","notes":hat,"adsr":[0,100,500,40]},
      {"id":"clap","engine":"drum","notes":clap,"adsr":[0,100,500,40]},
      {"id":"bass","engine":"creative","patch":{"0":9,"1":56,"2":100,"3":75,"4":58,"5":55},"notes":bass,"adsr":[2,100,750,80],"automation":control.lane(1,control.lfo(0,end,.38,37,91,step=512))},
      {"id":"lead","engine":"creative","patch":{"0":12,"1":72,"2":44,"3":48,"4":75,"5":90},"notes":lead,"adsr":[4,120,430,150]},
      {"id":"pad","engine":"creative","patch":{"0":11,"1":32,"5":55},"notes":chord,"adsr":[160,300,740,350]},vocals]
    targets=[[0,67],[f(1.55),70],[f(4.75),74],[f(6),72],[f(8.75),67],[f(9.55),70],[f(12.75),72],[f(14),67]]
    graph={"nodes":[{"id":"bassduck","op":"effect","source":"bass","effect":"dynamics","side":"kick","params":[1200,12500,0,32767]},
      {"id":"padchorus","op":"effect","source":"pad","effect":"chorus","params":[14500,7000,12000,19000],"automation":[[0,1,7000],[end-1,1,23000]]},
      {"id":"leadroom","op":"effect","source":"lead","effect":"room","params":[13000,17000,13000]},
      {"id":"voiceclean","op":"effect","source":"vocal","effect":"deess","params":[7000,2500,18000,32767]},
      {"id":"harmony","op":"effect","source":"voiceclean","effect":"tune","params":[0,32767,1400,32767],"targets":targets},
      {"id":"harmformant","op":"effect","source":"harmony","effect":"formant","params":[21000,12000,22000,32767],"automation":[[0,0,21000],[f(8),0,25000],[end-1,0,18500]]},
      {"id":"voiceecho","op":"effect","source":"voiceclean","effect":"stereo_delay","params":[6800,0,16000,16000],"automation":[[0,3,2500],[f(6),3,15000],[f(10),3,5000],[f(15),3,20000]]},
      {"id":"bus","op":"mix","inputs":[{"source":"kick","gain_db":-7},{"source":"hats","gain_db":-17,"pan":.3},{"source":"clap","gain_db":-12,"pan":-.15},{"source":"bassduck","gain_db":-11},{"source":"leadroom","gain_db":-13,"pan":.15},{"source":"padchorus","gain_db":-17,"pan":-.1},{"source":"voiceclean","gain_db":-10},{"source":"harmformant","gain_db":-17,"pan":.55,"level_curve":[[0,0],[f(4),1],[f(12),.7],[end,1]]},{"source":"voiceecho","gain_db":-21,"pan_curve":[[0,-.7],[f(8),.65],[end,-.5]]}]},
      {"id":"master","op":"effect","source":"bus","effect":"limiter","params":[28500,0,18000,32767]}],"output":"master"}
    return {"schema":"ai-instrument.score/0.6","sample_rate":44100,"duration_frames":end+44100*2,"tracks":tracks,"graph":graph}
if __name__=="__main__":print(json.dumps(make(),indent=2))
