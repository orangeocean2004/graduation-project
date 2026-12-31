"""Small MTG pilot. Predict presence of an uploader tag, not suitability."""
from pathlib import Path
import json, tarfile, hashlib
import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

ROOT = Path(__file__).resolve().parent
src = ROOT / 'sources' / 'mtg_features'
out = ROOT / 'results'
out.mkdir(exist_ok=True)
def manifest(name):
    return {line.split()[1]:line.split()[0] for line in (src/name).read_text().splitlines() if line.strip()}

prefix = 'autotagging_moodtheme_acousticbrainz'
hashes = manifest(prefix+'_sha256_tracks.txt')
packs = manifest(prefix+'_sha256_tars.txt')
catalog = pd.read_csv(ROOT/'processed/mtg_catalog.csv',keep_default_na=False).set_index('track_id',verify_integrity=True)
def track_id(name):
    return f'track_{int(Path(name).stem):07d}'

raw = {track_id(n) for n in manifest('raw_30s_acousticbrainz_sha256_tracks.txt')}
print('catalog coverage',len(set(catalog.index)&raw),'missing',sorted(set(catalog.index)-raw))
rows = {}
for name in sorted(packs)[:10]:
    file = src/name
    assert hashlib.sha256(file.read_bytes()).hexdigest()==packs[name]
    with tarfile.open(file) as archive:
        for item in archive:
            if not item.isfile() or not item.name.endswith('.json'):
                continue
            data = archive.extractfile(item).read()
            assert hashlib.sha256(data).hexdigest()==hashes[item.name]
            tid = track_id(item.name)
            assert tid in catalog.index and tid not in rows
            j = json.loads(data)
            x = {k:j['rhythm'][k] for k in ['bpm','danceability','onset_rate']}
            for attr in ['spectral_centroid','spectral_flux','spectral_rms','spectral_rolloff',
                         'zerocrossingrate','dissonance','spectral_complexity','spectral_energy']:
                for stat in ['mean','var']:
                    x[attr+'_'+stat] = j['lowlevel'][attr][stat]
            rows[tid] = x
assert set(rows)=={track_id(n) for n in hashes if int(n.split('/')[0])<10}
audio = pd.DataFrame.from_dict(rows,orient='index').sort_index()
assert np.isfinite(audio.values).all()
audio.to_csv(out/'mtg_audio_00_09.csv',index_label='track_id')
pilot=set(pd.read_csv(ROOT/'processed/pilot_key.csv').track_id)
part = catalog.loc[audio.index]
part = part.loc[~part.sdd_holdout & ~part.index.isin(pilot)].copy()
assert part.moodtheme.ne('').all()
print('matched',len(audio),'used',len(part),'features',audio.shape[1])
def tags(r):
    return {col+'_'+tag:1 for col in ['genre','instrument'] for tag in r[col].split('|') if tag}

tag_rows = [tags(r) for _,r in part.iterrows()]
audio_rows = audio.loc[part.index].to_dict(orient='records')
inputs = {'tags':tag_rows,'audio':audio_rows,
          'combined':[{**t,**a} for t,a in zip(tag_rows,audio_rows)]}
y = part.moodtheme.str.split('|').map(lambda ts:int('energetic' in ts)).to_numpy()
groups = part.artist_id.to_numpy()
cv = StratifiedGroupKFold(n_splits=5,shuffle=True,random_state=20261228)
metrics = []
predictions = pd.DataFrame({'track_id':part.index,'artist_id':groups,'tag_present':y})
for fold,(a,b) in enumerate(cv.split(part,y,groups),1):
    assert not set(groups[a]) & set(groups[b])
    assert 0 < y[b].sum() < len(b)
    scores = dict(fold=fold,n_train=len(a),n_eval=len(b),tag_count=y[b].sum(),constant_ap=y[b].mean())
    predictions.loc[b,'fold']=fold
    for name,inputs_i in inputs.items():
        model=make_pipeline(DictVectorizer(sparse=False),StandardScaler(),
                            LogisticRegression(C=0.1,max_iter=1000))
        model.fit([inputs_i[i] for i in a],y[a])
        p=model.predict_proba([inputs_i[i] for i in b])[:,1]
        scores[name+'_ap']=average_precision_score(y[b],p)
        predictions.loc[b,name]=p
    metrics.append(scores)
assert not predictions.isna().any().any()
predictions.to_csv(out/'mtg_tag_predictions.csv',index=False)
df=pd.DataFrame(metrics)
df.to_csv(out/'mtg_tag_metrics.csv',index=False)
print('artists',len(set(groups)), 'tagged',sum(y))
print(df.to_string(index=False))
print(df.filter(regex='_ap$').mean())
