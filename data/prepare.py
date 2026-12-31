"""Use local metadata only. Run with Python 3, pandas and XlsxWriter."""
from pathlib import Path
import re, random, json, csv, zipfile, hashlib
import pandas as pd
import xlsxwriter

base = Path(__file__).resolve().parent
src = base / "sources"
out = base / "processed"
out.mkdir(exist_ok=True)
def save(frame, name):
    frame.to_csv(out / name, index=False, encoding="utf-8-sig")

def check_md5(path, checksum):
    assert 'md5:'+hashlib.md5(path.read_bytes()).hexdigest() == checksum, path

sdd = json.loads((src/'songdescriber.json').read_bytes())
for item in sdd['files']:
    if item['key'] in ('song_describer.csv','audio_metadata.tsv','audio_licenses.txt','datasheet.pdf'):
        check_md5(src/item['key'], item['checksum'])
caps = pd.read_csv(src/'song_describer.csv')
reserved = set(caps.track_id.map(lambda i:f'track_{i:07d}'))
meta = {}
for line in (src/'raw.meta.tsv').read_text('utf8').splitlines()[1:]:
    row=line.split('\t')
    if len(row)==9 and row[4]=='':
        del row[4]
    assert len(row)==8 and row[0] not in meta
    meta[row[0]]=row

rows=[]
for line in (src/'raw_30s_cleantags_50artists.tsv').read_text('utf8').splitlines()[1:]:
    tid,aid,album,path,duration,*tags=line.split('\t')
    m=meta[tid]
    assert m[1:3]==[aid,album]
    attrs=['|'.join(t.split('---',1)[1] for t in tags if t.startswith(k+'---'))
           for k in ('genre','instrument','mood/theme')]
    rows.append([tid,aid,album,m[3],m[4],float(duration),*attrs,m[7].replace('http:','https:'),tid in reserved])
tracks=pd.DataFrame(rows,columns='track_id artist_id album_id title artist duration_s genre instrument moodtheme track_url sdd_holdout'.split())
assert tracks.track_id.nunique()==len(tracks)==55609 and tracks.sdd_holdout.sum()==len(reserved)==706
save(tracks,'mtg_catalog.csv')
counts=tracks.moodtheme.str.split('|').explode()
save(counts[counts!=''].value_counts().rename_axis('tag').reset_index(name='tracks'),'mood_counts.csv')
print('tracks with mood tags',tracks.moodtheme.ne('').sum(), 'reserved',len(reserved),'valid caption IDs',caps.loc[caps.is_valid_subset==True,'track_id'].nunique())

zpath=src/'deam_replication.zip'
record=next(r for r in json.loads((src/'deam_zenodo.json').read_bytes())['hits']['hits'] if str(r['id'])=='23005409')
check_md5(zpath,record['files'][0]['checksum'])
with zipfile.ZipFile(zpath) as z:
    features=pd.read_csv(z.open('features/derived_122_feature_matrix.csv'))
    scores=pd.read_csv(z.open('results/released_vs_raw_annotation_audit.csv')).rename(columns={'SongId':'song_id'})
    split=pd.read_csv(z.open('splits/data_splits_70_20_10.csv'))
targets=['valence_mean','arousal_mean','valence_std','arousal_std']
deam=scores[['song_id',*targets]].merge(split,on='song_id',validate='1:1').merge(features,on='song_id',validate='1:1')
assert len(deam)==len(scores)==len(features)==len(split)==1802 and not deam[targets].isna().any().any()
save(deam,'deam_derived.csv')
print('missing',deam.isna().sum().sum(),deam.split.value_counts().to_dict())

# Sample by source tags for coverage. These strata are never training targets.
rng=random.Random(20261228)
groups=[('平静或放松',{'calm','relaxing','meditative'}),('运动或活力',{'sport','energetic','fast'}),
        ('旅行或轻快',{'travel','upbeat','groovy'}),('无情绪主题标签',set())]
pool=[r for r in tracks.itertuples() if not r.sdd_holdout and 90<=r.duration_s<=360 and
      r.title.strip() and r.artist.strip() and re.fullmatch(r'https://www.jamendo.com/track/\d+',r.track_url)]
sample=[]
artists=set()
for group,keywords in groups:
    candidates=[r for r in pool if (keywords.intersection(r.moodtheme.split('|')) if keywords else not r.moodtheme)]
    rng.shuffle(candidates)
    n=0
    for r in candidates:
        if r.artist_id in artists: continue
        sample.append((r,group))
        artists.add(r.artist_id)
        n+=1
        if n==10: break
    assert n==10
rng.shuffle(sample)
save(pd.DataFrame([[i,r.track_id,g,r.moodtheme] for i,(r,g) in enumerate(sample,1)],
                  columns=['no','track_id','stratum','source_moodtheme']),'pilot_key.csv')
book=base/'场景适配试标_40首.xlsx'
if book.exists():
    print('保留已有评分表',book)
    raise SystemExit
