"""Explicit retrieval of small pinned, permitted sound assets. No runtime fetching."""
import argparse,hashlib,json,pathlib,urllib.request,os,tempfile
ROOT=pathlib.Path(__file__).resolve().parent
def catalog():return json.loads((ROOT/'external-sounds.json').read_text())
def digest(p):return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('unexpected redirect')
def fetch(id,path,authorized=False):
    if not authorized:raise ValueError('explicit authorization required')
    row=catalog()['assets'][id];dest=pathlib.Path(path)
    if dest.exists():
        if digest(dest)!=row['sha256']:raise ValueError('existing asset hash mismatch')
        return row
    dest.parent.mkdir(parents=True,exist_ok=True)
    if not row['url'].startswith('https://raw.githubusercontent.com/') or not 0<row['bytes']<=4*1024*1024:raise ValueError('source outside bounded pinned list')
    fd,temp=tempfile.mkstemp(dir=dest.parent)
    try:
        with os.fdopen(fd,'wb') as f,urllib.request.build_opener(NoRedirect).open(row['url'],timeout=30) as r:
            data=r.read(row['bytes']+1)
            if len(data)!=row['bytes'] or hashlib.sha256(data).hexdigest()!=row['sha256']:raise ValueError('asset integrity mismatch')
            f.write(data)
        os.link(temp,dest)
    finally:pathlib.Path(temp).unlink(missing_ok=True)
    return row
if __name__=='__main__':
    p=argparse.ArgumentParser();s=p.add_subparsers(dest='command',required=True);s.add_parser('list');f=s.add_parser('fetch');f.add_argument('id');f.add_argument('path');f.add_argument('--authorized',action='store_true')
    a=p.parse_args();print(json.dumps(catalog() if a.command=='list' else fetch(a.id,a.path,a.authorized),separators=(',',':')))
