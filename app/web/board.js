/* Original storyboard controls, adapted to the project's own media library. */
const thumbOf = n => url('thumb',{n});
const bigOf = n => url('media',{n});
const LAYNAME = {row:'并排',col:'上下',hero:'一大两小',grid:'四宫格'};
const pad = n => String(n).padStart(3,'0');
const clamp = (v,a,b) => Math.max(a,Math.min(b,v));
let sel=[],dense=false;
const durOf = s => s.d || 2.6;
const selSorted=()=>sel.slice().sort((a,b)=>a-b);
const ids=s=>s.t==='s'?[s.n]:s.n;
function shotDate(s){
  const d=DATA[ids(s)[0]], iso=s.d2 || (d.known ? d.date.replaceAll('.','-') : '');
  const day=iso && PJ.start ? Math.round((Date.parse(iso)-Date.parse(PJ.start))/86400000)+1 : 0;
  return {iso,day,txt:iso.replaceAll('-','.'),known:!!iso};
}
function dayInfo(sd) {
  return !sd.known ? '日期待补' : sd.txt.slice(5)+(sd.day>0?' · 第'+sd.day+'天':'');
}
function cardHTML(s,i){
  const sd=shotDate(s);
  return '<div class="card'+(sel.includes(i)?' sel':'')+'" data-i="'+i+'">'+
    '<span class="no">'+pad(i+1)+'</span>'+(s.t==='g'?'<span class="fmt">'+LAYNAME[s.lay]+'</span>':PJ.showCover && s.n===(PJ.cover||ids(shots[0])[0])?'<span class="fmt">封面</span>':'')+
    '<span class="zoom">看排版 ⤢</span><div class="pic '+(s.t==='g'?s.lay:'single')+'">'+
    ids(s).map(n=>'<img draggable="false" loading="lazy" src="'+thumbOf(n)+'" alt="">').join('')+
    '</div><div class="foot"><span>'+dayInfo(sd)+'</span><span>'+durOf(s).toFixed(1)+'s</span></div>'+
    '<div class="cap'+(s.c?'':' empty')+'">'+(s.c?esc(s.c):'＋ 写一句话')+'</div></div>';
}
function updateStat(){
  refreshMusic();
  const used=new Set(shots.flatMap(ids));
  const wrote=shots.filter(x=>x.c && x.c.trim()).length;
  $('stat').textContent=shots.length+' 个镜头 · '+used.size+' 张照片 · '+wrote+' 条批注 · '+fmtTime(totalDur());
  $('empty').hidden=!!shots.length;
  for(const k of ['publish','next','back','play','seek','toCover','toEnd','expand','audition']) $(k).disabled=!shots.length;
  $('chooseCover').disabled=!Object.keys(DATA).length;
  $('toCover').disabled=!PJ.showCover||!shots.length;
  $('days').textContent=PJ.start && PJ.end && PJ.end>=PJ.start?'共 '+(Math.round((Date.parse(PJ.end)-Date.parse(PJ.start))/86400000)+1)+' 天':'';
}
function render(){
  const g=$('grid');
  $('btnDense').hidden=mode!=='grid';
  $('btnEmoji').hidden=mode!=='write';
  $('hint').textContent=({grid:'拖动排序，Shift + 单击多选拼图，双击看原图。点照片下方写批注。',write:'每页建议 30 字以内。回车指定换行，单击缩略图预览排版。',dur:'修改日期后会重新计算天数。时长包含转场重叠的时间。'})[mode];
  g.innerHTML=shots.map(cardHTML).join('')+(shots.length?'<div class="tail" id="tail">＋ 添加照片</div>':'');
  g.classList.toggle('dense',dense);
  g.style.display=mode==='grid'?'':'none';
  $('writer').classList.toggle('on',mode==='write');
  $('durpanel').classList.toggle('on',mode==='dur');
  if(mode==='write')renderWriter();
  if(mode==='dur')renderDur();
  for(const pic of document.querySelectorAll('.wrow img,.drow img')){
    pic.onclick=()=>{focusIndex=+pic.parentElement.dataset.i+1;previewHere();};
  }
  updateStat();
  $('foot').classList.toggle('show',!!sel.length && mode==='grid');
  $('who').textContent='已选 '+sel.length+' 页';
  $('bSplit').disabled=!(sel.length===1 && shots[sel[0]]?.t==='g');
  $('pickCover').disabled=sel.length!==1;
  const n=sel.reduce((a,i)=>a+ids(shots[i]).length,0);
  $('bMrow').disabled=n<2||n>4||sel.length<2;
  $('bMcol').disabled=n<2||n>3||sel.length<2;
  $('bMhero').disabled=n!==3||sel.length<2;
  $('bMgrid').disabled=n!==4||sel.length<2;
  bindCards();
  if($('tail'))$('tail').onclick=()=>$('upload').click();
  if(sel.length)focusIndex=sel[0]+1;
  scheduleStill();
}
function stylePicker(i,s){
  function picker(key,choices){
    return '<select title="'+(key==='style'?'画面版式':'手绘图标')+'" data-option="'+key+'" data-row="'+i+'">'+Object.entries(choices).map(([v,t])=>'<option value="'+v+'" '+((s[key]||'auto')===v?'selected':'')+'>'+t+'</option>').join('')+'</select>';
  }
  const focus=s.t==='s' ? '<label class="focusCtl" '+(s.style==='full'?'':'hidden')+'>上下取景<input type="range" min="0" max="1" step=".01" data-option="focus" data-row="'+i+'" value="'+(s.focus??.46)+'"></label>' : '';
  const paper={journal:'手账纸',film:'胶片边框',editorial:'留白内页'}[PJ.theme];
  return '<span class="styles">'+focus+(s.t==='s'?picker('style',{auto:'自动排版',paper,left:'照片居左',right:'照片居右',center:'居中展示',full:'铺满画面'}):'')+
    (PJ.theme==='journal'?picker('icon',{auto:'自动图标',none:'无图标',stars:'星星',plane:'纸飞机',heart:'爱心',flag:'小旗',leaf:'叶子',food:'热汤',ball:'足球',sun:'落日',snow:'雪花'}):'')+'</span>';
}
function toParts(s){
  if(s.t==='s')return [s];
  const parts=structuredClone(s.parts||s.n.map(n=>({t:'s',n,d:2.6})));
  if(s.c && (!s.parts || s.c!==s.parts.map(p=>p.c).filter(Boolean).join('\n').slice(0,240)))parts[0].c=s.c;
  if(s.d2)parts[0].d2=s.d2;
  return parts;
}
function merge(lay){
  const sorted=selSorted(), group=sorted.map(i=>shots[i]), parts=group.flatMap(toParts);
  if(sorted.length<2||!({row:[2,3,4],col:[2,3],hero:[3],grid:[4]}[lay]||[]).includes(parts.length)){
    toast('所选照片的张数不适合这种版式'); return;
  }
  let merged={t:'g',lay,n:parts.map(p=>p.n),parts,
    d:clamp(Math.round(group.reduce((a,s)=>a+durOf(s),0)*6.2)/10,2.6,9),
    c:parts.map(s=>s.c).filter(Boolean).join('\n').slice(0,240)};
  if(parts[0].d2)merged.d2=parts[0].d2;
  shots=shots.filter((_,i)=>!sel.includes(i));
  shots.splice(sorted[0],0,merged);
  sel=[sorted[0]]; save();render();toast('已合并 '+parts.length+' 张，可随时拆开');
}
function splitShot(i){
  const s=shots[i]; if(s?.t!=='g')return;
  const parts=toParts(s);
  shots.splice(i,1,...parts);
  sel=parts.map((_,k)=>i+k); save();render();
}

