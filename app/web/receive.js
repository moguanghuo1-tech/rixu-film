/* Keep the editor modal until the receiver has committed its final photo. */
const phoneDialog=$('phoneDialog');
let receiving=null, phoneTimer=0, phoneChanging=false;
function phonePending(value){
  phoneChanging=value;
  for(const key of ['phoneRestart','phoneFinish','lanIp'])$(key).disabled=value;
}
function showPhoneStats(info){
  receiving=info;
  const total=info.fast+info.hd, paired=info.paired, active=info.active;
  $('phoneState').textContent=!active?'已结束':paired?'已连接一部手机':'等待扫码';
  $('phoneState').classList.toggle('live',active&&paired);
  $('phoneRestart').textContent=!active?'重新开启':paired?'更换手机':'刷新二维码';
  $('phoneFinish').textContent=total?'完成 · '+total+' 张':'结束接收';
  $('pairing').hidden=paired||!active;
  $('phoneTransfer').hidden=!paired;
  $('phoneIssue').hidden=active;
  if(!active)$('phoneIssue').textContent='连接已过期，已接收的照片会保留。需要继续时请重新开启。';
  if(!paired){
    $('validFor').textContent='二维码还剩 '+Math.floor(info.seconds/60)+' 分 '+String(info.seconds%60).padStart(2,'0')+' 秒';
    return;
  }
  $('pairCode').removeAttribute('src');
  $('receivedCount').textContent=total;
  $('phoneSplit').textContent='高清 '+info.hd+'　快速 '+info.fast+(info.duplicates?'　重复 '+info.duplicates:'');
  const strip=$('phoneRecent'), list=info.recent.join(',');
  if(strip.dataset.ids!==list){
    strip.dataset.ids=list;
    strip.replaceChildren(...info.recent.map(n=>{
      const pic=new Image();pic.src=thumbOf(n);pic.alt='已收到的照片';return pic;
    }));
    if(!info.recent.length)strip.textContent='等待手机发送照片';
  }
  $('receiveBar').hidden=!info.busy;
  $('receiveBar').value=info.percent;
  $('transferNote').textContent=info.busy?
    (info.percent===100?'正在保存照片…':'正在接收'+(info.busy==='hd'?'高清':'快速')+'照片　'+info.percent+'%'):
    total?'已保存到当前作品，可在手机上继续发送，或点完成查看分镜。':
    info.duplicates?'重复照片已跳过，可在手机上继续发送。':'请在手机上选择画质和照片，点发送。';
}
function phoneError(error){
  $('phoneIssue').hidden=false;
  $('phoneIssue').textContent=error.message;
  $('phoneState').textContent='连接中断';
  $('phoneState').classList.remove('live');
  $('phoneRestart').textContent='重试';
  $('phoneFinish').textContent='关闭';
  $('pairing').hidden=true;
}
async function phonePoll(){
  const sid=receiving?.sid;
  if(!sid||phoneChanging)return;
  try{
    const info=await api('phone-status',undefined,{sid});
    if(sid!==receiving?.sid||phoneChanging)return;
    showPhoneStats(info);
    if(info.active)phoneTimer=setTimeout(phonePoll,info.busy?320:850);
  }catch(e){
    if(sid===receiving?.sid&&!phoneChanging)phoneError(e);
  }
}
async function beginPhone(address=''){
  phonePending(true);
  $('phoneIssue').hidden=$('pairing').hidden=$('phoneTransfer').hidden=true;
  $('phoneState').textContent='正在准备';
  $('phoneState').classList.remove('live');
  $('networkHelp').open=false;
  $('ipChoice').hidden=true;
  try{
    await flush();
    const info=await api('phone-start',{revision,address});
    $('lanIp').replaceChildren(...info.addresses.map(ip=>new Option(ip,ip,false,ip===info.address)));
    $('ipChoice').hidden=info.addresses.length<2;
    $('pairCode').src=info.qr;
    showPhoneStats(info);
    phoneTimer=setTimeout(phonePoll,600);
  }catch(e){phoneError(e);}
  finally{phonePending(false);}
}
async function receivePhotos(){
  if(!pid||loading||phoneDialog.open)return;
  pause();
  phoneDialog.showModal();
  await beginPhone();
}
async function finishPhone(restart=false,address=''){
  if(phoneChanging)return;
  phonePending(true);
  clearTimeout(phoneTimer);
  const sid=receiving?.sid;
  let result=null;
  try{
    if(sid){
      result=await api('phone-stop',{sid});
      if(result.active){
        if(!confirm('还有照片正在传输。现在结束会中断未传完的照片，已导入的照片会保留。继续吗？')){
          showPhoneStats(result);
          phoneTimer=setTimeout(phonePoll,200);
          return;
        }
        result=await api('phone-stop',{sid,force:true});
      }
      if(result.revision!==revision)await openProject(pid);
    }
  }catch(e){
    phoneError(e);return;
  }finally{
    if(!result?.active){
      receiving=null;
      $('pairCode').removeAttribute('src');
    }
    phonePending(false);
  }
  if(restart){await beginPhone(address);return;}
  phoneDialog.close();
  if(result&&(result.hd||result.fast||result.duplicates)){
    toast('手机导入 '+(result.hd+result.fast)+' 张'+(result.duplicates?'，跳过重复 '+result.duplicates+' 张':''));
  }
}
$('fromPhone').onclick=()=>{$('galleryDialog').close();receivePhotos();};
$('phoneFinish').onclick=()=>finishPhone();
$('phoneRestart').onclick=()=>finishPhone(true,$('ipChoice').hidden?'':$('lanIp').value);
$('lanIp').onchange=e=>finishPhone(true,e.target.value);
phoneDialog.oncancel=e=>{e.preventDefault();finishPhone();};
window.addEventListener('pagehide',()=>{
  if(receiving)navigator.sendBeacon(url('phone-stop'),JSON.stringify({sid:receiving.sid,force:true}));
});
