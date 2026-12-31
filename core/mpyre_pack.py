"""Decode public M-PYRE FSMP v1 sample slots, not firmware or a song.
Format documented in History Of Sky's GPL source eng_sample.c; independently
implemented IMA decoding. The band's recordings are CC BY 4.0. Keep attribution.
"""
import argparse,array,hashlib,json,pathlib,struct,sys,wave,zlib
STEP=(7,8,9,10,11,12,13,14,16,17,19,21,23,25,28,31,34,37,41,45,50,55,60,66,73,80,88,97,107,118,130,143,157,173,190,209,230,253,279,307,337,371,408,449,494,544,598,658,724,796,876,963,1060,1166,1282,1411,1552,1707,1878,2066,2272,2499,2749,3024,3327,3660,4026,4428,4871,5358,5894,6484,7132,7845,8630,9493,10442,11487,12635,13899,15289,16818,18500,20350,22385,24623,27086,29794,32767)
def decode(data,n,deemph):
    out=array.array('h');pred=ix=mem=0
    for t in range(n):
        code=(data[t//2]>>(4*(t%2)))&15;s=STEP[ix]
        diff=(s>>3)+(s if code&4 else 0)+(s>>1 if code&2 else 0)+(s>>2 if code&1 else 0)
        pred=max(-32768,min(32767,pred-diff if code&8 else pred+diff))
        ix=max(0,min(88,ix+(-1,-1,-1,-1,2,4,6,8)[code&7]))
        if deemph:
            mem+=((pred-mem)*4915)>>15;out.append(mem)
        else:out.append(pred)
    if sys.byteorder!='little':out.byteswap()
    return out.tobytes()
def parse(pack):
    if len(pack)!=4*81920:raise ValueError('M-PYRE pack needs four 80 KiB slots')
    result=[]
    for k,kind in enumerate(('guitar','guitar','palm','bass')):
        slot=pack[k*81920:(k+1)*81920];magic,v,c,_,name,n,crc,_,_=struct.unpack_from('<4sHBB8s4I',slot)
        if magic!=b'FSMP' or v!=1 or not 1<=c<=16 or n>81920-512 or zlib.crc32(slot[512:512+n])!=crc:raise ValueError('invalid slot or CRC')
        for j in range(c):
            off,count,ls,le,rate,root,pred,idx,lo,hi,flags=struct.unpack_from('<5I2h4B',slot,32+j*28)
            if not (0<count<=2*n and off+(count+1)//2<=n and ls<=le<count and 1<=rate<=262144 and 0<=root<=2032 and idx<=88 and lo<=hi<=127 and flags in (0,1,2,128,129,130)):raise ValueError('invalid sample zone')
            hz=round(44100*rate/65536)
            row={'file':f'mpyre-{kind}-{k+1}-{j+1}.wav','kind':kind,'root':root/16,'key':[lo,hi],'native_offsets':True,'source_rate':hz,'frames':count,'release':2600}
            if flags&3:row['loop']=[ls,le+1,'held',min(48,(le+1-ls)//4)]
            row['data']=decode(slot[512+off:512+off+(count+1)//2],count,bool(flags&128))
            result.append(row)
    return result
def extract(path,out):
    pack=pathlib.Path(path).read_bytes();rows=parse(pack);out=pathlib.Path(out);out.mkdir(parents=True,exist_ok=False)
    for row in rows:
        p=out/row['file']
        with wave.open(str(p),'wb') as w:w.setparams((1,2,row['source_rate'],0,'NONE',''));w.writeframes(row.pop('data'))
        row['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
    manifest={'schema':'ai-instrument.mpyre-bank/1','source':'History Of Sky, M-PYRE soundpack.bin, CC BY 4.0, https://github.com/HistoryOfSky/m-pyre','changes':'Decoded lossy IMA ADPCM and de-emphasised to PCM; preserved source root and loop metadata; sample playback approximates loop restart via PCM crossfade.','pack_sha256':hashlib.sha256(pack).hexdigest(),'samples':rows}
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (out/'regions.json').write_text(json.dumps(regions(manifest,out),indent=2)+'\n')
    return manifest
def regions(manifest,directory):
    """Ready-to-use explicit performance regions, with guitar open/palm articulations."""
    rows={'guitar':[],'bass':[]};base=pathlib.Path(directory).resolve()
    for r in manifest['samples']:
        kind=r['kind'];p=base/r['file']
        if p.parent!=base or hashlib.sha256(p.read_bytes()).hexdigest()!=r['sha256']:raise ValueError('local decoded asset mismatch')
        zone={k:r[k] for k in ('root','key','native_offsets','release','loop') if k in r}
        zone.update(path=str(p),articulation='palm' if kind=='palm' else 'open' if kind=='guitar' else 'default')
        rows['bass' if kind=='bass' else 'guitar'].append(zone)
    return rows
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('pack');p.add_argument('out');a=p.parse_args();print(json.dumps(extract(a.pack,a.out),separators=(',',':')))
