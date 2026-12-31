#!/usr/bin/env python3
"""Optional offline NAM LV2 worker. Execute as a fresh process. Never import into a DAW.
Only the known Linux x64 v0.2.5 plugin binary is accepted. Use trusted local assets.
AI_BRAIN_NAM_LV2=/absolute/path/neural_amp_modeler.lv2
python3 nam_lv2.py MODEL.nam DI.wav WET.wav
The same argument order works with the instrument's AI_INSTRUMENT_NAM_RENDER hook.
Input mono PCM16 at model rate (48 kHz if absent), output unbounded float WAV.
See https://github.com/mikeoliphant/neural-amp-modeler-lv2/releases/tag/v0.2.5.
The plugin (GPL-3.0) and separately licensed models/cabs are not included.
"""
import argparse, array, ctypes as c, hashlib, json, math, os, pathlib, struct, sys, tempfile, wave

SHA = "1798d6363b82c7c13421493db6e1a8659ee6b57dc09d5e8681e5321a496857c9"
Path = pathlib.Path
def check(ok, message):
    if not ok:
        raise ValueError(message)

uri='http://github.com/mikeoliphant/neural-amp-modeler-lv2'
base='http://lv2plug.in/ns/ext/'
u32=c.c_uint32;void=c.c_void_p;char=c.c_char_p
class F(c.Structure):_fields_=[('uri',char),('data',void)]
class Desc(c.Structure):pass
Instantiate=c.CFUNCTYPE(void,c.POINTER(Desc),c.c_double,char,c.POINTER(c.POINTER(F)))
Connect=c.CFUNCTYPE(None,void,u32,void)
Activate=c.CFUNCTYPE(None,void)
Run=c.CFUNCTYPE(None,void,u32)
Extension=c.CFUNCTYPE(void,char)
Desc._fields_=[('URI',char),('instantiate',Instantiate),('connect_port',Connect),('activate',Activate),('run',Run),('deactivate',Activate),('cleanup',Activate),('extension_data',Extension)]
MapFn=c.CFUNCTYPE(u32,void,char)
ScheduleFn=c.CFUNCTYPE(c.c_int,void,u32,void)
RespondFn=c.CFUNCTYPE(c.c_int,void,u32,void)
WorkFn=c.CFUNCTYPE(c.c_int,void,RespondFn,void,u32,void)
WorkResponse=c.CFUNCTYPE(c.c_int,void,u32,void)
EndRun=c.CFUNCTYPE(c.c_int,void)
class Map(c.Structure):_fields_=[('handle',void),('map',MapFn)]
class Schedule(c.Structure):_fields_=[('handle',void),('schedule_work',ScheduleFn)]
class Worker(c.Structure):_fields_=[('work',WorkFn),('work_response',WorkResponse),('end_run',EndRun)]
class Opt(c.Structure):_fields_=[('context',c.c_int),('subject',u32),('key',u32),('size',u32),('type',u32),('value',void)]
class Host:
    def __init__(self, bundle, rate, block=512):
        self.block, self.ids = block, {}
        self.requests, self.responses = [], []
        self.loaded = self.answered = False
        self.mp = Map(None, MapFn(lambda h, u: self.id(u.decode())))
        self.sc = Schedule(None, ScheduleFn(self.schedule))
        self.respond_fn = RespondFn(self.respond)
        self.blockint = c.c_int32(block)
        opt = Opt(0,0,self.id(base+'buf-size#maxBlockLength'),4,
                  self.id(base+'atom#Int'),c.addressof(self.blockint))
        self.opts = (Opt*2)(opt,Opt())
        features = [('urid#map',self.mp),('worker#schedule',self.sc),('options#options',self.opts)]
        self.features = (c.POINTER(F)*4)(*[c.pointer(F((base+key).encode(),c.addressof(obj)))
                                      for key,obj in features],None)
        self.lib = c.CDLL(str(bundle / 'neural_amp_modeler.so'))
        factory = self.lib.lv2_descriptor
        factory.argtypes, factory.restype = [u32], c.POINTER(Desc)
        desc = factory(0)
        check(desc and desc.contents.URI.decode()==uri, 'unexpected LV2 plugin')
        self.d = desc.contents
        wk = self.d.extension_data((base+'worker#interface').encode())
        check(wk, 'missing LV2 worker')
        self.w = c.cast(wk,c.POINTER(Worker)).contents
        self.h = self.d.instantiate(desc,rate,os.fsencode(bundle)+b'/',self.features)
        check(self.h,'plugin initialization failed')
        self.ctrl, self.notify = (c.create_string_buffer(16384) for _ in range(2))
        self.x, self.y = ((c.c_float * block)() for _ in range(2))
        self.ports = [self.ctrl,self.notify,self.x,self.y,c.c_float(0),c.c_float(0),c.c_float(1)]
        for i, obj in enumerate(self.ports):
            self.d.connect_port(self.h,i,c.addressof(obj))
        if self.d.activate:
            self.d.activate(self.h)

    def id(self,u):
        return self.ids.setdefault(u,len(self.ids)+1)

    def schedule(self,h,n,p):
        self.requests.append(c.string_at(p,n))
        return 0

    def respond(self,h,n,p):
        self.responses.append(c.string_at(p,n))
        return 0

    def atom(self,u,data):
        return struct.pack('<II',len(data),self.id(base+'atom#'+u))+data+b'\0'*(-len(data)%8)

    def prop(self,key,typ,data):
        return struct.pack('<II',self.id(base+'patch#'+key),0)+self.atom(typ,data)

    def step(self,n,event=b''):
        seq = self.atom('Sequence',bytes(8)+event)
        check(len(seq)<=len(self.ctrl),'oversized LV2 event')
        c.memmove(self.ctrl,seq,len(seq))
        c.memset(self.notify,0,len(self.notify))
        struct.pack_into('<II',self.notify,0,len(self.notify)-8,self.id(base+'atom#Sequence'))
        self.d.run(self.h,n)
        while self.requests:
            b = self.requests.pop(0)
            rc = self.w.work(self.h,self.respond_fn,None,len(b),c.create_string_buffer(b))
            check(rc==0,'model worker failed')
        while self.responses:
            b = self.responses.pop(0)
            rc = self.w.work_response(self.h,len(b),c.create_string_buffer(b))
            check(rc==0,'model response failed')
            self.answered = True
        if self.w.end_run:
            check(self.w.end_run(self.h)==0,'worker finalization failed')
        if not self.loaded and self.answered:
            size = struct.unpack_from('<I',self.notify)[0]
            self.loaded = self.path in self.notify.raw[8:8+size]

    def load(self,model):
        self.path = os.fsencode(model)+b'\0'
        check(len(self.path)<=1024,'model path too long')
        key = self.prop('property','URID',struct.pack('<I',self.id(uri+'#model')))
        obj = struct.pack('<II',0,self.id(base+'patch#Set'))+key+self.prop('value','Path',self.path)
        self.step(self.block,bytes(8)+self.atom('Object',obj))
        for _ in range(48):
            self.step(self.block)
        check(self.loaded,'plugin did not confirm the model path')

    def close(self):
        if self.d.deactivate:
            self.d.deactivate(self.h)
        self.d.cleanup(self.h)

