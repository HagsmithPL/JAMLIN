"""Offline catalog lookup. Explicit isolated CC0 sample acquisition; no acquisition during render."""
import argparse,gzip,json,pathlib,hashlib,urllib.request,urllib.parse,os,tempfile
ROOT=pathlib.Path(__file__).resolve().parent
def index():return json.load(gzip.open(ROOT/'sample-paths.json.gz'))['providers']
def search(query,provider=None,limit=30):
    terms=query.casefold().split();return [{'provider':k,'path':p,'bytes':b} for k,v in index().items() if not provider or k==provider for p,b in v['entries'] if all(t in p.casefold() for t in terms)][:limit]
def resolve(provider,path):
    d=index()[provider];items=dict(d['entries'])
    if path not in items:raise ValueError('not an indexed isolated-asset candidate')
    return {'provider':provider,'path':path,'bytes':items[path],'url':d['url_base']+urllib.parse.quote(path,safe='/'),'license':d['license'],'commit':d['commit']}
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('sample redirect not allowed')
def fetch(provider,path,dest,authorized=False,budget=32*1024*1024):
    if not authorized:raise ValueError('explicit authorization and asset provenance review required')
    m=resolve(provider,path);dest=pathlib.Path(dest)
    if dest.exists():raise ValueError('destination already exists')
    if not 0<m['bytes']<=budget or urllib.parse.urlsplit(m['url']).hostname!='raw.githubusercontent.com':raise ValueError('sample budget/host')
    dest.parent.mkdir(parents=True,exist_ok=True)
    opener=urllib.request.build_opener(NoRedirect)
    fd,tmp=tempfile.mkstemp(dir=dest.parent)
    try:
        with os.fdopen(fd,'wb') as f,opener.open(urllib.request.Request(m['url'],headers={'User-Agent':'AI-Instrument/0.8'}),timeout=35) as r:
            total=0;sha=hashlib.sha256();head=b''
            while b:=r.read(65536):
                total+=len(b)
                if total>budget or total>m['bytes']:raise ValueError('sample size exceeds indexed size')
                head=(head+b)[:12];sha.update(b);f.write(b)
        if total!=m['bytes'] or not (head[:4]==b'fLaC' or (head[:4]==b'RIFF' and head[8:12]==b'WAVE')):raise ValueError('asset size or audio signature mismatch')
        os.link(tmp,dest);return {**m,'sha256':sha.hexdigest(),'downloaded_bytes':total}
    finally:
        pathlib.Path(tmp).unlink(missing_ok=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='cmd',required=True)
    sub.add_parser('providers')
    s=sub.add_parser('search');s.add_argument('query');s.add_argument('--provider');s.add_argument('--limit',type=int,default=30)
    s=sub.add_parser('resolve');s.add_argument('provider');s.add_argument('path')
    s=sub.add_parser('fetch');s.add_argument('provider');s.add_argument('path');s.add_argument('dest');s.add_argument('--authorized-cc0',action='store_true')
    a=p.parse_args()
    print(json.dumps(json.load(open(ROOT/'sample-source-catalog.json')) if a.cmd=='providers' else search(a.query,a.provider,a.limit) if a.cmd=='search' else resolve(a.provider,a.path) if a.cmd=='resolve' else fetch(a.provider,a.path,a.dest,a.authorized_cc0),indent=2))
