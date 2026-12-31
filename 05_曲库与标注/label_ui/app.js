'use strict';
const $ = id => document.getElementById(id);
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const tips = ['阅读或做题时会不会分心？','跟着节拍，能持续做有氧运动吗？','睡前听，能安心放松吗？','被报站打断后，还想继续听吗？'];
const statuses = {done:'已填 ✓', partial:'标注中', skip:'已跳过', empty:''};
const format = v => Number(v).toLocaleString('en-US');
const storage = 'tingji-v1';
let pref = {};
try { pref = JSON.parse(localStorage.getItem(storage)) || {}; } catch {}
let listener = pref.listener || '本人', pool = pref.pool || 'chinese';
let cfg, items = [], selected = -1, focusRow = 0, page = 0, total = 0, size = 40;
let counts, totals, loading = false, timer, audioURL, pending, lastError, reloadWanted = false;
const track = () => items[selected];
const audio = document.querySelector('audio');
const title = t => t.title_search || t.track_name;
const artist = t => t.artist_search || t.artists.replaceAll(';','、');
function remember() {
  try {
    localStorage.setItem(storage, JSON.stringify({listener, pool, page, tid:track()?.track_id,
      genre:$('genre').value, status:$('status').value, q:$('query').value}));
  } catch {}
}
async function api(path, body) {
  const r = await fetch('/api/'+path, {cache:'no-store', ...(body ? {method:'POST',
    headers:{'Content-Type':'application/json','X-Local-Label':'1'},body:JSON.stringify(body)} : {})});
  const result = await r.json().catch(()=>({detail:'请检查服务状态'}));
  if(!r.ok) throw Error(result.detail || '请求出错');
  return result;
}
function alertUser(msg, retry) {
  $('alert').replaceChildren(document.createTextNode(msg));
  if(retry) {
    const btn = el('button','重试');
    btn.onclick = retry;
    $('alert').append(btn);
  }
  $('alert').hidden = false;
}
function showStats(data) {
  ({counts, totals} = data);
  const valid = Object.values(counts).reduce((n,row)=>n+row[0]+row[1]+row[2],0);
  $('progress').textContent = '四项已填 '+format(totals.done||0)+' 首  ·  有效评分 '+format(valid)+' 项';
  $('sum').textContent = '四项已填 '+(totals.done||0)+' 首  /  标注中 '+(totals.partial||0)+' 首  /  已跳过 '+(totals.skip||0)+' 首';
  $('counts').replaceChildren();
  for(const [scene,row] of Object.entries(counts)) {
    const tr=el('tr');
    for(const n of [scene,...row]) tr.append(el('td',n));
    $('counts').append(tr);
  }
}
function clearAudio(){
  audio.pause();
  if(audioURL) {
    audio.removeAttribute('src');audio.load();
    URL.revokeObjectURL(audioURL);
    audioURL=null;
  }
  $('player').hidden=true;
  $('audioInput').value='';
}
function list() {
  $('list').replaceChildren();
  items.forEach((t,i)=>{
    const b=el('button',undefined,'song');
    const desc=el('div',undefined,'track');
    desc.append(el('b',title(t)),el('small',artist(t)));
    b.title=title(t)+' · '+artist(t)+' · '+t.album_name;
    b.append(el('span',undefined,'num'),desc,el('span',undefined,'badge'));
    b.onclick=()=>go(i);
    $('list').append(b);
  });
}
function highlight() {
  Array.from($('list').children).forEach((b,i)=>{
    b.classList.toggle('active',i===selected);
    b.children[0].textContent=i===selected?'♫':String(page*size+i+1).padStart(2,'0');
    b.children[2].textContent=statuses[items[i].status]||'';
  });
}
function select(i) {
  clearAudio();
  selected=i;
  const t=track();
  $('empty').hidden=!!t;$('panel').hidden=!t;
  $('saved').textContent=t?.rev?'✓ 已保存':'';
  highlight();
  remember();
  if(!t) return;
  const current=$('list').children[i];
  const a=current.getBoundingClientRect(),b=$('list').getBoundingClientRect();
  if(a.top<b.top||a.bottom>b.bottom) $('list').scrollTop+=a.top-b.top-(b.height-a.height)/2;
  const sec=Math.round(t.duration_ms/1000);
  $('duration').textContent='第 '+format(page*size+i+1)+' 首   /   '+format(total)+'　 ·　'+Math.floor(sec/60)+':'+String(sec%60).padStart(2,'0');
  $('title').textContent=title(t);
  $('title').title=t.track_name;
  $('artist').textContent=artist(t);
  $('artist').title=t.artists;
  $('album').textContent='专辑 · '+t.album_name;
  $('album').title=t.album_name+' · '+t.track_id;
  $('spotify').href='https://open.spotify.com/track/'+t.track_id;
  $('prev').disabled=!page&&!i;
  $('next').textContent=page*size+i+1===total?'完成本轮 ✓':'下一首 →';
  $('note').value=t.data['备注']||'';
  for(const sel of $('details').querySelectorAll('select')) sel.value=t.data[sel.name]||'';
  focusRow=Math.max(0,cfg.scenes.findIndex(s=>!(s in t.data)));
  paintScores();
}
async function load(p=0, wanted=null) {
  if(loading) {reloadWanted=true;return;}
  if(!await flush())return;
  loading=true;
  const params = new URLSearchParams({listener,pool,genre:$('genre').value,status:$('status').value,
    q:$('query').value,page:p});
  document.querySelector('article').inert=true;
  $('count').textContent='查询中…';
  try {
    const result=await api('tracks?'+params);
    ({page,items,total,size}=result);
    $('alert').hidden=true;
    $('user').textContent='评分者 · '+listener;
    $('count').textContent=format(total)+' 首';
    $('page').textContent=(total?page+1:0)+' / '+Math.ceil(total/size);
    $('nextPage').disabled=(page+1)*size>=total;
    $('prevPage').disabled=!page;
    document.querySelectorAll('#pools button').forEach(b=>b.classList.toggle('chosen',b.value===pool));
    showStats(result);
    list();
    select(wanted===-1?items.length-1:Math.max(0,items.findIndex(t=>t.track_id===wanted)));
  } catch(e) {
    items=[];select(-1);$('count').textContent='查询失败';
    alertUser('读取失败：'+e.message,()=>load(p,wanted));
  } finally {
    loading=false;document.querySelector('article').inert=false;
    if(reloadWanted){reloadWanted=false;load();}
  }
}
function paintScores(){
  const vals=track().data;
  $('dots').replaceChildren();
  Array.from($('scenes').children).forEach((row,i)=>{
    const v=vals[cfg.scenes[i]];
    row.classList.toggle('selected',i===focusRow);
    row.querySelectorAll('button').forEach(b=>{
      b.classList.toggle('pick',b.dataset.v===v);
      b.setAttribute('aria-pressed',String(b.dataset.v===v));
    });
    $('dots').append(el('i',undefined,v===undefined?'':'full'));
  });
}
function rate(i,v,toggle=false){
  if(!track()||loading)return;
  const k=cfg.scenes[i];
  if(toggle && track().data[k]===v)v='';
  change(k,v);
  const missing=cfg.scenes.findIndex((s,j)=>j>i && !(s in track().data));
  focusRow=!v?i:missing>=0?missing:cfg.scenes.findIndex(s=>!(s in track().data));
  paintScores();
}
function setupRows(){
  cfg.scenes.forEach((scene,i)=>{
    const row=el('div',undefined,'score');
    const prompt=el('div',undefined,'prompt');
    prompt.append(el('b',scene),el('div',tips[i],'hint'));
    prompt.onclick=()=>{focusRow=i;paintScores();};
    const group=el('div',undefined,'scale');
    ['0  不适合','1  可以接受','2  适合','?  未知'].forEach((s,j)=>{
      const b=el('button',s);
      b.dataset.v=cfg.options[scene][j];
      b.setAttribute('aria-label',scene+' '+s);
      b.onclick=()=>rate(i,b.dataset.v,true);
      group.append(b);
    });
    row.append(prompt,group);$('scenes').append(row);
  });
  for(const [k,options] of Object.entries(cfg.options)){
    if(cfg.scenes.includes(k))continue;
    const label=el('label',k),sel=el('select');
    sel.name=k;
    sel.add(new Option('未填',''));
    for(const option of options)sel.add(new Option(option,option));
    sel.onchange=()=>change(k,sel.value);
    label.append(sel);$('details').append(label);
  }
}
function change(field,value){
  const t=track();
  if(value)t.data[field]=value;
  else delete t.data[field];
  t.dirty=true;
  $('saved').textContent='保存中…';
  clearTimeout(timer);
  timer=setTimeout(flush,field==='备注'?350:80);
}
async function flush(){
  clearTimeout(timer);
  if(pending) {
    await pending;
    if(lastError)return false;
    return flush();
  }
  const t=track();
  if(!t || !t.dirty)return !lastError;
  t.dirty=false;
  pending=api('save',{listener,track_id:t.track_id,data:t.data,rev:t.rev}).then(result=>{
    t.rev=result.rev;t.status=result.status;
    lastError=null;$('alert').hidden=true;
    showStats(result);highlight();
    $('saved').textContent=t.dirty?'保存中…':'✓ 已保存';
  }).catch(e=>{
    lastError=e;t.dirty=true;
    $('saved').textContent='未保存';
    alertUser('未能保存：'+e.message,flush);
  }).finally(()=>{pending=null;});
  await pending;
  if(lastError)return false;
  return t.dirty?flush():true;
}
async function go(i) {
  if(loading||!await flush())return;
  if(i<0) {if(page)load(page-1,-1);return;}
  if(i>=items.length){
    if((page+1)*size<total)load(page+1);
    else if($('status').value)load();
    else $('saved').textContent='已到本轮末尾';
    return;
  }
  select(i);
}
function skip(){
  const t=track();
  if(!t || loading)return;
  if(!cfg.scenes.some(s=>s in t.data) && !t.data['熟悉程度'])change('熟悉程度','不熟悉');
  go(selected+1);
}
async function openModal(view,name){
  if(loading||!await flush())return;
  $('modalTitle').textContent=name;
  for(const v of ['user','stats','files'])$(v+'View').hidden=v!==view;
  $('name').value=listener;
  $('result').textContent='';
  for(const fmt of ['json','csv'])$(fmt).href='/api/export?'+new URLSearchParams({listener,fmt});
  $('modal').showModal();
  if(view==='user')$('name').select();
}
async function start(){
  cfg=await api('config');
  setupRows();
  for(const g of cfg.genres)$('genre').add(new Option(g,g));
  for(const n of new Set([listener,'本人',...cfg.listeners]))$('names').append(new Option(n,n));
  $('query').value=pref.q||'';
  $('genre').value=pref.genre||'';
  $('status').value=pref.status||'';
  $('note').oninput=()=>change('备注',$('note').value);
  $('prev').onclick=()=>go(selected-1);
  $('next').onclick=()=>go(selected+1);
  $('skip').onclick=skip;
  $('prevPage').onclick=()=>load(page-1);
  $('nextPage').onclick=()=>load(page+1);
  $('reset').onclick=()=>{
    $('query').value=$('genre').value=$('status').value='';pool='all';load();
  };
  $('audioBtn').onclick=()=>$('audioInput').click();
  $('audioInput').onchange=()=>{
    const file=$('audioInput').files[0];
    if(!file)return;
    clearAudio();
    $('fileName').textContent=file.name+' · 请核对曲目版本，仅在本机播放';
    $('player').hidden=false;
    audioURL=URL.createObjectURL(file);audio.src=audioURL;
    audio.play().catch(()=>{if(audioURL)$('fileName').textContent='请尝试手动播放或更换浏览器支持的文件';});
  };
  let debounce;
  $('query').oninput=()=>{
    clearTimeout(debounce);debounce=setTimeout(()=>load(),260);
  };
  $('query').onkeydown=e=>{
    if(e.key==='Enter'&&!e.isComposing){
      clearTimeout(debounce);
      $('query').blur();
      load();
    }
  };
  $('genre').onchange=$('status').onchange=()=>load();
  document.querySelectorAll('#pools button').forEach(b=>b.onclick=()=>{
    pool=b.value;$('genre').value='';load();
  });
  $('close').onclick=()=>$('modal').close();
  $('stats').onclick=()=>openModal('stats','标注统计');
  $('user').onclick=()=>openModal('user','切换评分者');
  $('files').onclick=()=>openModal('files','导入与导出 · '+listener);
  $('userForm').onsubmit=async e=>{
    e.preventDefault();
    const name=$('name').value.trim();
    if(!name)return;
    listener=name;
    $('names').append(new Option(name,name));
    $('modal').close();$('status').value='';
    await load(page,track()?.track_id);
  };
  $('import').onclick=async()=>{
    $('import').disabled=true;$('result').textContent='正在核对原表…';
    try {
      const result=await api('import',{listener,book:Number($('book').value)});
      $('result').textContent='已填 '+result.filled+' 行，更新 '+result.added+' 行，跳过冲突 '+result.conflicts.length+' 行。'+
        (result.conflicts.length?'请复核行号 '+result.conflicts.slice(0,20).join('、'):'');
      await load(page,track()?.track_id);
    } catch(e){$('result').textContent=e.message;}
    finally{$('import').disabled=false;}
  };
  window.addEventListener('keydown',e=>{
    if($('modal').open||e.ctrlKey||e.metaKey||e.altKey||e.isComposing||loading||
       ['INPUT','TEXTAREA','SELECT','AUDIO'].includes(e.target.tagName))return;
    const k=e.key;
    if(k==='/'){e.preventDefault();$('query').focus();return;}
    if(!track())return;
    if(['0','1','2','?','？'].includes(k)){
      if(!e.repeat&&focusRow>=0)rate(focusRow,k==='?'||k==='？'?'未知':k);
    }else if(k==='ArrowUp'||k==='ArrowDown'){
      focusRow=focusRow<0?(k==='ArrowUp'?3:0):(focusRow+(k==='ArrowUp'?3:1))%4;paintScores();
    }else if(k==='ArrowRight'||(k==='Enter'&&e.target===document.body))go(selected+1);
    else if(k==='ArrowLeft')go(selected-1);
    else if(k==='s'||k==='S')skip();
    else return;
    e.preventDefault();
  });
  window.addEventListener('beforeunload',e=>{
    if(pending||track()?.dirty){flush();e.preventDefault();e.returnValue='';}
  });
  await load(pref.page||0,pref.tid);
}
start().catch(e=>alertUser('启动失败：'+e.message,()=>location.reload()));
