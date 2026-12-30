'use strict';

let tracks=[],missingMusic='';
function selectedTrack(){
  if(PJ.autoMusic || !PJ.music)return null;
  return tracks.find(t=>t.key===PJ.music.key)||PJ.music;
}
function songOffset(song,seconds){
  if(!song?.cue || !song.length || seconds>=song.length*.8)return 0;
  return Math.round(1000*Math.max(0,Math.min(song.length-seconds-1,song.cue-Math.min(8,seconds*.3))))/1000;
}
function refreshMusic(){
  const track=selectedTrack(),label=$('song'),sound=$('sound');
  const missing=track&&track.key===missingMusic;
  label.textContent=missing?'配乐文件缺失':track?track.title||track.name:'未选配乐 · 静音导出';
  label.title=track?[track.name,track.provider,track.license].filter(Boolean).join(' · '):'选择歌曲并点「使用」后才会添加配乐';
  $('removeMusic').hidden=!track;
  const src=track&&!missing?url('music',{key:track.key}):'';
  if((sound.getAttribute('src')||'')!==src){
    if(src)sound.setAttribute('src',src);
    else sound.removeAttribute('src');
    sound.load();
  }
}

(()=>{
  const host=window.chrome?.webview;
  const dialog=document.createElement('dialog');
  dialog.id='musicDialog';
  dialog.setAttribute('aria-labelledby','songHeading');
  dialog.innerHTML=
    '<div class="section-title">'+
      '<h1 id="songHeading">搜索配乐</h1><span id="songFilmTime"></span><span class="spacer"></span>'+
      '<button id="songClose" class="link">关闭</button>'+
    '</div>'+
    '<div id="songModes" role="group" aria-label="选择音乐来源">'+
      '<button data-mode="site">下歌宝</button><button data-mode="catalog">署名曲库</button><button data-mode="saved">已下载</button>'+
    '</div>'+
    '<form id="songForm">'+
      '<input id="songQuery" type="search" placeholder="输入歌名或歌手" aria-label="搜索歌名或歌手" maxlength="80" autocomplete="off" autofocus>'+
      '<button id="songSearch" class="gold">搜索</button>'+
    '</form>'+
    '<div id="songGuide">'+
      '<strong>你选歌，日序接收</strong>'+
      '<p>在浏览器完成验证，选择直接下载 MP3。日序会检查新下载的歌曲，试听后点「使用」才会加入影片。</p>'+
      '<button class="link" id="siteHome">打开下歌宝首页 ↗</button>'+
      '<button class="link" id="siteEmbedded">在应用内选歌</button></div>'+
    '<div id="siteWait" role="status" hidden>'+
      '<strong>正在等你选歌 <span id="siteTime"></span></strong>'+
      '<p>请在网页完成验证，选「下载歌曲」里的 MP3 直下通道。存到系统「下载」后，日序会自动接收，来源不明时再请你核对。</p>'+
      '<button id="stopSite">停止接收</button></div>'+
    '<div id="directPanel" hidden>'+
      '<label for="directSong">已有 MP3 直链？</label>'+
      '<input type="text" id="directSong" autocomplete="off" spellcheck="false" aria-describedby="directNote" placeholder="Ctrl + V 粘贴 HTTPS 直链，立即下载">'+
      '<small id="directNote">仅限有权使用的音频文件。夸克网盘分享页需要在网盘里操作。</small></div>'+
    '<div id="songNotice" role="status"></div>'+
    '<div id="songResults" role="list" aria-label="可用配乐"></div>'+
    '<div id="songPages" hidden><button id="songPrev">上一页</button><span></span><button id="songNext">下一页</button></div>'+
    '<div id="songMessage" role="alert" hidden></div>'+
    '<div id="songPlayer" hidden><span id="songPlaying"></span>'+
      '<audio id="auditionMusic" controls controlslist="nodownload" preload="none"></audio></div>'+
    '<small id="songFoot" class="songFoot"></small>';
  document.body.append(dialog);
  const audio=$('auditionMusic'),query=$('songQuery'),list=$('songResults'),notice=$('songNotice');
  const modes=[...$('songModes').querySelectorAll('button')];
  let requestId=0,actionId=0,mode='site',pending=false,page=0;
  const foot={
    site:'仅接收单首 MP3，最大 32 MB。公开发布前，请确认音乐的使用权限。',
    catalog:'曲目来自 Josh Woodward 和 Kevin MacLeod。首次试听或使用在线曲目时下载，导出时附署名。',
    saved:'下载过的歌曲可以离线使用。再次使用下歌宝歌曲前，请确认发布所需的音乐授权。'
  };
  const direct=$('directSong');
  function directPanel(visible){
    direct.value='';
    $('directPanel').hidden=!visible||!host||mode!=='site';
  }
  function applyTrack(track){
    pause();
    PJ.autoMusic=false;
    PJ.music=track;
    missingMusic='';
    refreshMusic();
    save();
    if(dialog.open)dialog.close();
  }
  $('removeMusic').onclick=()=>applyTrack(null);
  $('songClose').onclick=()=>dialog.close();
  function feedback(message=''){
    $('songMessage').textContent=message;
    $('songMessage').hidden=!message;
  }
  function stopAudition(){
    audio.pause();
    audio.removeAttribute('src');
    audio.load();
    $('songPlayer').hidden=true;
  }
  let waitTimer=0;
  function waiting(active){
    clearInterval(waitTimer);
    $('siteWait').hidden=!active;
    $('songForm').hidden=active;
    if(!active)return;
    $('songGuide').hidden=true;
    const until=Date.now()+300000;
    const tick=()=>{
      const sec=Math.max(0,Math.ceil((until-Date.now())/1000));
      $('siteTime').textContent=Math.floor(sec/60)+':'+String(sec%60).padStart(2,'0');
      if(!sec && pending==='xiagebao-browser'){
        cancelSite();
        feedback('5 分钟已到。需要继续时请重新搜索。');
      }
    };
    tick();
    waitTimer=setInterval(tick,500);
  }
  function cancelSite(){
    const wasBrowser=pending==='xiagebao-browser';
    pending=false;
    waiting(false);
    if(wasBrowser)host?.postMessage('xiagebao-browser-cancel');
    $('songGuide').hidden=mode!=='site'||!host;
    directPanel(dialog.open);
  }
  $('stopSite').onclick=()=>{cancelSite();query.focus();};
  window.addEventListener('pagehide',cancelSite);
  dialog.onclose=()=>{
    cancelSite();
    requestId++;actionId++;
    stopAudition();
    feedback();
  };

  async function choose(song,listen,button){
    const action=++actionId;
    stopAudition();
    const label=button.textContent;
    button.textContent='准备中';
    button.disabled=true;
    feedback(song.saved||song.match?'':'正在获取「'+song.title+'」…');
    try{
      const track=await api('song-prepare',{key:song.key});
      if(!dialog.open||action!==actionId)return;
      feedback();
      if(!listen){applyTrack(track);return;}
      if(track.saved){
        const info=button.closest('.songItem');
        info.querySelector('small').textContent=details(track);
        info.querySelector('time').textContent=fmtTime(track.length);
      }
      $('songPlaying').textContent='试听 · '+track.name;
      $('songPlaying').title=track.source||track.name;
      $('songPlayer').hidden=false;
      audio.src=url('music',{key:track.key});
      audio.currentTime=songOffset(track,totalDur());
      await audio.play();
    }catch(err){
      if(!dialog.open||action!==actionId)return;
      feedback(err.name==='NotAllowedError'?'请在下方播放器中点击播放':err.name==='NotSupportedError'?
        '这首歌暂时无法播放，请换一首':err.message==='Failed to fetch'?'连接中断，请稍后重试':err.message);
    }finally{
      button.disabled=false;button.textContent=label;
    }
  }
  function details(track){
    return [track.artist,track.provider,track.license,track.saved?'已下载':''].filter(Boolean).join(' · ');
  }
  function showResults(items){
    const chosen=selectedTrack()?.key;
    list.hidden=!items.length;
    list.replaceChildren(...items.map(song=>{
      const row=document.createElement('div');
      row.className='songItem';
      row.setAttribute('role','listitem');
      row.innerHTML='<div><strong></strong><small></small></div><time></time>'+
        '<button class="link">试听</button><button>使用</button>';
      const title=row.querySelector('strong'),meta=row.querySelector('small');
      title.textContent=song.title||song.name;
      title.title=title.textContent;
      meta.textContent=details(song);
      meta.title=[meta.textContent,song.source,song.licenseURL].filter(Boolean).join('\n');
      row.querySelector('time').textContent=song.length?fmtTime(song.length):'';
      const [preview,use]=row.querySelectorAll('button');
      preview.onclick=()=>choose(song,true,preview);
      use.onclick=()=>choose(song,false,use);
      if(chosen===song.key&&chosen!==missingMusic){
        row.classList.add('songCurrent');
        use.textContent='已选';
        use.disabled=true;
      }else if(mode==='site')use.classList.add('gold');
      return row;
    }));
    list.scrollTop=0;
  }
  function reset(){
    requestId++;actionId++;
    stopAudition();
    feedback();
    showResults([]);
    $('songPages').hidden=true;
    notice.textContent='';
  }
  async function findSongs(next=0){
    const q=query.value.trim();
    reset();
    const id=requestId;
    page=next;
    notice.textContent='正在搜索…';
    try{
      const {items,total,more}=await api('songs',undefined,{q,browse:1,page,scope:mode});
      if(id!==requestId||!dialog.open)return;
      showResults(items);
      notice.textContent=items.length?'共 '+total+' 首':q?'没有找到，试试其他歌名或歌手':
        '还没有下载过歌曲。可以先到下歌宝或署名曲库选一首。';
      $('songPages').hidden=!more&&!page;
      $('songPrev').disabled=page===0;
      $('songNext').disabled=!more;
      $('songPages').querySelector('span').textContent='第 '+(page+1)+' 页';
    }catch(e){
      if(id!==requestId||!dialog.open)return;
      notice.textContent='暂时无法读取曲库，请稍后重试。';
    }
  }
  function useMode(next){
    cancelSite();
    mode=next;
    directPanel(true);
    for(const b of modes)b.setAttribute('aria-pressed',String(b.dataset.mode===mode));
    $('songGuide').hidden=mode!=='site';
    $('songFoot').textContent=foot[mode];
    $('songSearch').textContent=mode==='site'?'搜索并接收 ↗':'搜索';
    query.placeholder=mode==='catalog'?'歌名、作者或关键词，如「钢琴」':'输入歌名或歌手';
    $('songSearch').disabled=false;
    if(mode==='site'){
      reset();
      if(!host){
        $('songSearch').disabled=true;
        $('siteHome').hidden=true;
        $('songGuide').hidden=true;
        feedback('接收下歌宝歌曲需要使用 Windows 桌面版。');
      }
    }
    else findSongs();
    query.focus();
  }
  function openWebsite(term,inside=false){
    if(pending)return;
    if(/^https?:/i.test(term)){
      feedback('请把 MP3 文件链接粘贴到下方直链框。');
      direct.focus();
      return;
    }
    if(!host){
      feedback('请使用 Windows 桌面版接收下歌宝的下载。');
      return;
    }
    reset();
    $('songGuide').hidden=false;
    directPanel(!inside);
    pending=inside?'xiagebao':'xiagebao-browser';
    if(inside)notice.textContent='请在下歌宝中选择歌曲…';
    else { waiting(true); direct.focus(); }
    try{host.postMessage(pending+':'+encodeURIComponent(term));}
    catch(e){cancelSite();feedback('无法打开网站，请稍后再试。');}
  }
  host?.addEventListener('message',async event=>{
    const item=event.data;
    if(!pending||item?.type!==pending)return;
    pending=false;
    waiting(false);
    if(!dialog.open||mode!=='site')return;
    const id=++requestId;
    notice.textContent='';
    $('songGuide').hidden=false;
    directPanel(true);
    if(item.external){openWebsite(item.query||'');return;}
    if(item.cancelled)return;
    if(item.error){feedback(item.error);return;}
    await receiveTrack('song-receive',{token:item.token,name:item.name,source:item.source},id);
  });
  async function receiveTrack(route,body,id){
    const byLink=route==='song-link';
    directPanel(false);
    $('songGuide').hidden=$('songForm').hidden=true;
    notice.textContent=byLink?'正在下载并检查音频…':'下载完成，正在检查音频…';
    try{
      const track=await api(route,body);
      if(id!==requestId||!dialog.open)return;
      showResults([track]);
      notice.textContent='已接收 · 可先试听，点「使用」添加到影片';
    }catch(e){
      if(id!==requestId||!dialog.open)return;
      notice.textContent='';
      $('songGuide').hidden=false;
      feedback(e.message==='Failed to fetch'?'连接中断，请稍后再试。':e.message||'无法读取下载，请重试。');
    }finally{
      if(id===requestId&&dialog.open){
        $('songForm').hidden=false;
        directPanel(true);
      }
    }
  }
  function acceptLink(text){
    const link=text.trim();
    direct.value='';
    if(!host||!dialog.open||mode!=='site'||$('directPanel').hidden)return;
    let url;
    try{url=new URL(link);}catch{}
    if(!url||url.protocol!=='https:'||url.username||url.password||url.port||/[\\\s]/.test(link)){
      feedback('请粘贴完整的 HTTPS 音频文件直链。');
      return;
    }
    if(/(^|\.)quark\.cn\.?$/i.test(url.hostname)){
      feedback('这是夸克网盘页面。请在下歌宝选择直接下载 MP3 的通道。');
      return;
    }
    cancelSite();
    reset();
    const name=query.value.trim();
    receiveTrack('song-link',{link,name:/https?:/i.test(name)?'':name},requestId);
  }
  direct.onpaste=e=>{
    e.preventDefault();
    acceptLink(e.clipboardData?.getData('text/plain')||'');
  };
  direct.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();acceptLink(direct.value);}};
  modes.forEach(b=>b.onclick=()=>{query.value='';useMode(b.dataset.mode);});
  $('songPrev').onclick=()=>findSongs(Math.max(0,page-1));
  $('songNext').onclick=()=>findSongs(page+1);
  $('siteHome').onclick=()=>openWebsite('');
  $('siteEmbedded').onclick=()=>openWebsite(query.value.trim(),true);
  $('songForm').onsubmit=e=>{
    e.preventDefault();
    if(mode==='site')openWebsite(query.value.trim());
    else findSongs();
  };
  query.oninput=()=>{
    if(mode==='site'){if(host){$('songGuide').hidden=false;reset();}}
    else if(!query.value)findSongs();
  };
  $('musicSelect').onclick=()=>{
    pause();
    query.value=missingMusic&&selectedTrack()?.key===missingMusic?PJ.music.title||'':'';
    $('songFilmTime').textContent=shots.length?'影片 '+fmtTime(totalDur()):'';
    dialog.showModal();
    useMode(host&&(!missingMusic||PJ.music?.provider==='下歌宝')?'site':'catalog');
  };
})();