/* ---------------- drag ---------------- */
let drag = null;
let scrollRAF = 0;

function bindCards(){
  const g = document.getElementById('grid');
  for(const card of g.querySelectorAll('.card')){
    card.addEventListener('pointerdown', onDown);

    const cp = card.querySelector('.cap');
    if(cp) cp.addEventListener('click', e => { e.stopPropagation(); setMode('write'); focusCap(+card.dataset.i); });
    const zb = card.querySelector('.zoom');
    if(zb) zb.addEventListener('click', e => { e.stopPropagation(); focusIndex=+card.dataset.i+1; previewHere(); });
  }
}

function onDown(e){
  if(e.button !== 0) return;
  if(e.target.closest && e.target.closest('.cap')) return;
  if(e.target.classList.contains('zoom')) return;
  const card = e.currentTarget;
  drag = {
    i:+card.dataset.i, card, x0:e.clientX, y0:e.clientY, pid:e.pointerId,
    active:false, lastX:e.clientX, lastY:e.clientY,
  };
  window.addEventListener('pointermove', onMove, {passive:false});
  window.addEventListener('pointerup', onUp);
  window.addEventListener('pointercancel', onUp);
}

function onMove(e){
  if(!drag || e.pointerId !== drag.pid) return;
  drag.lastX = e.clientX; drag.lastY = e.clientY;
  if(!drag.active){
    if(Math.abs(e.clientX-drag.x0) < 5 && Math.abs(e.clientY-drag.y0) < 5) return;
    startDrag();
  }
  e.preventDefault();
  moveFloating(e.clientX, e.clientY);
  updateSlot(e.clientX, e.clientY);
}

