"""Collect ONLY the 40 pilot feature records, verify before use. Offline by default."""
from pathlib import Path
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from urllib.request import urlopen
import csv, hashlib, io, json, math, sys, tarfile

ROOT = Path(__file__).resolve().parent
SRC = ROOT / 'sources' / 'mtg_features'
CACHE = SRC / 'pilot'
CACHE.mkdir(exist_ok=True)
SETS = ('autotagging_moodtheme','raw_30s')
HOSTS = ('https://cdn.freesound.org/mtg-jamendo/', 'https://essentia.upf.edu/documentation/datasets/mtg-jamendo/')

def read_manifest(ds, kind):
    path = SRC / f'{ds}_acousticbrainz_sha256_{kind}.txt'
    return {name: sha for sha,name in (l.split() for l in path.read_text().splitlines() if l.strip())}

def digest(data):
    return hashlib.sha256(data).hexdigest()

def features(b):
    j=json.loads(b)
    x={k:j['rhythm'][k] for k in ['bpm','danceability','onset_rate']}
    for attr in ['spectral_centroid','spectral_flux','spectral_rms','spectral_rolloff',
                 'zerocrossingrate','dissonance','spectral_complexity','spectral_energy']:
        for stat in ['mean','var']:
            x[attr+'_'+stat] = j['lowlevel'][attr][stat]
    if len(x)!=19 or not all(math.isfinite(v) for v in x.values()):
        raise ValueError('Invalid features')
    return x

def main():
    with (ROOT/'processed/pilot_key.csv').open(encoding='utf-8-sig') as f:
        ids=[r['track_id'] for r in csv.DictReader(f)]
    assert len(ids)==len(set(ids))==40
    tracks={ds:read_manifest(ds,'tracks') for ds in SETS}
    sums={ds:read_manifest(ds,'tars') for ds in SETS}
    info={}
    todo=defaultdict(list)
    for tid in ids:
        name=f'{tid[-2:]}/{int(tid[6:])}.json'
        ds=next(d for d in SETS if name in tracks[d])
        pack=f'{ds}_acousticbrainz-{tid[-2:]}.tar.gz'
        file=CACHE/(tid+'.json')
        sha=tracks[ds][name]
        if not file.exists() or digest(file.read_bytes())!=sha:
            todo[ds,pack].append((name,sha,file))
        info[tid]=(ds,pack,name,sha,file)
    def collect(pair):
        ds,pack=pair
        try:
            if (SRC/pack).exists():
                content=(SRC/pack).read_bytes()
            elif '--fetch' in sys.argv:
                for host in HOSTS:
                    try:
                        with urlopen(host+ds+'/acousticbrainz/'+pack,timeout=40) as resp:
                            content=resp.read(32000000)
                        if digest(content)==sums[ds][pack]:break
                    except OSError as exc:
                        print(pack,exc,flush=True)
                else: raise ValueError('mirror download failed')
            else: raise ValueError('use --fetch')
            if digest(content)!=sums[ds][pack]: raise ValueError('bad archive hash')
            with tarfile.open(fileobj=io.BytesIO(content),mode='r:gz') as ar:
                for name,sha,file in todo[pair]:
                    data=ar.extractfile(name).read()
                    if digest(data)!=sha: raise ValueError(name)
                    features(data)
                    file.write_bytes(data)
            print(pack,'OK',len(todo[pair]),flush=True)
        except Exception as e:
            print(pack,e,flush=True)
    with ThreadPoolExecutor(4) as pool: list(pool.map(collect,todo))
    rows=[]
    for tid,(ds,pack,name,sha,file) in info.items():
        b=file.read_bytes()
        if digest(b)!=sha: raise ValueError(tid)
        rows.append(dict(track_id=tid,**features(b)))
    with (ROOT/'processed/pilot_audio.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print('Verified',len(rows),'tracks')
if __name__=='__main__': main()
