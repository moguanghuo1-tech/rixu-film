'use strict';
const $=id=>document.getElementById(id);
let PJ={},DATA={},shots=[],pid='',revision=0,focusIndex=0,rhythm=[];
let dirty=false, saving=null,saveTimer=0, change=0, jobTimer=0, lastFile='',loading=false;
const prettyDay=d=>d.replaceAll('.','-');
function url(path,query={}){
  return path+'?'+new URLSearchParams({id:pid,...query});
}
async function api(path,body,query={}){
  const result=await fetch(url(path,query),body===undefined?{}:{method:'POST',body:body instanceof Blob?body:JSON.stringify(body)});
  const data=await result.json();
  if(!result.ok)throw Error(data.error||'操作失败');
  return data;
}
function report(e){
  const text=e?.message||String(e);
  toast(text==='Failed to fetch'?'连接已断开，请重新打开日序 · Rixu':text);
}
window.addEventListener('unhandledrejection',e=>{report(e.reason);});
function savedLabel(text,ok){
  $('savestate').textContent=text;$('savestate').className='ss '+(ok?'ok':'');
}
function save(){
  adjustDates();
  dirty=true;change++;savedLabel('待保存',false);
  clearTimeout(saveTimer);saveTimer=setTimeout(()=>flush().catch(report),320);
  scheduleStill();
}
function adjustDates(){
  if(!PJ.autoStart&&!PJ.autoEnd)return;
  const days=shots.map(s=>shotDate(s).iso).filter(Boolean).sort();
  if(PJ.autoStart)PJ.start=days[0]||'';
  if(PJ.autoEnd)PJ.end=days.at(-1)||'';
  if(PJ.start && PJ.end && PJ.start>PJ.end){
    if(PJ.autoEnd)PJ.end=PJ.start;else PJ.start=PJ.end;
  }
  $('start').value=PJ.start;$('end').value=PJ.end;
}
function applyRhythm(){
  if(!shots.length){toast('请先添加照片');return;}
  if(!confirm('用手账节奏覆盖封面和各页时长、转场？每 '+(rhythm.length-1)+' 页循环一次。照片、批注和配乐保持不变。'))return;
  PJ.coverSeconds=rhythm[0][0]/30;
  shots.forEach((s,i)=>{
    const [frames,tr]=rhythm[1+i%(rhythm.length-1)];
    s.d=frames/30;s.tr=tr;
  });
  syncFields();save();render();toast('已按手账节奏设置时长和转场');
}
async function flush(){
  clearTimeout(saveTimer);
  if(saving)await saving;
  if(!dirty)return;
  saving=(async()=>{
    try{
      while(dirty){
        const current=change;
        const res=await api('save',{id:pid,revision,project:PJ,shots});
        revision=res.revision;
        if(current===change)dirty=false;
      }
      savedLabel('已保存到本机',true);
      if($('projects').selectedOptions[0])$('projects').selectedOptions[0].textContent=PJ.title||'未命名作品';
    } catch(e){
      savedLabel('未保存 · '+e.message,false);throw e;
    } finally{saving=null;}
  })();
  return saving;
}
window.addEventListener('beforeunload',e=>{
  if(dirty || loading){e.preventDefault();e.returnValue='';}
});
document.addEventListener('visibilitychange',()=>{
  if(document.hidden && dirty)flush().catch(report);
});
function syncFields(){
  syncTheme();
  for(const k of ['coverTitle','subtitle','start','end','coverSeconds'])$(k).value=PJ[k]||'';
  const mixed=shots.some(s=>'tr' in s);
  $('mixed').hidden=!mixed;
  $('transition').value=mixed?'mixed':String(PJ.transition);
  $('showCover').checked=PJ.showCover;
  $('coverSeconds').disabled=!PJ.showCover;
  $('showDates').checked=!!PJ.showDates;
  refreshMusic();
  document.title=(PJ.title||'未命名作品')+' · 日序 · Rixu';
}
async function openProject(id){
  pause();
  if(pid)await flush();
  const data=await api('open',undefined,{id});
  clearTimeout(jobTimer);exportRequest++;lastFile='';$('quality').value='1080p';
  $('result').pause();$('result').removeAttribute('src');$('result').hidden=true;
  pid=data.id;PJ=data.project;DATA=data.photos;shots=data.shots;revision=data.revision;rhythm=data.rhythm;tracks=data.tracks||[];
  missingMusic=data.missingMusic||'';
  change=0;dirty=false;focusIndex=PJ.showCover?0:1;
  $('projects').replaceChildren(...data.projects.map(p=>new Option(p.title||'未命名作品',p.id,false,p.id===pid)));
  history.replaceState(null,'','?id='+pid);
  clearMemo();
  syncFields();savedLabel('已保存到本机',true);
  setMode('grid');
  if(missingMusic)toast('配乐文件找不到了，请点「搜索配乐」重新获取或换歌。');
  window.scrollTo(0,0);
  pollJob().catch(report);
}
$('projects').onchange=async e=>{
  const id=e.target.value;e.target.value=pid;
  await openProject(id);
};
$('newProject').onclick=async()=>{
  await flush();
  const p=await api('new',{title:''});
  await openProject(p.id);
};
$('renameProject').onclick=()=>{
  pause();
  const name=prompt('作品名称只用于管理作品和命名成片，最多 50 个字。',PJ.title)?.trim();
  if(!name||name===PJ.title)return;
  if(name.length>50){toast('作品名称最多 50 个字');return;}
  PJ.title=name;syncFields();save();
};
$('showDates').onchange=e=>{
  PJ.showDates=e.target.checked;focusIndex=PJ.showCover?0:1;sel=[];save();render();
};
for(const k of ['coverTitle','subtitle']){
  $(k).oninput=e=>{PJ[k]=e.target.value;focusIndex=PJ.showCover?0:1;save();};
}
for(const k of ['start','end']){
  $(k).onchange=e=>{
    const prev=PJ[k];PJ[k]=e.target.value;
    if(PJ.start && PJ.end && PJ.start>PJ.end && !(k==='start'?PJ.autoEnd:PJ.autoStart)){
      PJ[k]=prev;e.target.value=prev;toast('结束日期不能早于第一天');return;
    }
    PJ[k==='start'?'autoStart':'autoEnd']=!PJ[k];
    focusIndex=PJ.showCover?0:1;sel=[]; save();render();
  };
}
$('coverSeconds').onchange=e=>{
  PJ.coverSeconds=clamp(Math.round((+e.target.value||4.6)*10)/10,.8,12);
  e.target.value=PJ.coverSeconds;save();updateStat();
};
$('transition').onchange=e=>{
  if(e.target.value==='mixed')return;
  if(shots.some(s=>'tr' in s) && !confirm('统一转场后，每页的切换时间会变化。继续吗？')){
    syncFields();return;
  }
  PJ.transition=+e.target.value;
  for(const s of shots)delete s.tr;
  syncFields();save();render();
};
$('showCover').onchange=e=>{
  PJ.showCover=e.target.checked;focusIndex=PJ.showCover?0:1;sel=[];
  syncFields();save();render();
};
$('chooseCover').onclick=()=>openGallery(true);
$('pickCover').onclick=()=>{
  if(sel.length!==1)return;
  PJ.cover=ids(shots[sel[0]])[0];PJ.showCover=true;focusIndex=0;sel=[];
  syncFields();save();render();previewHere();
};
$('toCover').onclick=()=>{focusIndex=0;sel=[];render();};
$('more').onclick=e=>{e.stopPropagation();$('menu').hidden=!$('menu').hidden;};
document.addEventListener('click',()=>{$('menu').hidden=true;});
document.addEventListener('keydown',e=>{if(e.key==='Escape')$('menu').hidden=true;});
function sortByDate(items){
  const key=s=>{
    const source=DATA[ids(s)[0]],iso=shotDate(s).iso;
    return (iso||'9999-12-31')+(iso?source.stamp.slice(10):'');
  };
  return items.sort((a,b)=>key(a).localeCompare(key(b)));
}
$('btnSortTime').onclick=()=>{
  if(!shots.length)return;
  if(!confirm('按当前日期重新排列镜头？缺少日期的会放在末尾。'))return;
  shots=sortByDate(shots);sel=[];save();render();
};
function showMessage(title,message){
  const h=document.createElement('h1');h.textContent=title;
  const text=document.createElement('p');text.textContent=message;
  const close=document.createElement('button');close.onclick=()=>$('dialog').close();close.textContent='关闭';
  $('dialogBody').replaceChildren(h,text);$('dialogActions').replaceChildren(close);
  $('dialog').showModal();
}
$('busy').oncancel=e=>e.preventDefault();
$('upload').onclick=$('emptyLoad').onclick=()=>openGallery(false);
for(const key of ['images','folder']){
  $(key).onchange=e=>{const list=[...e.target.files];e.target.value='';if(list.length){$('galleryDialog').close();addImages(list);}};
}
function beginBusy(label,max=1){
  pause();loading=true;$('busyTitle').textContent=label;
  $('importProgress').max=max;$('importProgress').value=0;
  $('filename').textContent='';$('busy').showModal();
}
function doneBusy(){loading=false;$('busy').close();}
async function addImages(files){
  if(loading)return;
  const valid=files.filter(f=>/\.(jpe?g|png|heic|heif|tiff?|bmp|webp)$/i.test(f.name))
    .sort((a,b)=>a.name<b.name?-1:a.name>b.name?1:0);
  if(!valid.length){toast('没有找到可用照片，请选择 JPG、PNG 或 HEIC 等图片');return;}
  await flush();
  beginBusy('正在导入照片',valid.length);
  const added=[],failed=[];let same=0;
  try{
    for(const [i,file] of valid.entries()){
      $('filename').textContent=(i+1)+' / '+valid.length+'　'+file.name;
      try{
        const {duplicate,photo}=await api('photo',file,{name:file.name,mtime:file.lastModified});
        DATA[photo.n]=photo;
        if(duplicate){same++;continue;}
        added.push({t:'s',n:photo.n,d:2.6});
      }catch(e){failed.push(file.name+'　'+e.message);}
      finally{$('importProgress').value=i+1;}
    }
    if(added.length){
      shots.push(...sortByDate(added));
      const dates=Object.values(DATA).filter(d=>d.known).map(d=>prettyDay(d.date)).sort();
      if(dates.length){
        if(!PJ.start)PJ.autoStart=true;
        if(!PJ.end)PJ.autoEnd=true;
      }
      if(!PJ.cover)PJ.cover=ids(shots[0])[0];
      adjustDates();syncFields();setMode('grid');save();await flush();
    }
  }finally{doneBusy();}
  const missing=added.filter(s=>!DATA[s.n].known).length;
  let summary='已添加 '+added.length+' 张'+(same?'，跳过 '+same+' 张重复照片':'');
  if(missing)summary+='。'+missing+' 张日期待补，可在「调时长」中填写';
  if(failed.length)showMessage(summary,failed.length+' 张未能导入\n'+failed.join('\n'));else toast(summary);
}
for(const event of ['dragenter','dragover']){
  document.addEventListener(event,e=>{if(e.dataTransfer.types.includes('Files')){e.preventDefault();$('screen').classList.add('over');}});
}
document.addEventListener('dragleave',e=>{if(!e.relatedTarget)$('screen').classList.remove('over');});
document.addEventListener('drop',e=>{
  e.preventDefault();$('screen').classList.remove('over');
  if(!document.querySelector('dialog[open]')&&!loading)addImages([...e.dataTransfer.files]);
});
function backup(){
  const used=new Set(shots.flatMap(ids));
  if(PJ.cover)used.add(PJ.cover);
  const files=Object.fromEntries([...used].map(n=>[n,{hash:DATA[n].hash}]));
  const project={...PJ,music:PJ.music&&!PJ.music.license&&PJ.music.provider!=='下歌宝'?{key:PJ.music.key,name:'原作品配乐'}:PJ.music};
  return JSON.stringify({v:4,project,files,shots},null,1);
}
$('btnBackup').onclick=()=>{
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([backup()],{type:'application/json'}));
  a.download='分镜备份_'+Date.now()+'.json';a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),5000);
};
$('btnExport').onclick=async()=>{
  const txt=backup();
  try{await navigator.clipboard.writeText(txt);toast('已复制分镜 JSON');}
  catch(e){showMessage('复制分镜','选中文本后按 Ctrl+C');const ta=document.createElement('textarea');
    ta.value=txt;ta.readOnly=true;$('dialogBody').append(ta);ta.select();}
};
async function restore(data,initial=false){
  if(!Array.isArray(data.shots))throw Error('找不到分镜列表');
  const proposed=structuredClone(data.shots);
  let config={...PJ};
  if(data.v===4 && data.files){
    const map=new Map(Object.values(DATA).map(p=>[p.hash,p.n]));
    const remap=n=>{
      const id=map.get(data.files[n]?.hash);
      if(!id)throw Error('缺少照片 '+(data.files[n]?.file||n)+'，请先导入相同照片');
      return id;
    };
    for(const s of proposed){
      s.n=Array.isArray(s.n)?s.n.map(remap):remap(s.n);
      if(s.parts)for(const p of s.parts)p.n=remap(p.n);
    }
    const old=data.project?.title||'';
    const coverTitle=['我的手账','新手账'].includes(old)?'':old;
    config={...config,theme:'journal',showEnd:false,ending:'',coverTitle,showDates:false,autoMusic:false,music:null,...data.project};
    if(config.autoMusic){config.autoMusic=false;config.music=null;}
    if(config.cover)config.cover=remap(config.cover);
    if(config.music?.key!==PJ.music?.key && config.music){
      const audio=await fetch(url('music',{key:config.music.key}),{headers:{Range:'bytes=0-0'}});
      if(!audio.ok){if(!confirm('备份中的配乐未找到，先恢复分镜并移除配乐吗？'))return;config.music=null;}
    }
  }else if(initial){
    config={...data.project};
    if(config.autoMusic){config.autoMusic=false;config.music=null;}
  }else if(!confirm('旧版 JSON 只记录照片编号。请确认照片及编号和原项目一致，否则文字可能对应错误。继续导入吗？'))return;
  if(!initial&&!confirm('确认用这 '+proposed.length+' 个镜头替换当前分镜？'))return;
  await flush();
  const result=await api('save',{project:config,shots:proposed,revision});
  revision=result.revision;shots=proposed;PJ=config;focusIndex=PJ.showCover?0:1;
  syncFields();setMode('grid');toast('已恢复 '+shots.length+' 个镜头');
}
$('btnImport').onclick=()=>{
  showMessage('导入分镜','选择备份文件，或将分镜 JSON 粘贴到下方。');
  const ta=document.createElement('textarea');ta.placeholder='粘贴 JSON';$('dialogBody').append(ta);
  const fromFile=document.createElement('button');fromFile.textContent='选择 JSON 文件';
  fromFile.onclick=()=>{$('dialog').close();$('restore').click();};
  const fromText=document.createElement('button');fromText.className='gold';fromText.textContent='导入文本';
  fromText.onclick=async()=>{$('dialog').close();await restore(JSON.parse(ta.value));};
  $('dialogActions').append(fromFile,fromText);
};
$('restore').onchange=async e=>{
  const f=e.target.files[0];e.target.value='';if(!f)return;
  await restore(JSON.parse((await f.text()).replace(/^\uFEFF/,'')));
};
$('btnReset').onclick=async()=>{
  if(!confirm('用本作品中导入过的照片重新生成分镜？当前顺序、批注和时长会被替换。'))return;
  const data={project:PJ,shots:sortByDate(Object.values(DATA).map(p=>({t:'s',n:p.n,d:2.6})))};
  await restore(data,true);
};
let exportRequest=0;
function showJob(j){
  const running=!!j.running, complete=!!j.file && j.revision===revision;
  const heading=$('exportHeading'), render=$('startRender'), player=$('result');
  const saveError=j.error||'';
  if(j.quality)$('quality').value=j.quality;
  heading.textContent=complete?'成片已保存':running?'正在导出':saveError?'导出失败':'导出视频';
  heading.classList.toggle('finished',complete);
  $('quality').disabled=running;
  $('notice').hidden=complete||running||!!saveError;
  $('ongoing').hidden=!running&&!saveError&&!j.warning;
  $('bar').hidden=!running;
  $('bar').value=j.percent||0;
  $('jobText').textContent=saveError||j.warning||(running?j.text+'　'+(j.percent||0)+'%':'');
  $('publish').lastChild.textContent=running?'导出中 '+(j.percent||0)+'%':'导出 MP4';
  render.hidden=complete;
  render.disabled=running||complete;
  render.textContent=running?'正在导出…':saveError?'重试导出':'开始导出';
  $('exportDone').hidden=$('showFolder').hidden=!complete;
  $('savedPath').hidden=player.hidden=!complete;
  $('savedPath').textContent=complete?'成片 / '+j.file:'';
  if(!complete || lastFile!==j.file){
    player.pause();
    if(complete){player.src=url('video',{v:j.file});lastFile=j.file;}
    else if(lastFile){player.removeAttribute('src');player.load();lastFile='';}
  }
}
async function pollJob(quality=''){
  clearTimeout(jobTimer);
  const request=++exportRequest, id=pid;
  $('startRender').disabled=true;
  try{
    const j=await api('job',undefined,{revision,quality});
    if(pid!==id||request!==exportRequest)return;
    showJob(j);
    if(j.running)jobTimer=setTimeout(()=>pollJob(j.quality),1100);
  }catch(e){
    if(pid===id&&request===exportRequest)showJob({error:'无法读取导出进度，请重新打开导出窗口。'});
  }
}
$('publish').onclick=async()=>{
  if($('exportDialog').open)return;
  pause();await flush();
  $('summary').textContent=PJ.title+'　·　'+themeNames[PJ.theme]+'　·　'+fmtTime(totalDur())+'　·　16∶9　·　30 帧/秒';
  const song=selectedTrack();
  $('notice').textContent=(song?'配乐「'+song.name+'」将随片长截取或循环，首尾淡入淡出。':'本次导出静音视频。')+
    (song?.license?'视频和配乐署名文件会保存在「成片」。发布时请保留署名。':song?.provider==='下歌宝'?'配乐来自下歌宝，公开发布前请确认使用权限。':'视频会保存在「成片」。');
  await pollJob();
  if(!$('exportDialog').open)$('exportDialog').showModal();
};
$('quality').onchange=()=>{
  $('exportDone').hidden=$('showFolder').hidden=true;
  $('result').pause();
  pollJob($('quality').value);
};
$('dismiss').onclick=$('exportDone').onclick=()=>$('exportDialog').close();
$('exportDialog').onclose=()=>$('result').pause();
$('startRender').onclick=async()=>{
  if($('startRender').disabled||$('startRender').hidden)return;
  if(missingMusic&&selectedTrack()?.key===missingMusic){
    showMessage('这首配乐暂时找不到','请在「搜索配乐」中重新获取、换歌，或移除配乐后再导出。');
    return;
  }
  const quality=$('quality').value, request=++exportRequest, id=pid;
  clearTimeout(jobTimer);
  showJob({running:true,percent:0,text:'准备中',quality});
  try{
    await flush();
    if(id!==pid||request!==exportRequest)return;
    const j=await api('export',{revision,quality});
    if(id!==pid||request!==exportRequest)return;
    showJob(j);
    if(j.running)jobTimer=setTimeout(()=>pollJob(quality),700);
  }catch(e){
    if(id===pid&&request===exportRequest)showJob({error:e.message});
  }
};
$('showFolder').onclick=()=>api('folder',{});
$('dataFolder').onclick=()=>api('data-folder',{});
window.canLeaveStudio=()=>{
  if($('phoneDialog').open)return '请先在扫码窗口结束接收，再关闭程序。';
  if(loading)return '正在导入素材，请稍后再关闭。';
  if(dirty || saving)return '修改尚未保存，请等到出现「已保存到本机」后再关闭。';
  if($('quality').disabled)return '正在导出视频，请等导出完成后再关闭。';
  return '';
};