function startDrag(){
  const card = drag.card;
  const r = card.getBoundingClientRect();
  drag.active = true;
  drag.offX = drag.x0 - r.left;
  drag.offY = drag.y0 - r.top;
  drag.w = r.width; drag.h = r.height;
  drag.baseLeft = r.left; drag.baseTop = r.top;

  const clone = card.cloneNode(true);
  clone.classList.add('floating');
  clone.classList.remove('sel');
  clone.style.left = r.left + 'px';
  clone.style.top = r.top + 'px';
  clone.style.width = r.width + 'px';
  clone.style.height = r.height + 'px';
  if(sel.length > 1 && sel.includes(drag.i)){
    const b = document.createElement('span');
    b.className = 'badge'; b.textContent = sel.length + ' 张';
    clone.appendChild(b);
  }
  document.body.appendChild(clone);
  drag.clone = clone;

  const ph = document.createElement('div');
  ph.className = 'ph';
  ph.style.height = r.height + 'px';
  card.replaceWith(ph);
  drag.ph = ph;

  document.body.classList.add('dragging');

  drag.raf = requestAnimationFrame(autoScroll);
}

function moveFloating(x, y){
  const dx = x - drag.offX - drag.baseLeft;
  const dy = y - drag.offY - drag.baseTop;
  drag.clone.style.transform = 'translate3d('+dx+'px,'+dy+'px,0) scale(1.03)';
}



function updateSlot(x, y){
  const g = document.getElementById('grid');
  const ph = drag.ph;
  if(!ph) return;
  const all = [...g.children];
  const tail = all.find(n => n.id === 'tail') || null;
  const kids = all.filter(n => n !== ph && n !== tail);

  // reading-order insertion: walk the grid rows top→bottom, insert at the first cell
  // whose left half the pointer is over (or whose row the pointer is above)
  let idx = kids.length;
  for(let k = 0; k < kids.length; k++){
    const r = kids[k].getBoundingClientRect();
    if(!r.height) continue;
    if(y < r.top){ idx = k; break; }
    if(y <= r.bottom && x <= r.left + r.width * 0.5){ idx = k; break; }
  }
  const ref = kids[idx] || tail;
  if(ref){
    if(ph.nextElementSibling === ref) return;
    flipMove(()=> ref.before(ph));
  } else {
    if(ph === g.lastElementChild) return;
    flipMove(()=> g.appendChild(ph));
  }
}

