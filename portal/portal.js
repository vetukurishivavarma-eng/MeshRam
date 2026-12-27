'use strict';
const $=id=>document.getElementById(id);
let mode='create',session='',secret='',invite='',pin='',last='',timer;
const sizes={'q4':['Qwen3 4B',2,3,4],'1.5':['Qwen2.5 1.5B',1.5,1.5,2],'0.5':['Qwen2.5 0.5B',1,.75,1]};
function model(){
 const [,a,b,c]=sizes[$('target').value];
 $('size').textContent='Allow '+a+' GiB on the host and '+b+' GiB on the worker. Link limit '+c+' GiB plus overhead. Estimates only.';
}
model(); $('target').onchange=model;
for(const id of ['join','create']) $(id).onclick=()=>{
 mode=id; $('secret').value=''; $('consent').checked=false; $('targetBox').hidden=id==='join';
 $('guestHint').hidden=id!=='join';
 $('cap').value=id==='join'?'3072':'2048';
 $('secretLabel').textContent=id==='create'?'Room creation key':'Private invitation';
 $('submit').textContent=id==='create'?'Create private room →':'Request to join →';
 for(const name of ['join','create']) $(name).setAttribute('aria-pressed',String(name===id));
};
async function api(action,body={},token=session){
 const response=await fetch('/api/'+action,{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify(body),redirect:'error',cache:'no-store'});
 if(!response.ok)throw Error(response.status===429?'Busy. Try again in a minute.':'Invalid, expired or closed room. Check key and RAM (4B needs a 3 GiB worker).');
 return response.json();
}
function randomKey(){
 return btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(32)))).replaceAll('+','-').replaceAll('/','_');
}
function card(role,s){
 const root=$(role),title=document.createElement('h2'),state=document.createElement('small'),dl=document.createElement('dl');
 title.textContent=role==='host'?'Coordinator':'Worker';
 state.textContent=s?[s.os,s.path,s.phase].join(' / ').toUpperCase():'OFFLINE · NO CURRENT SAMPLE';
 root.replaceChildren(title,state,dl);
 if(!s)return;
 for(const [k,title,unit] of [['available','Available RAM','GiB'],['allocated','Reserved','GiB'],['rss','Process RAM','GiB'],['peak','Peak sampled','GiB'],['disk','Free storage','GiB'],['layers','Worker layers',''],['mbps','Throughput','Mb/s'],['rtt','Latency','ms'],['baseline','Native baseline','tok/s'],['tps','Generation','tok/s'],['tokens','Generated','tokens'],['match','Matches baseline','']]){
  const label=document.createElement('dt'),v=document.createElement('dd');
  label.textContent=title;
  v.textContent=s[k]==null?'—':k==='match'?(s[k]?'Yes':'No'): (unit==='GiB'?(s[k]/1073741824).toFixed(2):s[k])+' '+unit;
  dl.append(label,v);
 }
}
function end(message){
 clearTimeout(timer);session=secret=invite=pin=last='';$('code').value='';$('pin').value='';
 $('live').hidden=true;$('error').textContent=message+' Reload to start again.';
}
async function refresh(){
 clearTimeout(timer);
 try{
  const r=await api('view');
  if(!session)return;
  $('error').textContent='';
  const host=r.role==='host', [name,,,traffic]=sizes[r.target];
  $('heading').textContent=r.approved?'Room approved':r.joined?'Verify your guest':'Invite a friend';
  if(!host&&!r.approved)$('heading').textContent='Confirm your identity';
  $('info').textContent=name+' · '+r.role+' · '+r.cap/1024+' GiB RAM · '+traffic+' GiB link limit · '+Math.ceil(r.remaining/60)+' min left';
  $('downloadBox').hidden=!r.approved||!r.ticket;
  $('approval').hidden=!host||!r.joined||r.approved;
  $('handoff').hidden=r.approved?!r.ticket:host&&r.joined;
  const value=r.approved?(r.ticket?location.origin+'|'+r.ticket+'|'+secret:''):host?invite:pin;
  if(last!==value){
   $('code').value=last=value;
   $('codeLabel').textContent=r.approved?'Your one-use agent ticket':host?'Send privately to one friend':'Read these digits to the coordinator by voice';
   $('help').textContent=r.approved?'Paste only into your local MeshRAM launcher. Compare session IDs by voice before pairing. Never share this ticket.':host?'Your guest opens this website, chooses Join room and pastes the invitation.':'Check the model and budget above. End the room if they differ from your agreement.';
  }
  for(const role of ['host','guest'])card(role,r.samples[role]);
 }catch(e){if(e.message.startsWith('Invalid'))return end(e.message);for(const role of ['host','guest'])card(role);$('error').textContent='Connection interrupted. Retrying…'}
 if(session)timer=setTimeout(refresh,4000);
}
$('setup').onsubmit=async e=>{
 e.preventDefault();$('submit').disabled=true;
 try{
  const host=mode==='create',parts=$('secret').value.trim().split('.');
  if(!host&&!/^[\w-]{24}\.[\w-]{43}=$/.test($('secret').value.trim()))throw Error('Paste the complete private invitation.');
  secret=host?randomKey():parts[1];
  const r=await api(mode,{target:$('target').value,cap:Number($('cap').value),consent:$('consent').checked},host?$('secret').value.trim():parts[0]);
  session=r.session;invite=host?r.invite+'.'+secret:'';pin=r.confirm;
  $('secret').value='';$('entry').hidden=true;$('live').hidden=false;await refresh();
 }catch(e){$('error').textContent=e.message}finally{$('submit').disabled=false}
};
$('approval').onsubmit=async e=>{e.preventDefault();try{await api('approve',{confirm:$('pin').value});$('pin').value='';await refresh()}catch(e){$('error').textContent=e.message}};
$('close').onclick=async()=>{try{await api('close');end('Room closed.')}catch(e){$('error').textContent=e.message}};
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText($('code').value);$('copy').textContent='Copied';setTimeout(()=>$('copy').textContent='Copy',1800)}catch{$('code').select()}};
fetch('/checksum').then(r=>r.json()).then(v=>$('digest').textContent=$('hash').textContent='SHA256 '+v.sha256).catch(()=>$('hash').textContent='Launcher unavailable');
$('download').onclick=async()=>{
 $('download').disabled=true;
 try{
  const r=await fetch('/api/download',{method:'POST',headers:{Authorization:'Bearer '+session,'Content-Type':'application/json'},body:'{}',redirect:'error'});
  if(!r.ok)throw Error('Download refused. Check room approval and download limit.');
  const file=await r.blob();
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await file.arrayBuffer())),x=>x.toString(16).padStart(2,'0')).join('');
  if($('digest').textContent!=='SHA256 '+hash)throw Error('Download verification failed');
  const a=document.createElement('a');a.href=URL.createObjectURL(file);a.download='MeshRAM.cmd';a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
 }catch(e){$('error').textContent=e.message}finally{$('download').disabled=false}
};
