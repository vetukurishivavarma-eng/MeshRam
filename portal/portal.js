'use strict';
const $=id=>document.getElementById(id);
let mode='create',session='',secret='',invite='',pin='',last='',timer;
let link=false;
const sizes={'link':['Link Test',0,0,0],'q4':['Qwen3 4B',2,3,4],'1.5':['Qwen2.5 1.5B',1.5,1.5,2],'0.5':['Qwen2.5 0.5B',1,.75,1]};
function model(){
 const only=$('target').value==='link';
 $('cap').value=only?'0':'2048';
 $('cap').disabled=only;
 if(only){$('size').textContent='CONNECTION ONLY · 5 encrypted echoes. No model. Setup needs 704 MiB available RAM and 768 MiB free temporary storage.';return}
 const [,a,b,c]=sizes[$('target').value];
 $('size').textContent='Allow '+a+' GiB on the host and '+b+' GiB on the worker. Link limit '+c+' GiB plus overhead. Estimates only.';
}
model(); $('target').onchange=model;
for(const id of ['join','create']) $(id).onclick=()=>{
 mode=id; $('secret').value=''; $('consent').checked=false; $('targetBox').hidden=id==='join';
 $('guestHint').hidden=id!=='join';
 if(id==='join'){$('cap').disabled=false;$('cap').value='0'}else model();
 $('secretLabel').textContent=id==='create'?'Room creation key':'Private invitation';
 $('submit').textContent=id==='create'?'Create private room →':'Request to join →';
 for(const name of ['join','create']) $(name).setAttribute('aria-pressed',String(name===id));
};
async function api(action,body={},token=session){
 const response=await fetch('/api/'+action,{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify(body),redirect:'error',cache:'no-store'});
 if(!response.ok)throw Error(response.status===429?'Busy. Try again in a minute.':'Invalid, expired or closed room. Check invitation and matching mode (both select Connection only for Link Test). Check key and RAM (4B needs a 3 GiB worker).');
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
  if(link&&!['available','rss','peak','disk','rtt'].includes(k))continue;
  label.textContent=title;
  v.textContent=s[k]==null?'—':k==='match'?(s[k]?'Yes':'No'): (unit==='GiB'?(s[k]/1073741824).toFixed(2):s[k])+' '+unit;
  dl.append(label,v);
 }
}
function end(message){
 clearTimeout(timer);session=secret=invite=pin=last='';$('code').value='';$('pin').value='';
 $('live').hidden=true;$('error').textContent=message+' Reload to start again.';
}
let activity=Date.now(), reported=0;
for(const event of ['pointerdown','keydown','scroll']) document.addEventListener(event,()=>{activity=Date.now()});
async function refresh(){
 clearTimeout(timer);
 try{
  if(Date.now()-activity>=300000)return end('Idle for five minutes. Room access expired.');
  const observed=activity;
  const r=await api('view',{active:observed!==reported});
  reported=observed;
  if(!session)return;
  $('error').textContent='';
  const host=r.role==='host', [name,,,traffic]=sizes[r.target];
  $('heading').textContent=r.approved?'Room approved':r.joined?'Verify your guest':'Invite a friend';
  if(!host&&!r.approved)$('heading').textContent='Confirm your identity';
  $('info').textContent=name+' · '+r.role+' · '+r.cap/1024+' GiB RAM · '+traffic+' GiB link limit · '+Math.ceil(r.remaining/60)+' min left';
  link=r.target==='link';
  if(link){
   $('info').textContent='CONNECTION ONLY · '+r.role+' · '+Math.ceil(r.remaining/60)+' min left';
   $('file').textContent='Verify MeshRAM-Link-Global.cmd with Get-FileHash';
   $('digest').textContent='SHA256 e9276d29fa30f206f99ddbd4cbc4052ae14d30b413ae8a799d73ff5b7e6224ed';
   $('instructions').textContent='Use your private ticket in MeshRAM-Link-Global.cmd. Compare both session IDs by voice. GOOGLE allows Google STUN to see your IP for NAT discovery. LOCAL skips STUN. Both choose TURN to consent to a Metered relay-only test if configured.';
   $('legend').textContent='Median round trip of five echoes. Results are live for about 25 seconds. No model or inference. End the room when done.';
  }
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
 if(session)timer=setTimeout(refresh,Date.now()-activity>60000?15000:4000);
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
