/* The audition dialog holds a draft theme. Only Apply writes it to the project. */
const themeNames={journal:'手写日记',film:'胶片光阴',editorial:'独立杂志'};
const pickerDialog=$('themeDialog'), clip=$('auditionVideo');
let draftTheme='journal', sheet=1, viewToken=0, inProgress=null;
function markTheme(group,value){
  for(const b of $(group).children)b.setAttribute('aria-pressed',String(b.dataset.theme===value));
}
function syncTheme(){
  PJ.theme??='journal';PJ.showEnd??=false;PJ.ending??='';
  markTheme('themes',PJ.theme);
  $('showEnd').checked=PJ.showEnd;$('endingRow').hidden=!PJ.showEnd;
  $('ending').value=PJ.ending;
}
$('showEnd').onchange=e=>{
  PJ.showEnd=e.target.checked;sel=[];
  focusIndex=shots.length+Number(PJ.showEnd);
  syncTheme();save();render();
};
$('ending').oninput=e=>{PJ.ending=e.target.value;focusIndex=shots.length+1;save();};
$('toEnd').onclick=()=>{focusIndex=shots.length+1;sel=[];render();};
function statusNote(text='',value=null){
  $('auditionStatus').hidden=!text;
  $('statusText').textContent=text;
  $('previewBar').hidden=value===null;
  $('previewBar').value=value||0;
}
function resetClip(){
  viewToken++;
  clip.pause();clip.hidden=true;
  if(clip.hasAttribute('src')){clip.removeAttribute('src');clip.load();}
  $('themeStill').hidden=true;
  statusNote();
}
function shortLabel(){
  $('shortFilm').disabled=!!inProgress;
  $('shortFilm').textContent=inProgress?'正在合成 '+inProgress.percent+'%':
    !clip.hidden?'返回逐页对比':totalDur()<=15?'▶ 试映全片':'▶ 试映 15 秒';
}
async function showSheet(){
  resetClip();
  const token=viewToken;
  markTheme('variants',draftTheme);
  $('prevSheet').disabled=sheet<=Number(!PJ.showCover);
  $('nextSheet').disabled=sheet>=shots.length+Number(PJ.showEnd);
  $('sheetNumber').textContent=pageName(sheet);
  $('applyTheme').textContent=PJ.theme===draftTheme?'保留当前模板':'应用'+themeNames[draftTheme];
  $('themeHint').textContent='切换模板，对比同一页的排版';
  shortLabel();
  const pic=new Image();
  pic.alt=themeNames[draftTheme]+' · '+pageName(sheet);
  const delay=setTimeout(()=>{if(token===viewToken)statusNote('正在排版…');},150);
  try{
    pic.src=url('still',{i:sheet,theme:draftTheme,v:revision});
    await pic.decode();
    if(token!==viewToken)return;
    $('themeStill').replaceWith(pic);pic.id='themeStill';
    statusNote();
  }catch(e){
    if(token===viewToken)statusNote('这一页暂时无法预览，请检查照片或切换页面。');
  }finally{clearTimeout(delay);}
}
function applyTheme(theme){
  if(PJ.theme===theme)return;
  PJ.theme=theme;
  syncTheme();clearMemo();save();render();
  toast('已应用'+themeNames[theme]+'，分镜、文字和配乐已保留');
}
async function audition(theme){
  if(!pid || loading || pickerDialog.open)return;
  if(!shots.length){applyTheme(theme);return;}
  pause();await flush();
  draftTheme=theme;
  sheet=clamp(focusIndex,PJ.showCover?0:1,shots.length+Number(PJ.showEnd));
  pickerDialog.showModal();showSheet();
}
for(const button of $('themes').children){
  const tab=button.cloneNode(true);$('variants').append(tab);
  button.onclick=()=>audition(button.dataset.theme);
  tab.onclick=()=>{draftTheme=tab.dataset.theme;showSheet();};
}
$('audition').onclick=()=>audition(PJ.theme);
$('prevSheet').onclick=()=>{sheet--;showSheet();};
$('nextSheet').onclick=()=>{sheet++;showSheet();};
$('cancelTheme').onclick=()=>pickerDialog.close();
pickerDialog.onclose=()=>{resetClip();$('themeStill').removeAttribute('src');};
$('applyTheme').onclick=()=>{pickerDialog.close();applyTheme(draftTheme);};
pickerDialog.onkeydown=e=>{
  if(!clip.hidden||e.target.closest('video'))return;
  if(e.key==='ArrowLeft')$('prevSheet').click();
  if(e.key==='ArrowRight')$('nextSheet').click();
};
$('shortFilm').onclick=async()=>{
  if(inProgress)return;
  if(!clip.hidden){showSheet();return;}
  const token=++viewToken, query={theme:draftTheme,revision,id:pid};
  inProgress={percent:0};shortLabel();
  $('themeHint').textContent=totalDur()>15?'精选分镜 · 试映时长 15 秒':'全片试映 · '+fmtTime(totalDur());
  statusNote('正在准备试映…',0);
  try{
    let job=await api('preview',query,query);
    while(job.running){
      inProgress=job;shortLabel();
      if(token===viewToken)statusNote(job.text+'　'+job.percent+'%',job.percent);
      await new Promise(resolve=>setTimeout(resolve,370));
      job=await api('preview-job',undefined,query);
    }
    if(token!==viewToken)return;
    if(job.error)throw Error(job.error);
    statusNote();$('themeStill').hidden=true;
    clip.src=url('preview-video',query);clip.hidden=false;
    try{await clip.play();}catch(e){
      if(token===viewToken && e.name!=='NotAllowedError')throw Error('试映播放失败，请重新试映。');
    }
  }catch(e){
    if(token===viewToken)statusNote(e.message);
  }finally{inProgress=null;shortLabel();}
};
