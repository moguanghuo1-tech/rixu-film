'use strict';
const $=id=>document.getElementById(id);
const pair=location.hash.slice(1);
const token=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('');
let client=token();
try{
  const key='journal-'+pair;
  client=sessionStorage.getItem(key)||client;
  sessionStorage.setItem(key,client);
}catch(e){ /* Some private tabs disallow storage. */ }

let ready=false, running=false, queue=[];
const mode=()=>$('qualityHD').checked?'hd':'fast';
const modeName=()=>mode()==='hd'?'高清':'快速';
const lost='未能连接电脑。请检查 Wi-Fi 和电脑上的接收窗口，再重新连接。';

function request(path,file,onProgress){
  return new Promise((resolve,reject)=>{
    const xhr=new XMLHttpRequest();
    xhr.open('POST',path);
    xhr.setRequestHeader('X-Pair',pair);
    xhr.setRequestHeader('X-Client',client);
    xhr.timeout=file?300000:13000;
    if(onProgress)xhr.upload.onprogress=e=>{if(e.lengthComputable)onProgress(e.loaded/e.total);};
    xhr.onerror=xhr.ontimeout=()=>reject(Object.assign(Error(lost),{connection:true}));
    xhr.onload=()=>{
      let data;
      try{data=JSON.parse(xhr.responseText);}catch(e){}
      if(xhr.status===200 && data?.ok)return resolve(data);
      reject(Object.assign(Error(data?.error||'接收失败，请重试'),{
        connection:[403,409,410].includes(xhr.status),expired:[403,409,410].includes(xhr.status)}));
    };
    xhr.send(file||null);
  });
}
function disconnected(error){
  ready=false;
  $('connection').textContent='未连接';
  $('connection').className='off';
  $('problem').textContent=error.message;
  $('warning').hidden=false;
  $('reconnect').hidden=!!error.expired;
}
async function connect(){
  $('connection').textContent='连接中';
  $('connection').className='';
  $('warning').hidden=true;
  try{
    if(!/^[a-zA-Z0-9_-]{32}$/.test(pair))throw Object.assign(Error('请使用手机相机扫描电脑上最新的二维码。'),{expired:true});
    await request('/claim');
    ready=true;
    $('connection').textContent='已连接电脑';
    $('connection').className='live';
  }catch(e){disconnected(e);}
  refresh();
}

// Browser encoders strip EXIF. Read just the original capture time, never location.
async function jpegDate(file){
  try{
    const view=new DataView(await file.slice(0,256*1024).arrayBuffer());
    if(view.getUint16(0)!==0xffd8)return '';
    for(let at=2;at+12<view.byteLength;){
      const marker=view.getUint16(at),length=view.getUint16(at+2);
      if(length<2||marker===0xffda||marker===0xffd9)break;
      if(marker===0xffe1 && view.getUint32(at+4)===0x45786966){
        const base=at+10,little=view.getUint16(base)===0x4949;
        const u16=p=>view.getUint16(p,little),u32=p=>view.getUint32(p,little);
        function tag(pos,id){
          for(let i=0,n=u16(pos);i<n;i++){
            const item=pos+2+12*i;
            if(u16(item)===id)return base+u32(item+8);
          }
        }
        const root=base+u32(base+4),exif=tag(root,0x8769);
        const ptr=(exif&&(tag(exif,0x9003)||tag(exif,0x9004)))||
          tag(root,0x9003)||tag(root,0x9004)||tag(root,0x0132);
        if(!ptr)return '';
        const text=String.fromCharCode(...new Uint8Array(view.buffer,ptr,19));
        return /^\d{4}:\d\d:\d\d \d\d:\d\d:\d\d$/.test(text)?text.slice(0,10).replace(/:/g,'-')+'T'+text.slice(11):'';
      }
      at+=length+2;
    }
  }catch(e){}
  return '';
}

async function shrink(entry){
  const img=new Image(),canvas=document.createElement('canvas');
  try{
    await new Promise((resolve,reject)=>{
      img.onload=resolve;img.onerror=reject;img.src=entry.url;
    });
    const scale=Math.min(1,1600/Math.max(img.naturalWidth,img.naturalHeight));
    canvas.width=Math.max(1,Math.round(img.naturalWidth*scale));
    canvas.height=Math.max(1,Math.round(img.naturalHeight*scale));
    const draw=canvas.getContext('2d');
    draw.fillStyle='#fff';draw.fillRect(0,0,canvas.width,canvas.height);
    draw.drawImage(img,0,0,canvas.width,canvas.height);
    const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.83));
    if(!blob)throw Error();
    return blob;
  }catch(e){throw Error('手机无法压缩这张照片，请切换到高清后重试');}
  finally{canvas.width=canvas.height=0;img.removeAttribute('src');}
}

