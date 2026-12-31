"""Native libebur128 signal measurement; standard implementation, not certified."""
import json,math,pathlib,sys,subprocess,array
ROOT=pathlib.Path(__file__).parent
FS=44100
def analyze(path,channels):
    if channels not in (1,2):raise ValueError("channels 1 or 2")
    f=pathlib.Path(path);bin=ROOT/"build/fx"
    if not bin.is_file():
        subprocess.run(["sh",str(ROOT/"build.sh")],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    r=subprocess.run([str(bin),"--meter",str(channels),str(f)],check=True,capture_output=True,text=True)
    return json.loads(r.stdout)
def compare(a,b):
    """No aesthetic verdict. Level difference is the gain to apply to B to match A."""
    x=analyze(a,2);y=analyze(b,2);la=x["integrated_lufs"];lb=y["integrated_lufs"]
    gain=None if la is None or lb is None else la-lb
    return {"a":x,"b":y,"b_gain_db_to_match_a":gain,"b_match_true_peak_dbtp":None if gain is None else y["true_peak_dbtp"]+gain,
            "band_delta_b_minus_a_db":{k:y["band_rms_dbfs"][k]-v+(gain or 0) for k,v in x["band_rms_dbfs"].items()},"qualification":"Level-matched broad band delta; not similarity or listening judgment."}
def ab(a,b,out):
    """Write equally loud A/B raw takes using a common attenuation for peak headroom."""
    import graph
    report=compare(a,b);g=report["b_gain_db_to_match_a"]
    if g is None:raise ValueError("non-silent >=400ms input required")
    o=pathlib.Path(out);o.mkdir(parents=True,exist_ok=False)
    common=min(0,-1-report["a"]["true_peak_dbtp"],-1-report["b_match_true_peak_dbtp"])
    for source,name,db in [(a,"a.raw",common),(b,"b.raw",common+g)]:
        with open(source,"rb") as fi,(o/name).open("wb") as fo:
            while chunk:=fi.read(32768):graph.write_arr(fo,array.array("i",(round(v*10**(db/20)) for v in graph.arr(chunk))))
    report["common_attenuation_db"]=common
    report["matched_a"]=analyze(o/"a.raw",2);report["matched_b"]=analyze(o/"b.raw",2)
    (o/"report.json").write_text(json.dumps(report,separators=(",",":")))
    return report
if __name__=="__main__":
    try:
        args=sys.argv[1:]
        if args[0]=="compare" and len(args)==3:r=compare(*args[1:])
        elif args[0]=="ab" and len(args)==4:r=ab(*args[1:])
        elif len(args)==2:r=analyze(args[0],int(args[1]))
        else:raise ValueError("meter.py RAW CH | compare A.raw B.raw | ab A.raw B.raw NEW_DIR")
        print(json.dumps(r,allow_nan=False,separators=(",",":")))
    except Exception as e:print(json.dumps({"error":str(e)}),file=sys.stderr);sys.exit(1)
