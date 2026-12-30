/* Use frame arithmetic identical to studio.timeline. The preview uses finished stills. */
function sequence(){
  let previous=0,end=0;
  const seq=shots.map((s,i)=>({i:i+1,d:durOf(s),tr:s.tr}));
  if(seq.length && PJ.showCover)seq.unshift({i:0,d:PJ.coverSeconds});
  if(seq.length && PJ.showEnd)seq.push({i:shots.length+1,d:3});
  for(const row of seq){
    const span=Math.round(row.d*30);
    const enter=Math.min(row.tr??Math.round(PJ.transition*30),Math.floor(previous/2),Math.floor(span/2));
    row.start=(end-enter)/30;row.enter=enter/30;
    end+=span-enter;row.end=end/30;previous=span;
  }
  return seq;
}
function totalDur(){return sequence().at(-1)?.end||0;}
function fmtTime(seconds){
  const s=Math.round(seconds);
  return Math.floor(s/60)+':'+String(s%60).padStart(2,'0');
}
let active=false,generation=0,cue=0,stillTimer=0,raf=0,playBase=0;
const memo=new Map();
function clearMemo(){
  memo.clear();$('exhibit').replaceChildren();$('screenMsg').textContent='';cue=0;
}
function frame(row){
  const key=[pid,revision,row.i].join('-');
  if(!memo.has(key)){
    const img=new Image();
    img.src=url('still',{i:row.i,v:revision});img.alt='分镜预览';
    const promise=img.decode().then(()=>img).catch(()=>{
      memo.delete(key);
      throw Error('预览生成失败，请检查这一页的照片和日期');
    });
    memo.set(key,promise);
    if(memo.size>10)memo.delete(memo.keys().next().value);
  }
  return memo.get(key);
}
function pageName(i){return !i?'封面':i>shots.length?'片尾':'第 '+i+' 页';}
function position(row,t,limit){
  $('current').textContent=row?pageName(row.i):'未导入';
  $('seek').max=limit||1;$('seek').value=t;
  $('clock').textContent=fmtTime(t)+' / '+fmtTime(limit);
}
function pause(){
  generation++;clearTimeout(stillTimer);cancelAnimationFrame(raf);
  active=false;$('sound').pause();$('play').textContent='▶';$('play').ariaLabel='播放';
}
function paint(img){
  $('screenMsg').textContent='';
  const host=$('exhibit');
  if(host.lastElementChild!==img)host.replaceChildren(img);
  img.style.cssText='';
}
function scheduleStill(){
  pause();
  const token=generation;
  if(!shots.length){clearMemo();position(null,0,0);return;}
  focusIndex=clamp(focusIndex,PJ.showCover?0:1,shots.length+Number(PJ.showEnd));
  const seq=sequence(),row=seq.find(a=>a.i===focusIndex);
  cue=row.start+row.enter/2;position(row,cue,seq.at(-1).end);
  stillTimer=setTimeout(async()=>{
    try{
      await flush();if(token!==generation)return;
      if(!$('exhibit').firstChild)$('screenMsg').textContent='正在排版…';
      const img=await frame(row);
      if(token===generation)paint(img);
    }catch(e){if(token===generation)$('screenMsg').textContent=e.message;}
  },dirty?420:75);
}
function previewHere(){
  scheduleStill();window.scrollTo({top:0,behavior:'smooth'});
}
function stepPage(delta){
  if(!shots.length)return;
  focusIndex=clamp(focusIndex+delta,PJ.showCover?0:1,shots.length+Number(PJ.showEnd));
  scheduleStill();
}
$('back').onclick=()=>stepPage(-1);
$('next').onclick=()=>stepPage(1);
$('expand').onclick=async()=>{
  if(document.fullscreenElement)await document.exitFullscreen();
  else await document.querySelector('.monitor').requestFullscreen();
};
function rowAt(seq,t){
  return Math.max(0,seq.findLastIndex(row=>row.start<=t));
}
$('seek').oninput=e=>{
  if(!shots.length)return;
  pause();cue=+e.target.value;
  const seq=sequence(),row=seq[rowAt(seq,cue)],token=generation;
  focusIndex=row.i;position(row,cue,seq.at(-1).end);
  stillTimer=setTimeout(async()=>{
    await flush();if(token!==generation)return;
    const img=await frame(row);if(token===generation)paint(img);
  },90);
};
// Match encoder._command's -1.6 dB level and its short in/out fades.
function musicLevel(t,limit){
  if(!limit)return 0;
  return Math.pow(10,-1.6/20)*clamp(Math.min(t/Math.min(.4,limit/5),(limit-t)/Math.min(2,limit/3)),0,1);
}
function audioPosition(audio,t){
  return Number.isFinite(audio.duration)&&audio.duration>0?t%audio.duration:t;
}
async function play(){
  if(active){pause();return;}
  if(!shots.length)return;
  pause();const token=generation;
  active=true;$('play').textContent='Ⅱ';$('play').ariaLabel='暂停';
  try{
    await flush();if(token!==generation)return;
    const seq=sequence(),limit=seq.at(-1).end;
    if(cue>=limit-0.05)cue=0;
    let current=-1,prev=null,now=null;
    const start=rowAt(seq,cue);
    const first=await frame(seq[start]);if(token!==generation)return;
    paint(first);
    const audio=$('sound'),track=selectedTrack(),startAt=songOffset(track,limit);
    let playingMusic=false,nextSync=cue+.5;
    if(track && track.key!==missingMusic){
      try{
        audio.volume=0;
        audio.currentTime=audioPosition(audio,startAt+cue);
        await audio.play();
        if(token!==generation)return;
        playingMusic=true;
      }catch(e){
        if(token!==generation)return;
        audio.pause();
        toast('这段配乐暂时无法播放，正在静音预览');
      }
    }
    if(token!==generation)return;
    playBase=performance.now()/1000-cue;
    const tick=async()=>{
      if(!active||token!==generation)return;
      cue=Math.min(performance.now()/1000-playBase,limit);
      if(playingMusic){
        audio.volume=musicLevel(cue,limit);
        if(cue>=nextSync&&!audio.seeking&&audio.readyState>=2){
          const target=audioPosition(audio,startAt+cue);
          if(Math.abs(audio.currentTime-target)>.25)audio.currentTime=target;
          nextSync=cue+1;
        }
      }
      const j=rowAt(seq,cue),row=seq[j];
      if(current!==j){
        const ready=await frame(row);if(token!==generation)return;
        prev=now;now=ready;current=j;focusIndex=row.i;
        $('exhibit').replaceChildren(...(prev?[prev,now]:[now]));
        for(const ahead of seq.slice(j+1,j+3))frame(ahead).catch(()=>{});
      }
      const frac=clamp((cue-row.start)/row.d,0,1);
      const blend=prev && row.enter?clamp((cue-row.start)/row.enter,0,1):1;
      const eased=blend*blend*(3-2*blend);
      now.style.opacity=PJ.theme==='editorial'?1:eased;
      now.style.clipPath=PJ.theme==='editorial'?'inset(0 0 0 '+((1-eased)*100)+'%)':'none';
      now.style.transform=PJ.theme==='editorial'?'none':PJ.theme==='film'?
        'translateX('+((frac-.5)*(j%2?-1:1)*1.4)+'%) scale(1.016)':
        'scale('+(1+.022*(j%3===2?1-frac:frac))+')';
      if(prev && blend>=1){prev.remove();prev=null;}
      position(row,cue,limit);
      if(cue>=limit){pause();return;}
      raf=requestAnimationFrame(()=>tick().catch(e=>{pause();report(e);}));
    };
    await tick();
  }catch(e){pause();report(e);}
}
$('play').onclick=play;
document.addEventListener('keydown',e=>{
  if(e.code==='Space' && !e.target.closest('input,select,textarea,button,video,dialog')&&!document.querySelector('dialog[open],#modal.show')){
    e.preventDefault();play();
  }
});
buildEmoji();
openProject(new URLSearchParams(location.search).get('id')||'').catch(e=>showMessage('无法打开作品',e.message));