def process(host,src,dest):
    rate, frames = src.getframerate(),src.getnframes()
    # Mono WAVE_FORMAT_IEEE_FLOAT with fact chunk. Preserve peaks above full scale.
    dest.write(struct.pack('<4sI4s4sIHHIIHHH4sII4sI',b'RIFF',50+4*frames,b'WAVE',b'fmt ',
               18,3,1,rate,4*rate,4,32,0,b'fact',4,frames,b'data',4*frames))
    peak = error = power = 0.0
    for i in range(0,frames,host.block):
        n = min(host.block,frames-i)
        raw = array.array('h',src.readframes(n))
        check(len(raw)==n,'truncated WAV')
        host.x[:n] = [v/32768 for v in raw]
        host.step(n)
        y = host.y[:n]
        check(all(map(math.isfinite,y)),'nonfinite model output')
        peak = max(peak,max(map(abs,y)))
        error += sum((a-b)**2 for a,b in zip(host.x,y))
        power += sum(v*v for v in raw)
        dest.write(c.string_at(host.y,4*n))
    check(power==0 or (peak>0 and error>0),'silent output or unexpected bypass')
    return dict(frames=frames,rate=rate,peak=peak,rms_difference=math.sqrt(error/frames))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ['model','input','output']:
        parser.add_argument(arg,type=Path)
    args = parser.parse_args()
    bundle = Path(os.environ.get('AI_BRAIN_NAM_LV2',''))
    check(bundle.is_absolute(),'set AI_BRAIN_NAM_LV2 to the absolute path of neural_amp_modeler.lv2')
    check(sys.platform=='linux' and os.uname().machine=='x86_64','Linux x64 required')
    with (bundle/'neural_amp_modeler.so').open('rb') as f:
        digest = hashlib.sha256()
        for block in iter(lambda: f.read(262144), b""):
            digest.update(block)
        check(digest.hexdigest()==SHA,"expected v0.2.5 Linux x64 generic plugin")
    model = args.model.resolve(strict=True)
    check(model.suffix.lower()=='.nam' and model.is_file() and 0<model.stat().st_size<=16*1024**2,
          'expected a local .nam file up to 16 MiB')
    data = json.loads(model.read_bytes())
    check(isinstance(data,dict) and data.get('architecture') in ['LSTM','WaveNet'] and
          isinstance(data.get('version'),str) and isinstance(data.get('config'),dict) and
          isinstance(data.get('weights'),list) and data['weights'] and
          all(type(v) in (float,int) and math.isfinite(v) for v in data['weights']),
          'expected a trusted, complete LSTM or WaveNet model')
    check(not args.output.exists(),'output already exists')
    with wave.open(str(args.input),'rb') as src:
        rate = src.getframerate()
        check(src.getnchannels()==1 and src.getsampwidth()==2 and src.getcomptype()=='NONE',
              'requires mono PCM16 WAV')
        check(8000<=rate<=192000 and rate==data.get('sample_rate',48000),'WAV/model rate mismatch')
        check(0<src.getnframes()<=rate*600,'WAV duration must be positive and at most 600 s')
        host = Host(bundle,rate)
        with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
            pending = Path(temp)/'wet.wav'
            try:
                host.load(model)
                with pending.open('xb') as dest:
                    report = process(host,src,dest)
            finally:
                host.close()
            os.link(pending,args.output)
    print(json.dumps(dict(report,backend='NeuralAudio LV2 v0.2.5',architecture=data['architecture'])))

if __name__=='__main__':
    try:
        main()
    except (ValueError, OSError, wave.Error, EOFError, OverflowError) as exc:
        sys.exit(f'NAM worker: {exc}')