function clearQueue(){
  for(const item of queue)URL.revokeObjectURL(item.url);
  queue=[];
  $('grid').replaceChildren();
  refresh();
}
function addFile(file){
  const item={key:token(),file,url:URL.createObjectURL(file),done:false,error:''};
  const cell=document.createElement('li'),img=new Image(),del=document.createElement('button');
  item.cell=cell;item.badge=document.createElement('em');item.badge.hidden=true;
  img.alt='';img.loading='lazy';img.onerror=()=>img.hidden=true;img.src=item.url;
  del.textContent='×';del.setAttribute('aria-label','移除 '+file.name);
  del.onclick=()=>{
    if(running)return;
    URL.revokeObjectURL(item.url);
    queue=queue.filter(row=>row!==item);
    cell.remove();refresh();
  };
  item.del=del;
  cell.append(file.name.split('.').pop().toUpperCase().slice(0,5),img,del,item.badge);
  $('grid').append(cell);queue.push(item);
}
function refresh(){
  const left=queue.filter(row=>!row.done);
  const errors=left.filter(row=>row.error);
  const completed=queue.length-left.length;
  const skipped=queue.filter(row=>row.duplicate).length;
  $('quality').disabled=running;
  $('choose').disabled=!ready||running;
  $('empty').hidden=!!queue.length;
  $('queue').hidden=!queue.length;
  $('count').textContent='已选 '+queue.length+' 张';
  $('add').hidden=$('clear').hidden=running||!left.length;
  $('sending').hidden=!running;
  $('send').hidden=running||!left.length;
  $('send').disabled=$('again').disabled=!ready||running;
  $('send').textContent=(errors.length?'重试':'发送')+' '+left.length+' 张 · '+modeName();
  $('again').hidden=running||!!left.length;
  $('message').className=left.length?'':'good';
  $('message').textContent=running?'请保持此页面打开':
    (completed||errors.length?'已导入 '+(completed-skipped)+' 张'+(skipped?'，跳过重复 '+skipped+' 张':'')+
      (errors.length?'，失败 '+errors.length+' 张':''):'选好后点发送，照片会直接加入当前作品');
  $('errors').textContent=[...new Set(errors.map(row=>row.error))].join('。');
  for(const item of queue){
    item.del.hidden=running||item.done;
    item.badge.hidden=!item.done&&!item.error;
    item.badge.className=item.error?'failed':'';
    item.badge.textContent=item.error?'失败':item.duplicate?'重复':'✓';
  }
}
async function send(){
  if(!ready||running)return;
  running=true;
  const todo=queue.filter(item=>!item.done),quality=mode();
  $('progress').value=0;
  refresh();
  try{
    for(const [i,item] of todo.entries()){
      const file=item.file;
      item.error='';
      const step=(i+1)+' / '+todo.length+'　'+modeName();
      $('progress').value=i/todo.length;
      try{
        $('step').textContent=step+' · 正在准备';
        const params=new URLSearchParams({name:file.name,mtime:file.lastModified||0,quality,item:item.key});
        let data=file;
        if(quality==='fast'){
          data=await shrink(item);
          const taken=await jpegDate(file);
          if(taken)params.set('taken',taken);
        }
        if(data.size>80*1024*1024)throw Error('单张超过 80 MB，可尝试快速模式');
        $('step').textContent=step+' · 正在发送';
        const response=await request('/photo?'+params,data,p=>{
          $('progress').value=(i+p*.95)/todo.length;
          if(p===1)$('step').textContent=step+' · 电脑正在保存';
        });
        item.duplicate=!!response.duplicate;item.done=true;
      }catch(e){
        item.error=e.message||'发送未完成，请重试';
        if(e.connection){disconnected(e);break;}
      }
      refresh();
    }
  }finally{
    running=false;refresh();
    if(!ready)$('warning').scrollIntoView({block:'center'});
  }
}
$('photos').onchange=e=>{
  for(const file of e.target.files)addFile(file);
  e.target.value='';refresh();
};
$('choose').onclick=$('add').onclick=()=>$('photos').click();
$('clear').onclick=clearQueue;
$('again').onclick=()=>{clearQueue();$('photos').click();};
$('send').onclick=send;
$('reconnect').onclick=connect;
$('quality').onchange=refresh;
$('qualityHD').checked=true;
connect();
