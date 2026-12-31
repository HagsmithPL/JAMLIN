"""Bounded local SFZ subset. Unsupported semantics fail explicitly."""
import pathlib,re,json,sys
import performance
def note(s):
    if re.fullmatch(r'\d+',s):v=int(s)
    else:
        m=re.fullmatch(r'([A-Ga-g])([#b]?)(-?\d+)',s)
        if not m:raise ValueError("invalid SFZ note "+s)
        v=12*(int(m[3])+1)+dict(C=0,D=2,E=4,F=5,G=7,A=9,B=11)[m[1].upper()]+(1 if m[2]=='#' else -1 if m[2]=='b' else 0)
    if not 0<=v<=127:raise ValueError("SFZ MIDI note range")
    return v
def contained(root,p):
    p=p.resolve()
    if not p.is_relative_to(root):raise ValueError("SFZ path outside bank root")
    return p
def expand(p,root,stack=()):
    p=contained(root,p)
    if p in stack or len(stack)>=8:raise ValueError("SFZ include cycle/depth")
    if p.stat().st_size>2_000_000:raise ValueError("SFZ text size")
    s=p.read_text(encoding="utf-8-sig");out=[]
    for line in s.splitlines():
        line=line.split('//',1)[0]
        m=re.fullmatch(r'\s*#include\s+"([^"]+)"\s*',line)
        if m:out.append(expand(p.parent/m[1].replace('\\','/'),root,stack+(p,)))
        elif line.lstrip().startswith('#'):raise ValueError("unsupported SFZ directive")
        else:out.append(line)
    s='\n'.join(out)
    if len(s)>4_000_000:raise ValueError("expanded SFZ size")
    return s
SUPPORTED=set("sample key lokey hikey pitch_keycenter lovel hivel tune transpose volume pan offset end loop_mode loop_start loop_end ampeg_attack ampeg_release trigger seq_length seq_position group off_by off_mode xfin_lovel xfin_hivel xfout_lovel xfout_hivel amp_veltrack pitch_keytrack sw_last sw_default sw_lokey sw_hikey sw_label".split())
def load(path):
    p=pathlib.Path(path).resolve();root=p.parent;s=expand(p,root)
    pat=r'<([a-zA-Z_]+)>|(?<!\S)([a-zA-Z_]\w*)\s*='
    matches=list(re.finditer(pat,s));glob={};master={};group={};reg=None;ctrl={};regions=[];gid=0;current=None;switches=set()
    def emit():
        if reg is None:return
        d={**glob,**master,**group,**reg}
        if 'sample' not in d:raise ValueError("SFZ region missing sample")
        f=contained(root,root/ctrl.get('default_path','').replace('\\','/')/d['sample'].replace('\\','/'))
        r={'path':str(f),'decoder':'pcm' if f.suffix.lower()=='.wav' else 'ffmpeg','native_offsets':True}
        r['key']=[note(d.get('lokey',d.get('key','0'))),note(d.get('hikey',d.get('key','127')))]
        r['root']=note(d.get('pitch_keycenter',d.get('key','60')))
        r['velocity']=[max(1,int(d.get('lovel','1'))),int(d.get('hivel','127'))]
        r['tune_cents']=float(d.get('tune','0'))+100*int(d.get('transpose','0'))
        r['gain_db']=float(d.get('volume','0'));r['pan']=float(d.get('pan','0'))/100
        r['veltrack']=float(d.get('amp_veltrack','100'))/100;r['keytrack']=float(d.get('pitch_keytrack','100'))/100
        if 'offset' in d:r['start']=int(d['offset'])
        if 'end' in d:r['end']=int(d['end'])+1
        for k in ('attack','release'):
            if 'ampeg_'+k in d:r[k]=round(float(d['ampeg_'+k])*44100)
        mode=d.get('loop_mode','no_loop')
        if mode in ('loop_continuous','loop_sustain'):
            if not {'loop_start','loop_end'}<=set(d):raise ValueError("SFZ loops require explicit bounds")
            r['loop']=[int(d['loop_start']),int(d['loop_end'])+1,'held' if mode=='loop_sustain' else 'forward',0]
        elif mode=='one_shot':r['one_shot']=True
        elif mode!='no_loop':raise ValueError("unsupported SFZ loop mode")
        t=d.get('trigger','attack')
        if t not in ('attack','release','release_key'):raise ValueError("unsupported SFZ trigger")
        r['trigger']='key_release' if t=='release_key' else t
        if 'seq_length' in d or 'seq_position' in d:r['rr']=[f"sfz-{gid}",int(d.get('seq_position','1')),int(d.get('seq_length','1'))]
        for k in ('group','off_by'):
            if k in d and int(d[k])!=0:r[k]='sfz-'+str(int(d[k]))
        if d.get('off_mode','fast') not in ('normal','fast'):raise ValueError("unsupported SFZ off_mode")
        r['choke_frames']=r.get('release',128) if d.get('off_mode')=='normal' else 128
        r['choke_frames']=min(r['choke_frames'],44100)
        for which in ('in','out'):
            a='xf'+which+'_lovel';b='xf'+which+'_hivel'
            if a in d or b in d:r['xf_'+which]=[max(1,int(d.get(a,'1'))),int(d.get(b,'127'))]
        if 'sw_last' in d:r['articulation']='ks:'+str(note(d['sw_last']));switches.add(r['articulation'])
        performance.rvalidate(r,());regions.append(r)
        if len(regions)>4096:raise ValueError("SFZ region limit")
    if matches and s[:matches[0].start()].strip():raise ValueError("unexpected SFZ preamble")
    for i,m in enumerate(matches):
        val=s[m.end():matches[i+1].start() if i+1<len(matches) else len(s)].strip()
        if m[1]:
            emit();reg=None;tag=m[1]
            if val:raise ValueError("unparsed SFZ header content")
            if tag=='control':current=ctrl
            elif tag=='global':glob={};master={};group={};current=glob
            elif tag=='master':master={};group={};current=master
            elif tag=='group':gid+=1;group={};current=group
            elif tag=='region':reg={};current=reg
            else:raise ValueError("unsupported SFZ header "+tag)
        else:
            k=m[2]
            if current is None or (k not in SUPPORTED if current is not ctrl else k!='default_path'):raise ValueError("unsupported SFZ opcode "+k)
            if not val:raise ValueError("empty SFZ value")
            if k=='key':
                for x in ('lokey','hikey','pitch_keycenter'):current[x]=val
            current[k]=val
    emit()
    if not regions:raise ValueError("no SFZ regions")
    return {'regions':regions,'articulations':sorted(switches),'limitations':'Keyswitch notes are explicit articulation labels; no implicit MIDI keyswitch state, header loop metadata, filters or arbitrary MIDI CC opcodes.'}
if __name__=='__main__':print(json.dumps(load(sys.argv[1]),indent=2))
