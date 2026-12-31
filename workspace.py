"""Small workspace probes and optional asset handoffs. No network on startup."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from http.client import HTTPException

HERE = Path(__file__).resolve().parent


def limits():
    def number(path):
        try:
            return int(Path(path).read_text().strip())
        except (OSError, ValueError):
            return None
    memory = number('/sys/fs/cgroup/memory.max') or number('/sys/fs/cgroup/memory/memory.limit_in_bytes')
    if memory and memory >= 1 << 60:
        memory = None
    quota = None
    try:
        n, d = Path('/sys/fs/cgroup/cpu.max').read_text().split()
        quota = int(n) / int(d)
    except (OSError, ValueError, ZeroDivisionError):
        pass
    free=shutil.disk_usage('.').free
    hints=[]
    if not shutil.which('sh') or not (shutil.which(os.getenv('CC','cc')) or (HERE/'core/build/instrument').exists()):
        hints.append('Check native tools before rendering. Keep editable plans if execution is unavailable.')
    if memory and memory<2*1024**3:
        hints.append('Load optional models one at a time. Measure a phrase before committing.')
    if free<512*1024**2:
        hints.append('Check space for stems and tails. Export completed takes before adding more.')
    return dict(advice=hints,python=platform.python_version(), platform=sys.platform,
                cpu_visible=len(os.sched_getaffinity(0)) if hasattr(os,'sched_getaffinity') else os.cpu_count(),
                cpu_quota=quota, memory_limit_bytes=memory,
                disk_free_bytes=free, network='untested', timeout_seconds=None)


def probe():
    result = {}
    with tempfile.TemporaryDirectory(dir='.') as folder:
        exe = Path(folder).resolve()/'probe'
        for label, args in [('c99',['cc','-std=c99','-xc']),('cpp17',['c++','-std=c++17','-xc++'])]:
            try:
                subprocess.run(args+['-','-lm','-o',str(exe)],input=b'#include <math.h>\nint main(void){volatile double x=0;return sin(x)!=0;}',
                               check=True, capture_output=True, timeout=15)
                subprocess.run([str(exe)], check=True, capture_output=True, timeout=5)
                result[label]='passed'
            except (OSError,subprocess.SubprocessError) as exc:
                result[label]=str(exc)[:160]
    return result


def timed(args, folder):
    start = time.monotonic()
    with tempfile.TemporaryFile() as log:
        proc = subprocess.Popen(args, stdout=log, stderr=log, cwd=folder)
        rss = None
        if hasattr(os,'wait4'):
            _, status, usage = os.wait4(proc.pid,0)
            proc.returncode = os.waitstatus_to_exitcode(status)
            rss = round(usage.ru_maxrss/(1048576 if sys.platform=='darwin' else 1024),2)
        else:
            proc.wait()
        if proc.returncode:
            log.seek(max(0,log.tell()-500))
            raise ValueError(log.read().decode(errors='replace'))
    return dict(seconds=round(time.monotonic()-start,3),peak_process_mib=rss)


def benchmark(out, native, built):
    out = Path(out).absolute()
    if out.exists():raise ValueError('Select a new benchmark output')
    start = {} if built else timed(['sh','build.sh'],native)
    run = timed([sys.executable,str(HERE/'jamlin.py'),'play',str(HERE/'examples/start.json'),str(out),'--render'],HERE)
    audio = json.loads((out/'report.json').read_text())['audio']
    durations = [audio[k]['duration'] for k in 'AB']
    return dict(build=start or 'cached',render=run,take_seconds=durations,
                seconds_per_audio_second=round(run['seconds']/sum(durations),3),
                wav_bytes=sum((out/f'{k}.wav').stat().st_size for k in 'AB'),
                scope='Starter only. Peak process RSS, not simultaneous total. Recheck for new instruments.')


def resources(args):
    import sample_sources as samples
    import external_sounds as named
    catalog = named.catalog()
    if args.cmd=='resources':
        from playroom import ranked
        hits = ranked(samples,args.query) if args.query else []
        return dict(optional=True, named=list(catalog['assets']), advice=catalog['recommendations'],
                    matches=[dict(r,id=r['provider']+':'+r['path']) for r in hits],
                    guitar='subset BRIEF CACHE --links',voice='vocal BRIEF --midi line.mid; local singer or optional external voice',
                    more=['core/sample-source-catalog.json','core/vocal-research.json','core/research10.json'])
    key = args.id
    fixed = key in catalog['assets']
    if not fixed and ':' not in key:
        raise ValueError('Use an ID returned by resources')
    row = catalog['assets'][key] if fixed else samples.resolve(*key.split(':',1))
    plan = dict(id=key,optional=True,asset=row,
                verification='pinned SHA-256' if fixed else 'size and audio signature only; review provenance',
                filename=Path(row['url']).name)
    if args.cmd=='request':
        return dict(plan,reason=args.why,limitation=args.blocked,
                    action='Only for this sound. Download the linked file and attach it here, or supply a suitable recording you can use.',
                    alternative=args.alternative)
    dest = Path(args.dest)
    if not 0 < row['bytes'] <= args.budget:
        return dict(plan,status='over_budget',written=False)
    if dest.is_symlink():
        raise ValueError('Choose a regular destination')
    def validate(p):
        if p.is_symlink() or not p.is_file() or p.stat().st_size!=row['bytes']:
            raise ValueError('Wrong size or file type')
        with p.open('rb') as f:
            header=f.read(12)
            digest=hashlib.sha256(header)
            for block in iter(lambda:f.read(262144),b''):
                digest.update(block)
        if fixed:
            if digest.hexdigest()!=row['sha256']:
                raise ValueError('Digest mismatch')
        elif not (header.startswith(b'fLaC') or (header.startswith(b'RIFF') and header[8:]==b'WAVE')):
            raise ValueError('Wrong audio signature')
        return digest.hexdigest()
    if dest.exists():
        digest=validate(dest)
        if not fixed and (args.cmd!='import' or validate(Path(args.file))!=digest):
            raise ValueError('Unpinned destination exists. Choose a new path or compare via import.')
        return dict(plan,status='cached',sha256=digest)
    if args.cmd=='acquire':
        if not args.authorized:
            raise ValueError('Review source and permission first. Use --authorized to download.')
        try:
            if fixed:
                named.fetch(key,dest,True)
            else:
                samples.fetch(row['provider'],row['path'],dest,True,args.budget)
        except (OSError,ValueError,HTTPException) as e:
            return dict(plan,status='unavailable',reason=str(e)[:180],next='Try a trusted alternate or request this file if needed.')
    else:
        src=Path(args.file)
        digest=validate(src)
        dest.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as td:
            tmp=Path(td)/'asset'
            shutil.copyfile(src,tmp)
            if validate(tmp)!=digest:
                raise ValueError('Input changed')
            os.link(tmp,dest)
    return dict(plan,status='ready',path=str(dest),sha256=validate(dest))


def checkpoint(args, run):
    """Commit each independent take pair as a unit. Never splice live DSP state."""
    root=Path(args.out)
    spec=json.loads(Path(args.batch).read_text())
    parts=spec['parts']
    if not isinstance(parts,list) or not parts or args.limit<1 or args.seconds<=0:
        raise ValueError('Need parts and positive limits')
    start=time.monotonic()
    key=hashlib.sha256(json.dumps(spec,sort_keys=True,allow_nan=False).encode()).hexdigest()
    root.mkdir(parents=True,exist_ok=True)
    plan=root/'session.json'
    if plan.exists():
        if json.loads(plan.read_text())!=spec:
            raise ValueError('Session changed. Use another output directory.')
    else:
        with plan.open('x') as f:
            json.dump(spec,f,allow_nan=False)
    done=added=0
    for i,part in enumerate(parts):
        target=root/f'{i:04d}'
        if target.is_symlink():
            raise ValueError('Linked checkpoint')
        if target.exists():
            report=json.loads((target/'report.json').read_text())
            if report.get('session')!=key or report.get('part')!=i:
                raise ValueError('Unrelated output folder')
            if not report.get('scores') or set(report['files'])!={k+ext for k in report['scores'] for ext in ('.wav','.json')}:
                raise ValueError('Incomplete checkpoint')
            for name,digest in report['files'].items():
                if name not in ('A.json','B.json','A.wav','B.wav'):
                    raise ValueError('Unexpected checkpoint file')
                file=target/name
                if file.is_symlink() or checksum(file)!=digest:
                    raise ValueError('Changed checkpoint. Move the affected numbered folder aside to retry.')
        else:
            if added>=args.limit or (added and time.monotonic()-start>=args.seconds):
                break
            command=part.get('task','play')
            if command not in ('play','guitar'):
                raise ValueError('Expected play or guitar')
            with tempfile.TemporaryDirectory(dir=root) as td:
                brief=Path(td)/'brief.json'
                brief.write_text(json.dumps(part['brief']))
                stage=Path(td)/'audio'
                report=run([command,str(brief),str(stage),'--render'])
                if not report.get('audio'):
                    return dict(status='needs_resource',part=i,completed=done,reason=report.get('reason') or report.get('blocked'))
                report.update(session=key,part=i,files={p.name:checksum(p) for p in stage.iterdir() if p.suffix in ('.wav','.json') and p.name!='report.json'})
                (stage/'report.json').write_text(json.dumps(report,allow_nan=False))
                stage.rename(target)
            added+=1
        done+=1
    return dict(status='complete' if done==len(parts) else 'paused',completed=done,total=len(parts),new=added,
                seconds=round(time.monotonic()-start,2),resume='Repeat command with same session and assets')


def checksum(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(262144),b''):
            h.update(block)
    return h.hexdigest()


def network():
    """Opt-in reachability only. No credentials, project data or redirect following."""
    from concurrent.futures import ThreadPoolExecutor
    class Stop(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kw):
            return None
    def check(host):
        try:
            with urllib.request.build_opener(Stop).open(urllib.request.Request('https://'+host+'/',method='HEAD'),timeout=4) as response:
                return response.status
        except urllib.error.HTTPError as e:
            return e.code
        except (OSError,HTTPException):
            return 'unreachable'
    hosts=['github.com','raw.githubusercontent.com','huggingface.co','pypi.org']
    with ThreadPoolExecutor(4) as pool:
        return dict(zip(hosts,pool.map(check,hosts)))


def export(folder, dest, audio):
    """Allowlist regular session files. Attachments and tool caches stay local."""
    import zipfile
    root=Path(folder)
    parts=json.loads((root/'session.json').read_text())['parts']
    files=[root/'session.json']
    for i in range(len(parts)):
        sub=root/f'{i:04d}'
        if sub.is_symlink():
            raise ValueError('Linked checkpoint')
        if not sub.exists():
            continue
        files.append(sub/'report.json')
        for side in 'AB':
            for ext in (['json','wav'] if audio else ['json']):
                p=sub/(side+'.'+ext)
                if p.exists():files.append(p)
    if any(f.is_symlink() or not f.is_file() for f in files):
        raise ValueError('Only regular session files can be exported')
    with zipfile.ZipFile(dest,'x',zipfile.ZIP_DEFLATED) as z:
        for f in files:z.write(f,f.relative_to(root))
    return dict(files=len(files),bytes=Path(dest).stat().st_size,resumable=audio,
                privacy='Review scores and paths before sharing. Referenced assets remain separate.')
