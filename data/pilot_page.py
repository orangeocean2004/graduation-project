"""Render an offline, blind rating form. No media is bundled or fetched."""
from pathlib import Path
import csv, json

ROOT=Path(__file__).resolve().parent
def read(name):
    with (ROOT/'processed'/name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))
catalog={r['track_id']:r for r in read('mtg_catalog.csv')}
links={r['track_id']:r['track_url'] for r in read('pilot_links.csv')}
tracks=[]
for p in read('pilot_key.csv'):
    tid=p['track_id']
    track={k:catalog[tid][k] for k in ('track_id','title','artist','duration_s')}
    track['track_url']=links[tid]
    tracks.append(track)
html=r"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>场景试听 · 第一轮</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f5ef;color:#183b38;font:15px/1.55 "Microsoft Yahei",sans-serif}
main{max-width:920px;margin:auto;padding:26px 18px}header,nav,.row,.actions{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
h1{font-size:23px;margin:0}h2{margin:3px 0;font-size:23px;overflow-wrap:anywhere}small,footer{font-size:13px;color:#55706e}section{margin:16px 0;padding:18px 24px;border-radius:18px;background:white;border:1px solid #dee6dd}
button,select,.btn,a{display:inline-block;cursor:pointer;background:white;border:1px solid #b8ceca;border-radius:9px;padding:8px 14px;color:#174f4b;font:inherit;text-decoration:none}
button:hover,.btn:hover,a:hover{background:#daf3e9}button:disabled{opacity:.45;cursor:default}
[hidden]{display:none!important}.active,.primary,.primary:hover{background:#116854;color:white;border-color:#116854}
.hero{background:#123e3d;color:white}.hero small{color:#cae0d8}.actions{justify-content:start;margin-top:15px}.row{padding:11px 0;border-bottom:1px solid #edf1ed}
.row small{display:block}.opts{display:flex;gap:6px;flex-wrap:wrap}.opts button{min-width:54px}
textarea{width:100%;padding:9px;border:1px solid #cddbd7;border-radius:8px;color:inherit;font:inherit;resize:vertical}
progress{display:block;width:100%;height:9px;margin:14px 0;accent-color:#116854}audio{width:100%;margin-top:9px}#save{font-size:13px}#filename{overflow-wrap:anywhere}
footer{margin:16px 0}footer a{padding:0;border:none;background:transparent;text-decoration:underline}
@media(max-width:640px){section{padding:13px}.opts button{padding:7px 11px}.row{display:block}.opts{margin-top:6px}}
</style><main>
<header><h1>场景试听 · 第一轮</h1><span id="count"></span><button id="export" class="primary">导出评分 JSON</button></header>
<progress id="bar" max="40" value="0"></progress>
<nav><select id="choose" aria-label="曲目序号"></select><span id="save" role="status"></span><button id="nextblank">下一首待评</button></nav>
<section class="hero"><small id="info"></small><h2 id="title"></h2><div id="artist"></div>
<div id="linkInfo" role="status"></div>
<div class="actions"><a id="url" target="_blank" rel="noopener noreferrer">打开 Jamendo 曲目页 ↗</a><button id="skip" hidden>跳到下一首有链接的曲目</button><label class="btn">选本地音频<input type="file" accept="audio/*" id="file" hidden></label>
<button id="missing">无法试听</button></div><small id="filename">仅选有使用权且与当前曲目对应的音频，文件留在本机。</small>
<audio controls hidden id="player"></audio></section>
<section><b>这首歌适合什么场景？</b><br><small>0 明显干扰　1 可以接受　2 适合持续播放　未知 缺少依据　·　再点一次取消</small>
<div id="fields"></div>
<p><label for="note">试听依据或异常</label></p><textarea id="note" rows="2" placeholder="例如，副歌突然加重鼓点，打断阅读"></textarea>
<nav><button id="back">上一首</button><span id="state"></span><button id="next" class="primary">下一首 →</button></nav></section>
<footer>建议先试评第 2、3、4、5、7 首。未听到可选“无法试听”，跳过则保留原评分。可分批完成，退出前导出备份。浏览器本地保存可能受隐私设置影响，换浏览器前请导出。<br>
本地文件不会上传。曲目信息来自 <a href="https://github.com/MTG/mtg-jamendo-dataset">MTG-Jamendo</a>，© Music Technology Group，已抽样、排序，沿用 <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/">CC BY-NC-SA 4.0</a>，仅供非商业研究。音频许可另计。
</footer></main>
<script>
const tracks=__TRACKS__, $=id=>document.getElementById(id)
const fields=[
['学习','安静阅读或做题，会不会分心？'],
['运动','中等强度有氧，能否跟着节拍持续运动？'],
['睡前放松','临睡前休息，留意突变和紧张感。'],
['通勤','公交或地铁中，播报打断后仍愿继续听记 2，偶尔想跳过记 1，经常想停掉记 0。'],
['唤醒度','音乐整体的活跃程度，与个人喜好分开。',['低','中','高','未知']],
['人声','演唱、哼唱或对白均算有。听完整首才能确认无。',['有','无','未知']]]
const key='mtg-pilot-20261228-v1', blank=()=>Object.fromEntries(fields.map(([k])=>[k,'']))
let data=tracks.map(t=>({track_id:t.track_id,...blank(),note:''})),index=Math.max(0,tracks.findIndex(t=>t.track_url)),objectURL=''
try{const last=JSON.parse(localStorage.getItem(key));if(last&&last.data.length===tracks.length&&last.data.every((d,i)=>d.track_id===tracks[i].track_id)){data=last.data;index=last.index}}catch{}
const full=r=>fields.every(([k])=>r[k]!=='')
function refresh(){
 let n=data.filter(full).length
 $('count').textContent='已记录 '+n+' / '+data.length+'　含未知'
 $('bar').value=n
 $('state').textContent=fields.filter(([k])=>data[index][k]!=='').length+' / 6 项'
 for(let i=0;i<tracks.length;i++)$('choose').options[i].text='第 '+(i+1)+' 首'+(tracks[i].track_url?'':'　网页失效')+(full(data[i])?'　✓':'')
 document.querySelectorAll('.opts button').forEach(b=>{const on=data[index][b.dataset.k]===b.textContent;b.classList.toggle('active',on);b.setAttribute('aria-pressed',on)})
}
function save(){
 try{localStorage.setItem(key,JSON.stringify({index,data}));$('save').textContent='已保存至本机浏览器'}
 catch{$('save').textContent='本地保存不可用，请及时导出'}
 refresh()
}
fields.forEach(([k,h,values])=>{
 let row=document.createElement('div');row.className='row'
 row.innerHTML='<div><b>'+k+'</b><small>'+h+'</small></div><div class="opts"></div>'
 for(const v of values||['0','1','2','未知']){
  let b=document.createElement('button');b.textContent=v;b.dataset.k=k
  b.onclick=()=>{data[index][k]=data[index][k]===v?'':v;save()}
  row.lastChild.append(b)
 }
 $('fields').append(row)
})
function stopAudio(){
 $('player').pause();$('player').removeAttribute('src');$('player').load();$('player').hidden=true
 if(objectURL)URL.revokeObjectURL(objectURL);objectURL=''
}
function show(i){
 stopAudio();index=i;let t=tracks[i],s=Math.round(Number(t.duration_s))
 $('choose').value=i;$('info').textContent=t.track_id+'　·　'+Math.floor(s/60)+' 分 '+s%60+' 秒'
 $('title').textContent=t.title;$('artist').textContent=t.artist
 $('url').hidden=!t.track_url;$('skip').hidden=!!t.track_url
 if(t.track_url){
  $('url').href=t.track_url
  $('linkInfo').textContent='在新标签页中点击播放，听完后返回这里评分。'
 }else{
  $('url').removeAttribute('href')
  $('linkInfo').textContent='官方曲目页返回 404。可用本地音频试听，或先跳过，评分不会改变。'
 }
 $('note').value=data[i].note;$('file').value='';$('filename').textContent='仅选有使用权且与当前曲目对应的音频，文件留在本机。'
 $('back').disabled=i===0;$('next').disabled=i===tracks.length-1
 save()
}
$('file').onchange=e=>{
 let f=e.target.files[0];if(!f)return
 stopAudio();objectURL=URL.createObjectURL(f);$('player').src=objectURL;$('player').hidden=false
 $('filename').textContent='请核对曲目文件　'+f.name
}
$('missing').onclick=()=>{
 if(fields.some(([k])=>data[index][k]!=='')&&!confirm('将当前曲目六项改为未知？'))return
 fields.forEach(([k])=>data[index][k]='未知')
 if(!data[index].note)data[index].note='无法试听'
 $('note').value=data[index].note;save()
}
$('note').oninput=e=>{data[index].note=e.target.value;save()}
function nextMatching(test){
 for(let n=1;n<=tracks.length;n++){
  let i=(index+n)%tracks.length
  if(test(i)){show(i);return true}
 }
 return false
}
$('skip').onclick=()=>nextMatching(i=>tracks[i].track_url&&!full(data[i]))||nextMatching(i=>tracks[i].track_url)
$('nextblank').onclick=()=>{
 if(!nextMatching(i=>!full(data[i])))$('save').textContent='全部已记录，可导出评分'
}
$('choose').onchange=e=>show(Number(e.target.value))
$('back').onclick=()=>show(index-1);$('next').onclick=()=>show(index+1)
$('export').onclick=()=>{
 let a=document.createElement('a')
 a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
 a.download='pilot-'+Date.now()+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)
}
tracks.forEach((t,i)=>$('choose').add(new Option('',i)));show(index)
</script></html>"""
(ROOT/'场景试听与评分.html').write_text(html.replace('__TRACKS__',json.dumps(tracks,ensure_ascii=False).replace('<',r'\u003c')),encoding='utf-8')
