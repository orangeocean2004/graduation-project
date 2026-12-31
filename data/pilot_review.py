"""Compare human ratings with an independent rater and a frozen AI pilot."""
from pathlib import Path
from zipfile import ZipFile
import json, sys, re
import xml.etree.ElementTree as ET
import pandas as pd
from sklearn.metrics import cohen_kappa_score

ROOT=Path(__file__).resolve().parent
P=ROOT/'processed'
SCENES=['学习','运动','睡前放松','通勤']
KEY='track_id'
UNK='未知'

def read_xlsx(file):
    with ZipFile(file) as z:
        strings=[]
        if 'xl/sharedStrings.xml' in z.namelist():
            strings=[''.join(t.text or '' for t in item.findall('.//{*}t'))
                     for item in ET.fromstring(z.read('xl/sharedStrings.xml'))]
        sheet=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
    for row in sheet.findall('.//{*}sheetData/{*}row'):
        idx=int(row.get('r'))
        if idx<3: continue
        cells={}
        for c in row.findall('{*}c'):
            col=re.match('[A-Z]+',c.get('r'))[0]
            if col not in 'EFGHL' or len(col)!=1: continue
            if c.find('{*}f') is not None: raise ValueError(f'请移除公式 {col}{idx}')
            v=c.findtext('{*}v') or ''
            if c.get('t')=='s': v=strings[int(v)]
            if c.get('t')=='inlineStr': v=''.join(t.text or '' for t in c.findall('.//{*}t'))
            cells[col]=v.strip()
        if idx==3:
            if [cells.get(k) for k in 'EFGHL']!=SCENES+['曲目 ID']:
                raise ValueError('评分模板表头不符')
        elif any(cells.values()):
            yield {key:cells.get(col,'') for col,key in zip('LEFGH',[KEY]+SCENES)}

def validate(rows,ids):
    df=pd.DataFrame(rows)
    if set([KEY]+SCENES)-set(df.columns): raise ValueError('缺少评分列')
    df=df.set_index(KEY,verify_integrity=True)
    if set(df.index)!=set(ids): raise ValueError('曲目 ID 与原始 40 首不一致')
    df=df.loc[ids,SCENES].fillna('').astype(str)
    if not df.isin(['','0','1','2',UNK]).all().all():
        raise ValueError('评分应为 0、1、2、未知或空白')
    return df

def load(path,ids):
    path=Path(path)
    if path.suffix.lower()=='.xlsx':rows=list(read_xlsx(path))
    elif path.suffix.lower()=='.json':
        rows=json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(rows,list) or not all(isinstance(r,dict) and 'note' in r for r in rows):
            raise ValueError('需要从人工评分页导出的 JSON')
    else: raise ValueError('仅接受原始试标表 XLSX 或网页导出的 JSON')
    return validate(rows,ids)

def compare(a,b,label):
    rows=[]
    for k in SCENES:
        valid=a[k].isin(['0','1','2']) & b[k].isin(['0','1','2'])
        x,y=a.loc[valid,k].astype(int),b.loc[valid,k].astype(int)
        kappa=None
        if len(x)>=2 and len(set(x)|set(y))>1:
            kappa=cohen_kappa_score(x,y,labels=[0,1,2],weights='linear')
        rows.append(dict(对比=label,场景=k,共同有效=len(x),完全一致=int(x.eq(y).sum()),
                         相差两级=int((x-y).abs().eq(2).sum()),平均绝对差=(x-y).abs().mean(),线性加权Kappa=kappa))
    return rows

def review(files,output):
    ids=pd.read_csv(P/'pilot_key.csv')[KEY].tolist()
    ai=validate(pd.read_csv(P/'pilot_ai_v1.csv',dtype=str),ids)
    if len(files)>2: raise ValueError('最多导入两份独立评分')
    if len(files)==2 and Path(files[0]).samefile(files[1]): raise ValueError('请使用不同的评分文件')
    frames=[load(f,ids) for f in files]
    main=frames[0] if frames else pd.DataFrame('',index=pd.Index(ids,name=KEY),columns=SCENES)
    counts=[]
    for label,frame in [('人工A',main),('AI预标注',ai)]+([('人工B',frames[1])] if len(frames)==2 else []):
        for k in SCENES:
            c=frame[k].value_counts()
            counts.append(dict(来源=label,场景=k,待填=c.get('',0),未知=c.get(UNK,0),
                               不适合=c.get('0',0),可以接受=c.get('1',0),适合=c.get('2',0)))
    audio=pd.read_csv(P/'pilot_audio.csv').set_index(KEY,verify_integrity=True).loc[ids]
    if audio.shape!=(40,19) or audio.isna().any().any():raise ValueError('试标特征异常')
    cat=pd.read_csv(P/'mtg_catalog.csv',keep_default_na=False).set_index(KEY).loc[ids]
    if cat.sdd_holdout.any() or cat.artist_id.nunique()!=40: raise ValueError('抽样分组异常')
    rows=main.reset_index().melt(id_vars=[KEY],var_name='scene',value_name='rating')
    rows=rows[rows.rating.isin(['0','1','2'])].copy()
    rows['source']='human_A'
    rows=rows.join(cat[['artist_id','genre','instrument']],on=KEY).join(audio,on=KEY)
    pairs=compare(main,ai,'人工A与AI')
    if len(frames)==2:pairs+=compare(main,frames[1],'人工A与人工B')
    output.mkdir(parents=True,exist_ok=True)
    for table,name in [(pd.DataFrame(counts),'coverage'),(pd.DataFrame(pairs),'agreement'),(rows,'human_features')]:
        table.to_csv(output/(name+'.csv'),index=False,encoding='utf-8-sig')
    print(pd.DataFrame(counts).to_string(index=False))
    print('有效人工场景评分',len(rows),'，输出目录',output)
    return rows,pairs

if __name__=='__main__':
    files=sys.argv[1:]
    target=ROOT/'results'/('pilot_review' if files else 'pilot_before_listening')
    review(files,target)