function flipMove(mutate){
  const g = document.getElementById('grid');
  const before = new Map();
  for(const n of g.children) before.set(n, n.getBoundingClientRect());
  mutate();
  const after = new Map();
  for(const n of g.children) after.set(n, n.getBoundingClientRect());
  for(const [n, b] of before){
    if(!n.isConnected || n === drag.ph) continue;
    const a = after.get(n);
    if(!a) continue;
    const dx = b.left - a.left, dy = b.top - a.top;
    if(Math.abs(dx) < 0.5 && Math.abs(dy) < 0.5) continue;
    n.style.transition = 'none';
    n.style.transform = 'translate3d('+dx+'px,'+dy+'px,0)';
  }
  void g.offsetHeight;
  for(const n of g.children){
    if(n === drag.ph) continue;
    if(n.style.transform){
      n.style.transition = 'transform .26s cubic-bezier(.22,.75,.28,1)';
      n.style.transform = '';
    }
  }
}

function autoScroll(){
  if(!drag) return;
  const y = drag.lastY, h = window.innerHeight;
  let v = 0;
  if(y < 150) v = -(150 - y) * 0.42;
  else if(y > h - 150) v = (y - (h - 150)) * 0.42;
  if(v){
    v = clamp(v, -26, 26);
    window.scrollBy(0, v);
    updateSlot(drag.lastX, y);
  }
  drag.raf = requestAnimationFrame(autoScroll);
}

function onUp(e){
  if(!drag) return;
  const wasActive = drag.active;
  const d = drag;
  window.removeEventListener('pointermove', onMove);
  window.removeEventListener('pointerup', onUp);
  window.removeEventListener('pointercancel', onUp);
  cancelAnimationFrame(d.raf);
  document.body.classList.remove('dragging');

  if(!wasActive){
    drag = null;
    if(e.type==='pointercancel')return;
    const now=performance.now();
    if(lastPick.index===d.i && now-lastPick.time<370 && !e.shiftKey && lastPick.pid===pid){
      lastPick={}; openPreview(d.i); return;
    }
    lastPick={index:d.i,time:now,pid};
    clickSelect(d.i, e);
    return;
  }

  // settle the floating card onto the placeholder
  const pr = d.ph.getBoundingClientRect();
  const tx = pr.left - d.baseLeft, ty = pr.top - d.baseTop;
  d.clone.style.transition = 'transform .19s cubic-bezier(.2,.7,.3,1)';
  d.clone.style.transform = 'translate3d('+tx+'px,'+ty+'px,0) scale(1)';

  const grid = document.getElementById('grid');
  const set = new Set(sel.length > 1 && sel.includes(d.i) ? selSorted() : [d.i]);
  let before = 0;
  for(const el of grid.children){
    if(el === d.ph) break;
    const k = +el.dataset.i;
    if(!set.has(k)) before++;
  }

  const block = [...set].sort((a,b)=>a-b).map(i => shots[i]);
  const rest = shots.filter((_,i)=> !set.has(i));
  before = clamp(before, 0, rest.length);
  rest.splice(before, 0, ...block);
  shots = rest;
  sel = block.map((_,k)=> before + k);
  save();

  drag = null;
  setTimeout(()=>{
    d.clone.remove();
    render();
  }, 190);
}

function cancelDrag(){
  if(!drag) return;
  cancelAnimationFrame(drag.raf);
  window.removeEventListener('pointermove', onMove);
  window.removeEventListener('pointerup', onUp);
  window.removeEventListener('pointercancel', onUp);
  if(drag.clone) drag.clone.remove();
  document.body.classList.remove('dragging');
  drag = null;
  render();
  toast('已取消这次拖动');
}

let lastPick = {};
document.addEventListener('pointerdown',e=>{
  if(!e.target.closest('.card') || e.target.closest('.cap,.zoom'))lastPick={};
},true);
function clickSelect(i, e){
  focusIndex=i+1;
  if(e.shiftKey){
    sel = sel.includes(i) ? sel.filter(x=>x!==i) : sel.concat([i]);
  } else if(sel.length === 1 && sel[0] === i){
    sel = [];
  } else {
    sel = [i];
  }
  render();
}

