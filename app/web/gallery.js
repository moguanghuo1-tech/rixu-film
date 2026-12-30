'use strict';

// The selection is temporary. Only the final action adds photos to a project.
const openGallery = (() => {
  document.body.insertAdjacentHTML('beforeend', [
    '<dialog id="galleryDialog" aria-labelledby="galleryTitle">',
    ' <div class="section-title"><h1 id="galleryTitle">添加照片</h1><button id="galleryClose" class="link">关闭</button></div>',
    ' <div id="gallerySources">',
    '  <button id="importComputer"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="9" r="1.5"/><path d="m4 18 5-5 3 3 4-5 5 6"/></svg>选择照片</button>',
    '  <button id="emptyDir"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2.5 8V6a2 2 0 0 1 2-2h5l2.5 3h7.5a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2V8h19"/></svg>选择文件夹</button>',
    '  <button id="fromPhone"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 8V3h5m8 0h5v5m0 8v5h-5M8 21H3v-5M3 12h18"/><rect x="8" y="6" width="8" height="12" rx="1"/></svg>手机扫码</button>',
    ' </div>',
    ' <div class="galleryBar"><strong>照片库</strong><span id="galleryCount"></span>',
    '  <div id="galleryFilters" role="group" aria-label="筛选照片">',
    '   <button data-filter="all">全部</button><button data-filter="recent" title="最近 7 天导入的照片">最近导入</button>',
    '   <button data-filter="project" title="加入过当前作品的照片">本作品</button><button data-filter="unused" title="当前作品尚未使用的照片">未使用</button>',
    '  </div>',
    '  <button id="gallerySelect" class="link">全选</button>',
    ' </div>',
    ' <div id="galleryStatus" role="status"></div>',
    ' <div id="galleryGrid"></div>',
    ' <div id="galleryActions"><span id="galleryHint" role="status"></span><button class="link" id="galleryClear">清空选择</button>',
    '  <button id="galleryUse" class="gold" disabled>添加到分镜</button>',
    ' </div>',
    ' <div id="galleryStorage"><span id="galleryPath"></span><button class="link" id="galleryOpen">打开文件夹</button><button class="link" id="galleryMove">更改位置</button></div>',
    '</dialog>',
    '<dialog id="assetPreview" aria-label="照片预览">',
    ' <div class="section-title"><span id="assetInfo"></span><button id="assetClose" class="link">关闭预览</button></div>',
    ' <img id="assetImage" alt="照片预览">',
    ' <div class="buttons"><button id="assetPrev" aria-label="上一张">‹</button><span id="assetIndex"></span><button id="assetNext" aria-label="下一张">›</button>',
    '  <div class="spacer"></div><button id="assetToggle" class="gold"></button></div>',
    '</dialog>'
  ].join(''));

  const dialog=$('galleryDialog'), grid=$('galleryGrid'), preview=$('assetPreview');
  const selected=new Set(), project=new Set(), used=new Set();
  let generation=0, cover=false, coverHash='', filter='all', photos=[], visible=[], index=0, waitingForFolder=false;

  $('galleryClose').onclick=()=>dialog.close();
  dialog.onclose=()=>{
    if(dialog.open)return;
    grid.replaceChildren();
    photos=[];visible=[];
    selected.clear();project.clear();used.clear();
  };
  $('importComputer').onclick=()=>$('images').click();
  $('emptyDir').onclick=()=>$('folder').click();
  $('gallerySources').addEventListener('click',e=>{
    if(e.target.closest('button') && selected.size &&
      !confirm('新导入的照片会直接加入分镜。放弃当前已选的 '+selected.size+' 张照片，继续导入吗？')){
      e.stopPropagation();
    }
  },true);

  function description(p){
    const type=p.kind==='legacy'?'旧版副本':p.kind==='fast'?'快速':p.original?'高清':'仅有副本';
    return (p.known?p.date:'日期待补')+' · '+type;
  }
  function usage(p){
    return p.hash===coverHash?'封面':used.has(p.hash)?'已使用':'';
  }
  function syncSelection(){
    const count=selected.size;
    $('galleryClear').hidden=!count||cover;
    $('galleryUse').disabled=!count;
    $('galleryUse').textContent=cover?'设为封面':count?'添加 '+count+' 张':'添加到分镜';
    $('galleryHint').textContent=cover?'单选一张，正文顺序保持不变':
      count?'已选 '+count+' 张，按选择顺序添加到分镜末尾':'从照片库选择，或从电脑、手机直接添加';
    $('gallerySelect').hidden=cover||!visible.length;
    $('gallerySelect').textContent=visible.length && visible.every(p=>selected.has(p.hash))?'取消全选':'全选';
    if(preview.open)$('assetToggle').textContent=selected.has(visible[index].hash)?'取消选择':'选择这张';
    const order=new Map([...selected].map((hash,i)=>[hash,i+1]));
    for(const btn of grid.querySelectorAll('.asset')){
      const n=order.get(btn.dataset.hash);
      if(btn.getAttribute('aria-pressed')!==String(!!n))btn.setAttribute('aria-pressed',String(!!n));
      const marker=btn.querySelector('.assetNumber'), number=n?(cover?'✓':String(n)):'';
      if(marker.textContent!==number)marker.textContent=number;
    }
  }
  function toggle(p){
    if(selected.has(p.hash))selected.delete(p.hash);
    else{
      if(cover)selected.clear();
      selected.add(p.hash);
    }
    syncSelection();
  }
  $('galleryClear').onclick=()=>{selected.clear();syncSelection();};
  $('gallerySelect').onclick=()=>{
    const all=visible.every(p=>selected.has(p.hash));
    for(const p of visible)all?selected.delete(p.hash):selected.add(p.hash);
    syncSelection();
  };

  function makeTile(p,i){
    const tile=document.createElement('div');
    tile.className='assetTile';
    tile.innerHTML='<button class="asset"><img loading="lazy" decoding="async" alt=""><span class="assetMeta"></span><span class="assetBadge"></span><span class="assetNumber"></span></button>'+
      '<button class="assetZoom" title="放大预览"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="6.5"/><path d="m15 15 5 5M7 10h6m-3-3v6"/></svg></button>';
    const button=tile.querySelector('.asset');
    button.dataset.hash=p.hash;
    button.querySelector('img').src=url('gallery-thumb',{hash:p.hash});
    button.querySelector('.assetMeta').textContent=description(p);
    button.querySelector('.assetBadge').textContent=usage(p);
    button.onclick=()=>toggle(p);
    const zoom=tile.querySelector('.assetZoom');
    zoom.setAttribute('aria-label','预览第 '+(i+1)+' 张');
    zoom.onclick=()=>showPhoto(i);
    return tile;
  }
  function display(){
    const weekAgo=Date.now()/1000-7*86400;
    const checks={
      all:()=>true, recent:p=>p.added>=weekAgo,
      project:p=>project.has(p.hash), unused:p=>!usage(p)
    };
    visible=photos.filter(checks[filter]);
    for(const btn of $('galleryFilters').children)btn.setAttribute('aria-pressed',String(btn.dataset.filter===filter));
    $('galleryCount').textContent=visible.length+' 张';
    grid.replaceChildren(...visible.map(makeTile));
    if(!visible.length){
      grid.textContent=!photos.length?'添加的照片会自动保存在这里，新建作品也能继续使用。':
        ({recent:'近 7 天没有导入照片',project:'本作品还没有添加照片',unused:'这些照片都已在本作品中使用'})[filter];
    }
    grid.scrollTop=0;
    syncSelection();
  }
  $('galleryFilters').onclick=e=>{
    if(!e.target.dataset.filter)return;
    filter=e.target.dataset.filter;
    display();
  };

  function showPhoto(i){
    if(i<0||i>=visible.length)return;
    index=i;
    const p=visible[i], img=$('assetImage');
    img.onerror=()=>{img.onerror=null;img.src=url('gallery-thumb',{hash:p.hash});};
    img.src=url('gallery-preview',{hash:p.hash});
    $('assetInfo').textContent=description(p)+(usage(p)?' · '+usage(p):'');
    $('assetIndex').textContent=(i+1)+' / '+visible.length;
    $('assetPrev').disabled=!i;
    $('assetNext').disabled=i===visible.length-1;
    if(!preview.open)preview.showModal();
    $('assetToggle').textContent=selected.has(p.hash)?'取消选择':'选择这张';
  }
  $('assetToggle').onclick=()=>toggle(visible[index]);
  $('assetPrev').onclick=()=>showPhoto(index-1);
  $('assetNext').onclick=()=>showPhoto(index+1);
  $('assetClose').onclick=()=>preview.close();
  preview.onclose=()=>{$('assetImage').onerror=null;$('assetImage').removeAttribute('src');};
  preview.onkeydown=e=>{
    if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
      e.preventDefault();
      showPhoto(index+(e.key==='ArrowLeft'?-1:1));
    }
  };

  $('galleryUse').onclick=async()=>{
    if(loading||!selected.size)return;
    const hashes=[...selected], failures=[], added=[];
    dialog.close();
    beginBusy(cover?'正在设置封面':'正在添加照片',hashes.length);
    try{
      await flush();
      for(const [i,hash] of hashes.entries()){
        $('filename').textContent=(i+1)+' / '+hashes.length;
        try{
          const {photo}=await api('gallery-attach',{hash});
          DATA[photo.n]=photo;
          added.push({t:'s',n:photo.n,d:2.6});
        }catch(e){failures.push('第 '+(i+1)+' 张　'+e.message);}
        $('importProgress').value=i+1;
      }
      if(added.length){
        if(cover){
          PJ.cover=added[0].n;PJ.showCover=true;focusIndex=0;sel=[];
        }else{
          if(!shots.length)focusIndex=PJ.showCover?0:1;
          shots.push(...added);
          if(!PJ.cover)PJ.cover=ids(shots[0])[0];
        }
        save();syncFields();
        if(cover){render();previewHere();}
        else setMode('grid');
        await flush();
      }
    }catch(e){
      showMessage('未能保存作品',e.message);
      return;
    }finally{doneBusy();}
    const label=cover?(added.length?'已更新封面':'未能设置封面'):'已添加 '+added.length+' 张照片';
    if(failures.length)showMessage(label,failures.join('\n'));else toast(label);
  };

  function showPath(folder){
    $('galleryPath').textContent=$('galleryPath').title=folder;
  }
  $('galleryOpen').onclick=async()=>{
    try{await api('gallery-open',{});}
    catch(e){showMessage('无法打开照片库',e.message);}
  };
  async function move(path){
    if(!dialog.open||!path||loading)return;
    if(!confirm('将照片库复制到 '+path+' 下的新文件夹「照片库」，校验后改用新位置。原文件会保留。继续吗？'))return;
    beginBusy('正在复制并校验照片库');
    $('importProgress').removeAttribute('value');
    $('filename').textContent='请保持磁盘连接，原文件会保留';
    try{
      const result=await api('gallery-location',{path});
      showPath(result.folder);
      $('galleryStatus').textContent='当前照片库已保存到下方位置，原文件仍保留。';
    }catch(e){showMessage('无法更改保存位置',e.message);}
    finally{doneBusy();}
  }
  const host=window.chrome?.webview;
  host?.addEventListener('message',event=>{
    if(!waitingForFolder||typeof event.data!=='string')return;
    waitingForFolder=false;
    move(event.data);
  });
  $('galleryMove').onclick=()=>{
    if(host){waitingForFolder=true;host.postMessage('gallery-folder');}
    else move(prompt('输入保存位置的完整路径，程序会在该位置新建「照片库」文件夹。')?.trim());
  };

  return async function openGallery(pickingCover=false){
    if(!pid||loading||dialog.open)return;
    if(active)pause();
    const token=++generation;
    cover=pickingCover;
    photos=[];visible=[];filter='all';waitingForFolder=false;
    selected.clear();project.clear();used.clear();
    for(const p of Object.values(DATA))project.add(p.hash);
    for(const n of shots.flatMap(ids))used.add(DATA[n].hash);
    const coverId=PJ.cover||(shots.length?ids(shots[0])[0]:null);
    coverHash=PJ.showCover?DATA[coverId]?.hash:'';
    $('galleryTitle').textContent=cover?'选择封面':'添加照片';
    $('gallerySources').hidden=cover;
    $('galleryStatus').textContent='';
    $('galleryStorage').hidden=true;
    $('galleryFilters').inert=true;
    display();
    grid.textContent='正在整理照片库…';
    dialog.showModal();
    try{
      const result=await api('gallery');
      if(token!==generation||!dialog.open)return;
      photos=result.photos;
      showPath(result.folder);
      $('galleryStorage').hidden=$('galleryFilters').inert=false;
      const notes=[];
      if(result.added)notes.push('已收录 '+result.added+' 张旧版制作副本，重新导入相同文件可补齐原件。');
      if(result.skipped)notes.push(result.skipped+' 项无法读取，已跳过。');
      $('galleryStatus').textContent=notes.join(' ');
      display();
    }catch(e){
      if(token===generation && dialog.open)grid.textContent='照片库读取失败。'+e.message;
    }
  };
})();
