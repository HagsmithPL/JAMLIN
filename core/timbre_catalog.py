"""Measure patch recipes from the actual instrument; no training or audio database."""
import math,cmath,statistics,json,pathlib,tempfile,sys
import instrument as ins,music,graph,sample_tools
def fft(x):
    n=len(x);a=list(map(complex,x));j=0
    for i in range(1,n):
        bit=n>>1
        while j&bit:j^=bit;bit>>=1
        j^=bit
        if i<j:a[i],a[j]=a[j],a[i]
    step=2
    while step<=n:
        w0=cmath.exp(-2j*math.pi/step)
        for i in range(0,n,step):
            w=1+0j
            for j in range(step//2):
                u=a[i+j];v=a[i+j+step//2]*w;a[i+j]=u+v;a[i+j+step//2]=u-v;w*=w0
        step*=2
    return a
def fingerprint(a):
    n=1024;f=[];flat=[];bands=[]
    for i in range(1024,min(len(a)-n,20000),4096):
        x=[a[i+j]*(.5-.5*math.cos(2*math.pi*j/n)) for j in range(n)];s=[abs(z) for z in fft(x)[:n//2]];tot=sum(s)
        if tot<1:continue
        f.append(sum(j*44100/n*v for j,v in enumerate(s))/tot)
        flat.append(math.exp(sum(math.log(max(1e-9,sj)) for sj in s)/len(s))/(tot/len(s)))
        bands.append([sum(s[j]**2 for j in range(len(s)) if lo<=j*44100/n<hi) for lo,hi in [(0,150),(150,800),(800,3500),(3500,22050)]])
    e=[sum(x[i] for x in bands) for i in range(4)];total=sum(e)
    return {"centroid_hz":statistics.median(f) if f else None,"flatness":statistics.median(flat) if flat else None,"band_energy_fraction":[v/total for v in e] if total else None,"zero_crossing_rate":sum((u<0)!=(v<0) for u,v in zip(a,a[1:]))/max(1,len(a)-1)}
def measure():
    catalog=[]
    with tempfile.TemporaryDirectory() as td:
        p=pathlib.Path(td);bank=p/"bank.wav";recipe=sample_tools.bank({"frames":256,"tables":[[[1,1,0]],[[1,.7,0],[3,.3,0],[5,.2,0]]]},bank)
        for role,recipes in music.knowledge()["roles"].items():
            for j,r in enumerate(recipes):
                e=r["engine"];t={"id":"probe","engine":e,"patch":r.get("patch",{}),"notes":[[0,22050,36 if e=="drum" else 48 if role in ("sub","bass") else 60,90]],"adsr":r.get("adsr",[5,100,700,100])}
                if e=="asset":
                    if t["patch"].get("0")!=5:continue
                    t["asset"]=recipe["asset"]
                if e=="phoneme":t["phonemes"]=[[0,"A"],[11025,"E"]]
                score={"schema":ins.SCHEMA_VERSION,"sample_rate":44100,"duration_frames":88200,"tracks":[t]}
                folder=p/f"{role}-{j}";res=ins.render(score,folder);a=graph.arr((folder/"stem-00.raw").read_bytes());s=res["stems"][0]
                catalog.append({"role":role,"recipe_index":j,"engine":e,"patch":t["patch"],"note":t["notes"][0][2],"rms_fs":s["rms_fs"],"peak_raw":s["peak_raw"],"nonzero_frames":s["nonzero_frames"],"sha256":s["sha256"],**fingerprint(a)})
    return {"schema":"ai-instrument.timbre-catalog/0.6","method":"one original half-second test note at velocity 90, 1024-point FFT windows, median centroid/flatness; not sound quality ratings","bands_hz":[[0,150],[150,800],[800,3500],[3500,22050]],"records":catalog}
if __name__=="__main__":print(json.dumps(measure(),indent=2,allow_nan=False))
