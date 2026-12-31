"""D. Smolken's CC0 Shinyguitar. Explicit pickup subset for 0.10 performance."""
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import tempfile
import urllib.request

REPO = "sfzinstruments/karoryfer.shinyguitar"
REV = "57243cca85277dbcc120ce17c6178032f93c80f3"
SOURCE = f"https://github.com/{REPO}/tree/{REV}"
RAW = f"https://raw.githubusercontent.com/{REPO}/{REV}/Samples/electric/"
INDEX = "db5f29d24a4fe3ac726aca774a7959d0238a350b64a462306b86c1ef44adf54d"
SLOTS = [(kind,i) for kind in ("vl1","vl4","release") for i in (1,2)]


class _Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        raise ValueError("sample redirect refused")


def _verified(path,size,blob):
    if path.is_symlink() or not path.is_file() or path.stat().st_size!=size:
        return False
    with path.open("rb") as f:
        data = f.read(size)
    return (data[:4]==b"RIFF" and data[8:12]==b"WAVE" and len(data)==size and
            hashlib.sha1(f"blob {size}\0".encode()+data).hexdigest()==blob)


def _fetch(path,size,blob):
    opener = urllib.request.build_opener(_Direct)
    path.parent.mkdir(parents=True,exist_ok=True)
    url = RAW+path.name
    with tempfile.TemporaryDirectory(dir=path.parent) as td:
        temp = Path(td)/"sample.wav"
        with opener.open(url,timeout=15) as r:
            if r.status!=200 or r.geturl()!=url or r.headers.get("Content-Length")!=str(size):
                raise ValueError("unexpected sample URL, status or size")
            temp.write_bytes(r.read(size))
        if not _verified(temp,size,blob):
            raise ValueError("sample failed verification")
        os.link(temp,path)


def bank(chords,cache,budget=25000000,fetch=False,*,links=False,local=None):
    """Budget applies to total missing payload. No network or writes unless fetch or local is explicit."""
    if type(fetch) is not bool or type(budget) is not int or budget<0:
        raise ValueError("use a boolean fetch and nonnegative integer byte budget")
    if not (isinstance(chords,list) and 1<=len(chords)<=256 and
            all(isinstance(c,list) and 1<=len(c)<=12 and
                all(type(p) is int and 0<=p<=127 for p in c) for c in chords)):
        raise ValueError("expected 1..256 chords of 1..12 MIDI pitches")
    data = Path(__file__).with_suffix(".json").read_bytes()
    if hashlib.sha256(data).hexdigest()!=INDEX:
        raise ValueError("Shinyguitar index mismatch")
    index = {int(k):v for k,v in json.loads(data).items()}
    pitches = sorted(set().union(*chords))
    chosen = {p:min(index,key=lambda k:(abs(k-p),k)) for p in pitches}
    roots = sorted(set(chosen.values()))
    report = dict(source=SOURCE,license="CC0-1.0",credit="D. Smolken / Karoryfer Shinyguitar",
                  limitations=["Magnetic pickup archtop, string and fret assignments unknown.",
                               "Two velocity layers, two takes and two releases per root. No mutes."],
                  roots=roots,bytes_needed=0,downloaded_bytes=0)
    outside = [p for p,k in chosen.items() if abs(k-p)>1]
    if outside:
        return dict(report,status="outside_range",uncovered=outside)
    base = Path(cache).resolve()
    folder = base/"Samples"/"electric"
    if folder.parent.is_symlink() or folder.is_symlink():
        return dict(report,status="invalid_cache",error="sample folders cannot be links")
    regions,missing,bad = [],[],[]
    for k in roots:
        name,files = index[k]
        played = [p for p in pitches if chosen[p]==k]
        for (kind,i),(size,blob) in zip(SLOTS,files):
            path = folder/f"{name}_{kind}_rr{i}_2.wav"
            if path.exists() or path.is_symlink():
                if not _verified(path,size,blob):
                    bad.append(path.name)
            else:
                missing.append((path,size,blob))
            region = dict(path=str(path),root=k,key=[min(played),max(played)],rr=[name,i,2])
            if kind=="release":
                region.update(trigger="release",gain_db=-5,velocity=[1,127])
            else:
                region.update(attack=88,release=11466,velocity=[1,85] if kind=="vl1" else [86,127])
            regions.append(region)
    report["bytes_needed"] = sum(size for _,size,_ in missing)
    if links:
        report["optional_files"]=[dict(name=p.name,url=RAW+p.name,bytes=size,git_blob=blob) for p,size,blob in missing]
    if bad:
        return dict(report,status="invalid_cache",invalid=bad)
    if report["bytes_needed"]>budget:
        return dict(report,status="over_budget")
    if local:
        if fetch:raise ValueError("Choose local import or fetch")
        sources=[Path(local)/p.name for p,_,_ in missing]
        if not all(_verified(src,size,blob) for src,(_,size,blob) in zip(sources,missing)):
            raise ValueError("Missing or incorrect local pickup files. See --links.")
        folder.mkdir(parents=True,exist_ok=True)
        for src,(p,size,blob) in zip(sources,missing):
            with tempfile.TemporaryDirectory(dir=folder) as td:
                tmp=Path(td)/"asset"
                tmp.write_bytes(src.read_bytes())
                if not _verified(tmp,size,blob):raise ValueError("Input changed")
                os.link(tmp,p)
        return bank(chords,cache,budget)
    if missing and not fetch:
        return dict(report,status="missing")
    for path,size,blob in missing:
        try:
            _fetch(path,size,blob)
        except (OSError,ValueError,HTTPException) as err:
            return dict(report,status="fetch_failed",file=path.name,error=str(err))
        report["bytes_needed"] -= size
        report["downloaded_bytes"] += size
    return dict(report,status="ready",regions=regions)
