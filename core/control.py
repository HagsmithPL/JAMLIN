"""Shared numeric timeline utilities. Curves are frame-addressed, deterministic."""
import bisect,math
def curve(points,lo,hi):
    if not isinstance(points,list) or not 1<=len(points)<=30000:raise ValueError("curve count")
    prev=-1
    for p in points:
        if not isinstance(p,list) or len(p)!=2:raise ValueError("curve point: [frame,value]")
        t,v=p
        if type(t) is not int or not prev<t<44100*600 or type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError("curve range/order")
        prev=t
    return points
def evaluator(points,default):
    if not points:return lambda frame:default
    t=[x[0] for x in points];v=[x[1] for x in points]
    if t[0]:t.insert(0,0);v.insert(0,default)
    def value(frame):
        i=bisect.bisect_right(t,frame)-1
        if i<0:return default
        if i==len(t)-1:return v[i]
        return v[i]+(v[i+1]-v[i])*(frame-t[i])/(t[i+1]-t[i])
    return value
def lfo(start,end,rate,low,high,step=128,phase=0):
    if not 0<=start<end<=44100*300 or not 0<rate<=100 or not 32<=step<=44100 or (end-start)//step>30000:raise ValueError("LFO range")
    return [[i,low+(high-low)*(.5+.5*math.sin(2*math.pi*((i-start)*rate/44100+phase)))] for i in range(start,end,step)]
def lane(index,points,integer=True):
    return [[t,index,round(v) if integer else v] for t,v in points]
def envelope(path,low=0,high=1,attack_ms=5,release_ms=120,step=441,threshold_db=-60,ceiling_db=0,channel="linked"):
    """Turn local stereo raw amplitude into native named-unit automation points.
    Log level mapped to any destination range. No implicit audio-driven changes."""
    import graph
    if not 1<=step<=44100 or not .01<=attack_ms<=5000 or not .01<=release_ms<=5000 or not -120<=threshold_db<ceiling_db<=24 or channel not in ("linked","left","right"):raise ValueError("envelope range")
    if not all(type(v) in (int,float) and math.isfinite(v) for v in (low,high)):raise ValueError("output range")
    a=math.exp(-1/(44100*.001*attack_ms));r=math.exp(-1/(44100*.001*release_ms));e=0;pts=[];i=0
    with open(path,"rb") as f:
        while b:=f.read(32768):
            z=graph.arr(b)
            if len(z)%2:raise ValueError("stereo raw")
            for j in range(0,len(z),2):
                x=(max(abs(z[j]),abs(z[j+1])) if channel=="linked" else abs(z[j+(channel=="right")]))/32768
                e=x+(a if x>e else r)*(e-x)
                if i%step==0:
                    u=max(0,min(1,(20*math.log10(max(1e-12,e))-threshold_db)/(ceiling_db-threshold_db)))
                    pts.append([i,low+(high-low)*u])
                    if len(pts)>30000:raise ValueError("envelope points limit")
                i+=1
    if not pts:raise ValueError("empty envelope")
    return pts
def steps(events,low,high,shape="hold"):
    """Convert beat/event levels into bounded hold-or-linear curves."""
    curve(events,low,high)
    if shape not in ("hold","linear"):raise ValueError("shape")
    if shape=="linear":return events
    out=[]
    for t,v in events:
        if out and t>out[-1][0]+1:out.append([t-1,out[-1][1]])
        out.append([t,v])
    if len(out)>30000:raise ValueError("curve count")
    return out