/* ---------------- actions ---------------- */
function moveBlockTo(target){
  const idxs = selSorted();
  if(!idxs.length) return;
  const set = new Set(idxs);
  const block = idxs.map(i => shots[i]);
  const rest = shots.filter((_,i)=> !set.has(i));
  let before = 0;
  for(let i=0;i<target;i++) if(!set.has(i)) before++;
  before = clamp(before, 0, rest.length);
  rest.splice(before, 0, ...block);
  shots = rest; sel = block.map((_,k)=> before+k);
  save(); render();
}
function shiftBlock(delta){
  const idxs = selSorted();
  if(!idxs.length) return;
  const set = new Set(idxs);
  const block = idxs.map(i => shots[i]);
  const rest = shots.filter((_,i)=> !set.has(i));
  const lo = idxs[0];
  let start = 0;
  for(let i=0;i<lo;i++) if(!set.has(i)) start++;
  const ns = clamp(start+delta, 0, rest.length);
  if(ns === start) return;
  rest.splice(ns, 0, ...block);
  shots = rest; sel = block.map((_,k)=> ns+k);
  save(); render();
}
function delSel(){
  if(!sel.length) return;
  const set = new Set(sel);
  shots = shots.filter((_,i)=> !set.has(i));
  sel = []; save(); render(); toast('已移出分镜，可从「添加照片」加回');
}
function setDur(delta){
  if(!sel.length) return;
  for(const i of sel) shots[i].d = clamp(Math.round((durOf(shots[i])+delta)*10)/10, 0.8, 9);
  save(); render();
}

/* ---------------- preview ---------------- */
function openPreview(i){
  const s = shots[i], stage = document.getElementById('stage');
  if(!s) return;
  stage.className=''; stage.style.cssText='';
  if(s.t==='g' && s.lay==='hero'){
    stage.style.display='grid'; stage.style.gridTemplateColumns='1.6fr 1fr'; stage.style.gridTemplateRows='1fr 1fr';
    stage.innerHTML = '<img style="grid-row:span 2" src="'+bigOf(s.n[0])+'">' +
      s.n.slice(1).map(n=>'<img src="'+bigOf(n)+'">').join('');
  } else if(s.t==='g' && s.lay==='grid'){
    stage.style.display='grid'; stage.style.gridTemplateColumns='1fr 1fr'; stage.style.gridTemplateRows='1fr 1fr';
    stage.innerHTML = s.n.map(n=>'<img src="'+bigOf(n)+'">').join('');
  } else {
    stage.style.display='flex';
    if(s.t==='g' && s.lay==='col') stage.classList.add('layout-col');
    const imgs = (s.t==='s') ? [s.n] : s.n;
    stage.innerHTML = imgs.map(n=>'<img src="'+bigOf(n)+'">').join('');
  }
  document.getElementById('modal').classList.add('show');
}
document.getElementById('mclose').onclick = ()=> document.getElementById('modal').classList.remove('show');
document.getElementById('modal').onclick = e => { if(e.target.id==='modal') e.currentTarget.classList.remove('show'); };

/* ---------------- keyboard ---------------- */
document.addEventListener('keydown', e => {
  const tag = (e.target.tagName||'').toLowerCase();
  if(document.querySelector('dialog[open]') || tag==='input'||tag==='textarea'||tag==='select'||tag==='audio') return;
  if($('modal').classList.contains('show')){ if(e.key==='Escape')$('mclose').click(); return; }
  if (mode!=='grid' && e.key!=='Escape')return;
  if(e.key==='Escape'){
    if(document.getElementById('emojiPanel').classList.contains('on')){ document.getElementById('emojiPanel').classList.remove('on'); return; }
    if(drag && drag.active){ cancelDrag(); return; }
    if(document.getElementById('modal').classList.contains('show')) document.getElementById('modal').classList.remove('show');
    else if(sel.length){ sel=[]; render(); }
    return;
  }
  if(e.key==='Enter' && sel.length===1){ openPreview(sel[0]); return; }
  if(e.key==='Delete' || e.key==='Backspace'){ if(sel.length){ e.preventDefault(); delSel(); } return; }
  const step = e.shiftKey ? 5 : 1;
  if(e.key==='ArrowLeft'){ e.preventDefault(); shiftBlock(-step); }
  else if(e.key==='ArrowRight'){ e.preventDefault(); shiftBlock(step); }
  else if(e.key==='Home'){ e.preventDefault(); moveBlockTo(0); }
  else if(e.key==='End'){ e.preventDefault(); moveBlockTo(shots.length); }
});