with (out/'pilot_links.csv').open(encoding='utf-8-sig',newline='') as f:
    links={row['track_id']:row['track_url'] for row in csv.DictReader(f)}
wb=xlsxwriter.Workbook(book,{'strings_to_formulas':False,'strings_to_urls':False})
ws=wb.add_worksheet('试听评分')
guide=wb.add_worksheet('评分说明')
def fmt(bg,fg='#18334C',bold=False,align='left',size=10):
    return wb.add_format({'font_name':'微软雅黑','font_size':size,'font_color':fg,'bold':bold,
        'align':align,'valign':'vcenter','bg_color':bg,'text_wrap':True})
bar=fmt('#15354B','white',True,size=14)
head=fmt('#146F70','white',True,'center')
note=fmt('#E3F3F2')
for sh in [ws,guide]:
    sh.hide_gridlines(2)
    sh.set_landscape()
    sh.fit_to_pages(1,0)
    sh.set_margins(.25,.25,.4,.4)
ws.set_tab_color('#146F70')
ws.merge_range('A1:L1','01    场景适配试标     /     40 首 · MTG-Jamendo',bar)
ws.merge_range('A2:L2','先看「评分说明」。点击曲目页，在可用且获准的情况下试听。0 不适合，1 勉强适合，2 适合，未知表示无法判断。留空表示待标。',note)
ws.set_row(0,34); ws.set_row(1,32); ws.set_row(2,26)
for j,(label,width) in enumerate(zip(['序号','曲名','艺人','曲目页','学习','运动','睡前放松','通勤','唤醒度','人声','依据或异常','曲目 ID'],[7,27,20,11,10,10,12,10,11,12,30,19])):
    ws.set_column(j,j,width)
    ws.write(2,j,label,head)
ws.freeze_panes(3,2)
ws.autofilter('A3:L43')
ws.repeat_rows(0,2)
colors=[fmt('#F3F7FA'),fmt('#FFFFFF')]
inputs=[fmt('#E1F3EF',align='center'),fmt('#EDF9F7',align='center')]
link=fmt('#E6F0FF','#1252A1',True,'center')
for i,(r,g) in enumerate(sample,3):
    ws.set_row(i,43)
    for j,v in enumerate([i-2,r.title,r.artist]):
        ws.write(i,j,v,colors[i%2])
    url=links.get(r.track_id,r.track_url)
    if url:
        ws.write_url(i,3,url,link,'打开 ↗')
    else:
        ws.write(i,3,'网页失效',colors[i%2])
    for j in range(4,11): ws.write_blank(i,j,None,inputs[i%2])
    ws.write(i,11,r.track_id,colors[i%2])
for area,options in [('E4:H43',['0','1','2','未知']),('I4:I43',['低','中','高','未知']),('J4:J43',['有','无','未知'])]:
    ws.data_validation(area,{'validate':'list','source':options,'error_message':'请从下拉列表选择。'})
guide.set_column('A:A',19)
guide.set_column('B:B',96)
guide.merge_range('A1:B1','02    评分说明     /     同一首歌可适合多个场景',bar)
guide.set_row(0,34)
for i,(k,v) in enumerate([
('先试 5 首','建议先试第 2、3、4、5、7 首。网页失效时可用有权使用的本地音频。无法试听或信息不足时填未知，并说明原因。'),
('评分尺度','0 表示明显干扰活动，1 表示可以接受但有干扰，2 表示适合持续播放。未知不计入负例。各场景独立打分。'),
('学习','设想安静阅读或做题。关注突变、歌词或突出旋律是否打断注意力。'),
('运动','设想中等强度的有氧运动。关注节拍是否清晰，能否保持运动节奏。'),
('睡前放松','设想临睡前安静休息。关注强烈鼓点、音量突变和紧张感。'),
('通勤','设想乘坐公交或地铁。关注音乐是否便于持续听，能否在短暂中断后继续听。'),
('唤醒度','按音乐整体给人的活跃程度选低、中、高。舒缓平稳为低，节奏明显但较温和为中，强劲激昂为高。与喜好分开记录。'),
('人声','如有演唱、说唱、对白或明显哼唱，标有。完整试听后确认没有人声才标无。只听片段无法排除人声时标未知。'),
('复核','完成后另存副本。由另一位评分者独立复核 10 首，讨论分歧，修订规则。试标数据仅用于检查可行性。'),
('来源与许可','Bogdanov 等，MTG-Jamendo，2019。抽样、重排并添加空白评分栏。元数据沿用 CC BY-NC-SA 4.0，仅供非商业研究。音频许可须逐曲核对。'),
('项目主页','https://github.com/MTG/mtg-jamendo-dataset'),
('许可条款','https://creativecommons.org/licenses/by-nc-sa/4.0/')],1):
    guide.set_row(i,44)
    guide.write(i,0,k,head)
    guide.write(i,1,v,colors[i%2])
wb.close()