/* ---------------- toolbar ---------------- */
document.getElementById('bLeft').onclick = ()=> shiftBlock(-1);
document.getElementById('bRight').onclick = ()=> shiftBlock(1);
document.getElementById('bFirst').onclick = ()=> moveBlockTo(0);
document.getElementById('bLast').onclick = ()=> moveBlockTo(shots.length);
document.getElementById('bMrow').onclick = ()=> merge('row');
document.getElementById('bMcol').onclick = ()=> merge('col');
document.getElementById('bMhero').onclick = ()=> merge('hero');
document.getElementById('bMgrid').onclick = ()=> merge('grid');
document.getElementById('bSplit').onclick = ()=> { if(sel.length===1) splitShot(sel[0]); };
document.getElementById('bDurDown').onclick = ()=> setDur(-0.2);
document.getElementById('bDurUp').onclick = ()=> setDur(0.2);
document.getElementById('bDel').onclick = delSel;
document.getElementById('bClear').onclick = ()=> { sel=[]; render(); };
/* ---------------- captions ---------------- */
let mode = 'grid';
let saveT = null;
function debounceSave(){ save(); }
function esc(t){ return String(t).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
function setMode(m){
  mode = m;sel=[];lastPick={}; if(m!=='write') $('emojiPanel').classList.remove('on');
  for(const b of document.querySelectorAll('#modeSeg button')) b.classList.toggle('on', b.dataset.mode === m);
  render();
}
function setDurOf(i, v){
  shots[i].d = clamp(Math.round(v * 10) / 10, 0.8, 9);
  save(); refreshDurRow(i); updateStat();
}
function setDurBy(i, delta){ setDurOf(i, durOf(shots[i]) + delta); }
function refreshDurRow(i){
  const row = document.querySelector('#durpanel .drow[data-i="' + i + '"]');
  if(!row) return;
  const v = durOf(shots[i]).toFixed(1);
  const num = row.querySelector('input[type=number]');
  const rng = row.querySelector('input[type=range]');
  if(num) num.value = v;
  if(rng) rng.value = v;
  $('filmLength').textContent=fmtTime(totalDur());
}
function renderDur(){
  const w = document.getElementById('durpanel');
  const rows = shots.map((s, i) => {
    const nums = (s.t === 's') ? [s.n] : s.n;
    const d = DATA[nums[0]];
    const sd = shotDate(s);
    const info = (s.t === 'g' ? (nums.length + ' 张 · ' + LAYNAME[s.lay]+' · ') : '') + dayInfo(sd)
                 + (s.d2 ? ' ·已改' : '') + ' · #' + nums.map(n => pad(n)).join(' #');
    const v = durOf(s).toFixed(1);
    return '<div class="drow" data-i="' + i + '">' +
      '<span class="dn">' + (i + 1) + '</span>' +
      '<img loading="lazy" src="'+thumbOf(nums[0])+'">' +
      '<span class="dinfo">' + info + '</span>' +
      '<span class="dctl">' +
        '<input type="date" class="ddate" data-ddate="' + i + '" value="' + (s.d2 || sd.iso) + '">' +
        (s.d2 ? '<button class="dreset" data-dreset="' + i + '" title="恢复原日期">↺</button>' : '') +
        '<button data-dstep="' + i + ':-1">−</button>' +
        '<input type="number" min="0.8" max="9" step="0.1" value="' + v + '" data-dnum="' + i + '">' +
        '<span class="du">s</span>' +
        '<button data-dstep="' + i + ':1">＋</button>' +
        '<input type="range" min="0.8" max="9" step="0.1" value="' + v + '" data-drng="' + i + '">' +
      '</span></div>';
  }).join('');
  w.innerHTML = '<div class="dbar"><span>全片总时长</span><b id="filmLength">' + fmtTime(totalDur()) + '</b>' +
    '<span class="sep">|</span><span>全部设为</span>' +
    [1.5, 2.0, 2.4, 2.8, 3.2, 4.0].map(v => '<button data-all="' + v + '">' + v.toFixed(1) + 's</button>').join('') +
    '<span class="sep">|</span><button id="rhythm">套用手账节奏</button><span>留空日期可恢复拍摄时间</span></div>' + rows;
  $('rhythm').onclick=applyRhythm;
  for(const inp of w.querySelectorAll('[data-ddate]')){
    const i = +inp.dataset.ddate;
    inp.onchange = () => {
      const v = inp.value;
      if(v) shots[i].d2 = v; else delete shots[i].d2;
      save(); render();
    };
  }
  for(const b of w.querySelectorAll('[data-dreset]')){
    const i = +b.dataset.dreset;
    b.onclick = () => { delete shots[i].d2; save(); render(); };
  }
  for(const b of w.querySelectorAll('[data-dstep]')){
    const [i, d] = b.dataset.dstep.split(':');
    b.onclick = () => setDurBy(+i, +d * 0.2);
  }
  for(const inp of w.querySelectorAll('[data-dnum]')){
    const i = +inp.dataset.dnum;
    inp.onchange = () => setDurOf(i, parseFloat(inp.value) || durOf(shots[i]));
  }
  for(const rng of w.querySelectorAll('[data-drng]')){
    const i = +rng.dataset.drng;
    rng.oninput = () => setDurOf(i, parseFloat(rng.value));
  }
  for(const b of w.querySelectorAll('[data-all]')){
    const v = parseFloat(b.dataset.all);
    b.onclick = () => {
      if(!confirm('把全部 ' + shots.length + ' 个镜头都设为 ' + v.toFixed(1) + ' 秒？（合并镜头也会被改成这个值）')) return;
      for(const s of shots) s.d = v;
      save(); renderDur(); updateStat();
    };
  }
}
function renderWriter(){
  const w = document.getElementById('writer');
  w.innerHTML = shots.map((s,i)=>{
    const nums = (s.t === 's') ? [s.n] : s.n;
    const d = DATA[nums[0]];
    const sd = shotDate(s);
    const meta = (s.t === 'g' ? (nums.length + ' 张合并 · ' + LAYNAME[s.lay]+' · ') : '') + dayInfo(sd)
                 + ' · ' + durOf(s).toFixed(1) + 's · #' + nums.map(n => pad(n)).join(' #');
    return '<div class="wrow" data-i="'+i+'">' +
      '<div class="wn">'+(i+1)+'</div>' +
      '<img loading="lazy" src="'+thumbOf(nums[0])+'">' +
      '<div><div class="wmeta">'+meta+stylePicker(i,s)+'</div>' +
      '<textarea maxlength="240" data-cap="'+i+'" rows="2" placeholder="这一页想写点什么…">'+esc(s.c||'')+'</textarea>' +
      '</div></div>';
  }).join('');
  for (const el of w.querySelectorAll('[data-option]')) {
    el.onchange=()=>{
      focusIndex=+el.dataset.row+1;
      const k=el.dataset.option;
      shots[+el.dataset.row][k]=k==='focus'? +el.value : el.value;
      if(k==='style')el.parentElement.querySelector('.focusCtl').hidden=el.value!=='full';
      save();
    };
  }
  for(const t of w.querySelectorAll('textarea')){
    const i = +t.dataset.cap;
    const grow = ()=>{ t.style.height = 'auto'; t.style.height = Math.max(54, t.scrollHeight) + 'px'; };
    if(t.value.includes('\n'))grow();
    t.addEventListener('input', ()=>{ focusIndex=i+1; shots[i].c = t.value; grow(); debounceSave(); updateStat(); });
    t.addEventListener('focus', ()=>{focusIndex=i+1; scheduleStill();});
  }
}
function focusCap(i){
  const row = document.querySelector('#writer .wrow[data-i="'+i+'"]');
  if(!row) return;
  try { row.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch(e) {}
  const t = row.querySelector('textarea');
  if(t){ t.focus(); }
}
const EMOJI = {
  '常用': ['😀','😄','😁','😊','🙂','😉','😍','🥰','😘','😎','🤩','🥳','😂','🤣','😅','🙃'],
  '心情': ['😭','😢','😤','😴','🤔','😮','🤯','😱','😇','🥺','😌','😏','❤️','💔','💕','✨'],
  '天气': ['☀️','🌙','⭐','🌈','☁️','🌧️','🌨️','❄️','⛄','🌊','🍂','🍁','🌿','🌸','🌻','🔥'],
  '运动': ['⚽','🏀','🏸','🏓','🎾','🥇','🏆','🏃','🚴','💪','👟','🥊','🎯','🏊','⛹️','🤾'],
  '吃喝': ['🍜','🍚','🍕','🍔','🍟','🍦','🍰','☕','🍺','🥤','🍢','🥟','🍲','🍉','🥢','🧋'],
  '学校': ['🏫','📚','✏️','📝','🎓','🎒','📖','🖊️','🗓️','📌','🏛️','🔬','🎨','🎵','🎤','🎬'],
  '城市': ['🏯','🗼','🏙️','🌉','🚇','🚄','🚲','🚌','🚕','🛫','🗺️','📍','🏠','🛏️','🚪','🪟'],
  '情绪': ['👍','👏','🙏','✌️','🤝','👌','✊','🤙','💯','✅','❌','❗','❓','🇨🇳','🎉','🎊'],
};
let lastTA = null;
function buildEmoji(){
  const p = document.getElementById('emojiPanel');
  p.innerHTML = Object.entries(EMOJI).map(([k, arr]) =>
    '<div class="eg">' + k + '</div><div class="egrid">' +
    arr.map(e => '<button class="eb" data-e="' + e + '">' + e + '</button>').join('') + '</div>').join('');
  for(const b of p.querySelectorAll('.eb')) b.onclick = () => insertEmoji(b.dataset.e);
}
document.addEventListener('focusin', e => {
  if(e.target && e.target.tagName === 'TEXTAREA') lastTA = e.target;
});
function insertEmoji(ch){
  let t = (lastTA && lastTA.isConnected) ? lastTA : document.querySelector('#writer textarea');
  if(!t){ toast('先切到「写字板」，点一下要加表情的那一页'); return; }
  const st = (t.selectionStart === null || t.selectionStart === undefined) ? t.value.length : t.selectionStart;
  const en = (t.selectionEnd === null || t.selectionEnd === undefined) ? st : t.selectionEnd;
  t.value = t.value.slice(0, st) + ch + t.value.slice(en);
  const pos = st + ch.length;
  t.focus();
  try { t.setSelectionRange(pos, pos); } catch(e) {}
  t.dispatchEvent(new Event('input', { bubbles: true }));
}
document.getElementById('btnEmoji').onclick = () => {
  const p = document.getElementById('emojiPanel');
  if(!p.classList.contains('on') && mode !== 'write') setMode('write');
  p.classList.toggle('on');
};

for(const b of document.querySelectorAll('#modeSeg button')){
  b.onclick = () => setMode(b.dataset.mode);
}
document.getElementById('btnDense').onclick = e => { dense=!dense; e.target.textContent = dense?'放大':'缩小'; render(); };
let toastT=null;
function toast(m){
  const t=document.getElementById('toast'); t.textContent=m; t.style.display='block';
  clearTimeout(toastT); toastT=setTimeout(()=> t.style.display='none', 3400);
}
