import {cameraAdapter,drawQR} from './camera.js';
import {$,write,element,replaceWhenChanged,ageText,renderTrack} from './track.js';
import {createRadar} from './radar.js';
import {createFloorPlan} from './floor.js';

const BLE='windows_ble', CAMERA='camera_qr';
const storage=sessionStorage;
let token=storage.getItem('access'), session, page='track', step='guide', received=0, beat=0;
let offline=false, full=false, ticket, tag, polling=false, epoch=0, siteStatus='';
const camera=cameraAdapter(api);
const renderRadar=createRadar(selectAsset,render);
const floorPlan=createFloorPlan();
const selected=()=>session?.assets?.find(a=>a.assetId===storage.getItem('selection'))||session?.assets?.[0];
const host=()=>session?.role==='host';
const generation=()=>({generation:session.generation});
const show=(id,visible)=>{$(id).hidden=!visible;};
const error=message=>{ write('error',message||'');show('error',message); };
const data=form=>Object.fromEntries(new FormData(form));
const isLocal=['127.0.0.1','localhost','[::1]'].includes(location.hostname);
const roleLabel={viewer:'Viewer',receiver:'Windows receiver',checkpoint:'Camera station',tag:'Visual tag',host:'Host'};
const url=new URL(location.href);
const invitation=new URLSearchParams(url.hash.slice(1));
history.replaceState(null,'',location.pathname);

async function api(action,body,keepalive=false) {
  const headers={'X-Tracker':'1'};
  if (token) headers.Authorization='Bearer '+token;
  if (body) headers['Content-Type']='application/json';
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),4000);
  try {
    const response=await fetch('/api/v1/live/'+action,{method:body?'POST':'GET',body:JSON.stringify(body),
      cache:'no-store',headers,signal:controller.signal,keepalive,redirect:'error'});
    const result=await response.json();
    if (!response.ok) throw Object.assign(new Error(result.error?.message||'Request failed.'),{status:response.status});
    return result;
  } catch(e) {
    if (e.status) throw e;
    throw new Error('Service unreachable. Check the site address, trusted HTTPS and Wi-Fi.');
  } finally { clearTimeout(timer); }
}

function action(node,fn,event='click') {
  node.addEventListener(event,async e=>{
    e.preventDefault();
    if (node.dataset.busy) return;
    node.dataset.busy='1';
    error('');
    try { await fn(e); }
    catch (e) { error(e.message); $('error').scrollIntoView({block:'nearest'}); }
    finally { delete node.dataset.busy; }
  });
}
function button(text,fn) {
  const b=element('button',text);
  action(b,fn);
  return b;
}
function present(on) {
  document.body.classList.toggle('present',on);
  write('present',on?'Exit presentation':'Present');
}
function navigate(where) {
  error('');
  present(false);
  $('menu').open=false;
  if (!session && where==='setup') where='create';
  if (!session && where==='devices') where='join';
  page=where;
  render();
  window.scrollTo(0,0);
}
function phase(which) {
  step=which;
  for (const id of ['guide','invite','check']) show(id,which===id);
  document.querySelectorAll('.steps button').forEach(b=>b.setAttribute('aria-current',b.dataset.step===step?'page':'false'));
  if (step==='guide' && page==='setup' && host() && session.source===BLE) loadUuid();
}
async function loadUuid() {
  const key=epoch, id=selected().assetId;
  write('uuid','Loading…');
  try {
    const bindings=await api('bindings');
    if (key===epoch && id===selected()?.assetId && session.source===BLE)
      write('uuid',bindings.find(b=>b.assetId===id).uuid);
  } catch(e) { if (key===epoch) error(e.message); }
}
function clearTag() {
  tag=null;
  $('tagQR').width=0;
  show('tagScreen',false);
  document.querySelector('header').inert=false;
  $('session').inert=false;
}
function clearTicket() {
  ticket=null;
  show('ticket',false);
  $('joinQR').width=0;
  write('code','');
}
function disconnect() {
  camera.stop();
  clearTag();
  clearTicket();
  epoch++;
  token=session=null;
  floorPlan.update(null);
  storage.removeItem('access');
  storage.removeItem('selection');
  offline=false;
  write('uuid','');
  $('request').reset();
  navigate('track');
}
function connect(result,where) {
  epoch++;
  token=result.credential;
  storage.setItem('access',token);
  page=where;
  step='guide';
  beat=0;
  render();
  poll();
}
function selectAsset(id) {
  storage.setItem('selection',id);
  full=false;
  clearTicket();
  render();
  if (page==='setup') phase(step);
}
function changeOptions(id,options) {
  replaceWhenChanged(id,JSON.stringify(options),()=>options.map(([value,label])=>new Option(label,value)));
}
function renderMembers(s) {
  const key=JSON.stringify(s.members);
  replaceWhenChanged('members',key,()=>s.members.length?s.members.map(m=>{
    const row=element('div','','entry');
    const name=roleLabel[m.role]+(m.stationId?' · '+s.stations.find(st=>st.id===m.stationId).name:'');
    row.append(element('span',name+' · '+(m.approved?(m.online?'Joined':'Offline'):'Verify '+m.requestId)));
    async function update(action) {
      if (action==='remove' && m.approved && !confirm('Revoke this device and stop its observations?')) return;
      await api(action,{...generation(),requestId:m.requestId});
      await poll();
    }
    if (!m.approved) row.append(button('Approve',()=>update('approve')));
    row.append(button(m.approved?'Remove':'Decline',()=>update('remove')));
    return row;
  }):[element('p','No requests yet. Generate one code per device.')]);
}
function renderSetup(s,a) {
  show('host',host());
  if (!host()) return;
  const ble=s.source===BLE;
  show('bleGuide',ble);
  show('launcher',ble);
  show('cameraGuide',!ble);
  write('switch',ble?'Try camera checkpoints':'Return to BLE');
  const role=ble?'receiver':'checkpoint';
  changeOptions('inviteRole',[
    ...s.stations.map(st=>[role+':'+st.id,roleLabel[role]+' · '+st.name]),
    ['viewer','Viewer · iPhone or browser'],...(!ble?[['tag','Visual tag · '+a.alias]]:[])
  ]);
  write('site',location.origin+(isLocal?' · Local only. Open a trusted network URL before inviting other devices.':''));
  write('joinHelp',ble?'Use a different laptop for each receiver. Enter receiver codes in the launcher. Viewers can scan their join QR or enter a code on the site.':
    'Scan the join QR with the system camera or enter the code on the site. Use a separate browser tab for a host laptop’s checkpoint.');
  renderMembers(s);
  write('checkTitle',(ble?'Bluetooth':'Camera')+' · '+a.stationCount+' of 2 receivers');
  write('cadence',a.readings.map((r,i)=>{
    const status=s.stations[i].status;
    const state=r.fresh ? (!ble || r.ready ? 'Ready' : 'Gathering readings') :
      status==='scanning' ? 'Listening' : 'Check receiver';
    return s.stations[i].name+' · '+state;
  }).join(' / '));
  show('calibration',ble);
  if (!ble) return;
  const c=a.calibration, running=c.remaining!=null;
  const room=s.stations[(c.step+1)%2].name;
  const spot=c.step===0||c.ready?'at the midpoint between rooms':'near the laptop in '+room;
  const pending=a.readings.some(r=>r.thresholds?.remaining!=null || r.thresholds?.next==='far');
  write('instruction',c.ready?'Calibration complete. Keep the laptops in place.':
    'Step '+(c.step+1)+' of 5 · '+(c.step>=3?'Return to the room. ':'')+'Hold the phone '+spot+' for 15 seconds.');
  write('collect',running?'Measuring · '+Math.ceil(c.remaining)+'s':c.ready?'Recalibrate rooms':'Start measurement');
  $('collect').disabled=offline||running||pending||!a.readings.every(r=>r.ready);
  write('progress',pending?'Finish or cancel the proximity measurement below.':
    !running && !c.ready && !a.readings.every(r=>r.ready)?'Wait for steady readings from both receivers.':c.ready?'':c.message);
  changeOptions('proximityStation',s.stations.map(st=>[st.id,st.name]));
  const r=a.readings[$('proximityStation').selectedIndex];
  const p=r.thresholds;
  $('proximitySetup').hidden=!p;
  if (!p) return;
  const near=p.next==='near';
  write('thresholdInfo',p.nearDbm==null?'Measure near and far to set the thresholds.':
    'Near from '+p.nearDbm+' dBm · Far below '+p.farDbm+' dBm · Medium in between.');
  write('pointHint',near?'Hold the phone next to this receiver for 8 seconds.':'Hold it at the far edge of the room for 8 seconds.');
  write('capturePoint',p.remaining!=null?'Measuring · '+Math.ceil(p.remaining)+'s':near?'Measure near':'Measure far');
  $('capturePoint').disabled=offline||running||!r.fresh||p.remaining!=null;
  $('cancelPoint').hidden=p.remaining==null&&near;
  write('pointStatus',!r.fresh?'Waiting for this receiver to hear the phone.':p.message);
}
function render() {
  const s=session, active=s?.approved;
  const floor=page==='floor' && (!token || active);
  show('loading',token&&!s);
  for (const id of ['welcome','create','join','pending','session']) show(id,
    id==='session'?active||floor:id==='pending'?s&&!active:!token && (id===page||id==='welcome'&&page==='track'));
  show('floor',floor);
  show('track',active && page==='track');
  show('devices',active && page==='devices');
  show('settings',active && page==='setup');
  show('camera',active && s.role==='checkpoint');
  show('tagControl',active && s.role==='tag');
  document.querySelector('.toolbar').hidden=!active;
  document.querySelector('.bottom').hidden=!active;
  show('offline',offline);
  document.querySelectorAll('header [data-page]').forEach(b=>{
    b.setAttribute('aria-current',b.dataset.page===page?'page':'false');
    b.disabled=!!token&&!active;
  });
  if (!active) {
    if (s) write('requestId',s.requestId);
    if (floor) floorPlan.update(null);
    return;
  }
  const a=selected(), elapsed=(performance.now()-received)/1000;
  show('management',host());
  show('present',page==='track');
  show('assets',s.assets.length>1);
  changeOptions('assets',s.assets.map(asset=>[asset.assetId,asset.alias]));
  if ($('assets').value!==a.assetId) $('assets').value=a.assetId;
  write('presence',roleLabel[s.role]+' · '+(offline?'Offline':'Viewing session')+' · '+Math.ceil(s.expiresIn/60)+' min remaining');
  write('role','Your role · '+roleLabel[s.role]);
  write('leave',host()?'End session':'Leave');
  replaceWhenChanged('stationList',s.sessionId,()=>s.stations.map((st,i)=>{
    const p=element('p','');p.id='station'+i;return p;
  }));
  const filtered=s.assets.filter(item=>item.alias.toLowerCase().includes($('search').value.toLowerCase()));
  replaceWhenChanged('deviceList',filtered.map(x=>x.assetId).join(','),()=>filtered.map(x=>{
    const row=element('div','','entry');
    row.append(button(x.alias,()=>{selectAsset(x.assetId);navigate('track');}),element('span',''));
    return row;
  }));
  filtered.forEach((x,i)=>$('deviceList').children[i].lastChild.textContent=(offline?'Offline':x.state.replace('_',' '))+' · '+
    ageText(x.age==null?null:x.age+elapsed));
  const zone=renderTrack(s,a,elapsed,offline,full);
  if (page==='track') renderRadar(s,a,elapsed,offline);
  if (floor) floorPlan.update({session:s,asset:a,elapsed,offline,zone});
  if (page==='setup') renderSetup(s,a);
}
async function poll() {
  if (!token||polling) return;
  polling=true;
  const key=epoch;
  const sent=performance.now();
  try {
    const history=page==='track' && $('movement').open && session?.source===BLE && selected();
    const next=await api(history?'snapshot?history='+encodeURIComponent(history.assetId):'snapshot');
    if (key!==epoch) return;
    if (session && (next.sessionId!==session.sessionId || next.revision<session.revision)) return;
    const changed=session?.generation!==next.generation;
    const joined=!session?.approved&&next.approved;
    if (changed) {
      epoch++;
      $('views').open=next.source===CAMERA;
      $('movement').open=$('diagnostics').open=false;
      $('proximitySetup').open=false;
      clearTicket();clearTag();camera.stop();step='guide';write('uuid','');
    }
    session=next;
    received=sent;
    offline=false;
    if (joined && ['tag','checkpoint'].includes(next.role)) page='setup';
    render();
    if ((changed||joined)&&next.approved) phase(step);
    if (next.approved && (sent-beat>=5000 || joined)) {
      beat=sent;
      const stream=camera.stream();
      if (next.role!=='checkpoint' || stream)
        await api('heartbeat',stream?{streamId:stream.streamId,status:'scanning'}:{});
    }
  } catch(e) {
    if (key!==epoch) return;
    if (e.status===401) {disconnect();error(e.message);return;}
    offline=true;
    camera.stop('Paused after network loss. Restart when connected.');
    clearTag();
    write('offline','Connection lost. Showing the last snapshot while reconnecting.');
    render();
  } finally {polling=false;}
}
async function configure(source,addAlias) {
  const text=source===CAMERA?'Stop the Android advertiser first. Camera checkpoints require line of sight. ':'';
  if (!confirm(text+'Stop sensors, clear current readings and calibration, and require new station codes?')) return;
  const before=epoch;
  await api('configure',{...generation(),source,addAlias});
  if (epoch!==before) return;
  epoch++;
  navigate('setup');
  await poll();
}
async function refreshTag() {
  const run=tag;
  if (!run||run.loading||performance.now()<run.next) return;
  run.loading=true;
  try {
    const response=await api('tag',generation());
    if (tag!==run) return;
    drawQR($('tagQR'),response.visualToken);
    run.next=performance.now()+7000;
  } catch(e) { if (tag===run) { clearTag();error(e.message); } }
  finally {run.loading=false;}
}

$('issue').elements.role.id='inviteRole';
document.querySelectorAll('[data-page]').forEach(b=>action(b,()=>{
  navigate(b.dataset.page);
  if (page==='setup'&&session) phase(step);
}));
document.querySelectorAll('[data-step]').forEach(b=>action(b,()=>phase(b.dataset.step)));
$('about').onclick=()=>{$('menu').open=false;$('info').showModal();};
$('present').onclick=()=>present(!document.body.classList.contains('present'));
$('history').onclick=()=>{full=!full;render();};
$('movement').ontoggle=()=>{ if ($('movement').open) { render(); poll(); } };
$('nextStep').onclick=()=>{
  const {target,station}=$('nextStep').dataset;
  navigate('setup');
  phase(target==='proximity'?'check':target);
  if (target==='invite') {
    const next=session.stations.find(st=>!['scanning','starting','joined'].includes(st.status));
    if (next && $('inviteRole').value!=='receiver:'+next.id) {
      clearTicket();
      $('inviteRole').value='receiver:'+next.id;
    }
  }
  if (target==='proximity') {
    $('proximityStation').value=station;
    $('proximitySetup').open=true;
    render();
    $('proximitySetup').scrollIntoView({block:'center'});
  }
};
$('proximityStation').onchange=render;
async function captureProximity(cancel) {
  const a=selected();
  const r=a.readings[$('proximityStation').selectedIndex];
  await api('proximity',{...generation(),assetId:a.assetId,stationId:r.stationId,
    point:cancel?'cancel':r.thresholds.next});
  await poll();
}
action($('capturePoint'),()=>captureProximity(false));
action($('cancelPoint'),()=>captureProximity(true));
$('assets').onchange=e=>selectAsset(e.target.value);
$('search').oninput=render;
$('startCamera').onclick=()=>camera.start(session.generation);
$('showTag').onclick=()=>{
  tag={next:0};
  write('tagAlias','Tracked asset · '+session.assets.find(a=>a.assetId===session.assetId).alias);
  show('tagScreen',true);
  document.querySelector('header').inert=true;
  $('session').inert=true;
  $('exitTag').focus();
  refreshTag();
};
$('exitTag').onclick=clearTag;
document.addEventListener('keydown',e=>{
  if (e.key==='Escape') {present(false);$('menu').open=false;clearTag();}
});
action($('newSession'),async()=>{
  const body=data($('newSession'));
  body.restricted ||= null;
  if (!$('newSession').querySelector('.reuse').open || !body.serviceUuid.trim()) delete body.serviceUuid;
  else {
    body.serviceUuid=body.serviceUuid.trim();
    if (!/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(body.serviceUuid))
      throw new Error('Enter the full 36-character Service UUID from nRF Connect.');
  }
  connect(await api('create',body),'setup');
},'submit');
action($('request'),async()=>{
  const form=data($('request'));
  const [role,stationId]=form.role.split(':');
  localStorage.trackerDevice ||= crypto.randomUUID();
  connect(await api('join',{code:form.code.trim().toUpperCase(),role,stationId,device:localStorage.trackerDevice}),'track');
  $('request').reset();
},'submit');
action($('issue'),async()=>{
  const input=$('inviteRole'), choice=input.value;
  const [role,stationId]=choice.split(':');
  const key=epoch;
  const result=await api('invite',{...generation(),role,stationId,assetId:role==='tag'?selected().assetId:undefined});
  if (key!==epoch) return;
  const link=location.origin+'/live#'+new URLSearchParams({role:choice,code:result.code});
  ticket={link:role==='receiver'?location.origin:link,expires:performance.now()+result.expiresIn*1000};
  write('ticketRole',input.selectedOptions[0].text);
  write('code',result.code);
  show('ticket',true);
  show('receiverLaunch',role==='receiver');
  show('copyCommand',role==='receiver');
  show('copyLink',role!=='receiver');
  if (role==='receiver') {
    const site=location.origin.replaceAll("'","''");
    write('receiverCommand',`./receiver/.venv/Scripts/python.exe receiver/receiver.py --station ${stationId} --site '${site}'`);
  }
  show('joinQR',role!=='receiver');
  if (role!=='receiver') drawQR($('joinQR'),link);
},'submit');
$('inviteRole').onchange=clearTicket;
for (const [id,value] of [['copyUuid',()=>$('uuid').textContent],['copyLink',()=>ticket.link],
                          ['copyCommand',()=>$('receiverCommand').textContent],['copyCode',()=>$('code').textContent]])
  action($(id),async()=>{
    await navigator.clipboard.writeText(value());
    const label=$(id).textContent;
    write(id,'Copied');
    setTimeout(()=>write(id,label),1500);
  });
action($('switch'),()=>configure(session.source===BLE?CAMERA:BLE));
action($('reset'),()=>configure(session.source));
action($('add'),()=>configure(session.source,data($('add')).alias),'submit');
action($('collect'),async()=>{
  const a=selected();
  await api('calibrate',{...generation(),assetId:a.assetId,step:a.calibration.step});
  await poll();
});
action($('export'),async()=>{
  const summary=await api('summary');
  const link=element('a','');
  link.href=URL.createObjectURL(new Blob([JSON.stringify(summary)],{type:'application/json'}));
  link.download='tracking-summary.json';
  link.click();
  URL.revokeObjectURL(link.href);
});
document.querySelectorAll('[data-leave]').forEach(b=>action(b,async()=>{
  if (host()&&!confirm('End this session for everyone and erase all observations?')) return;
  await api(host()?'end':'leave',host()?generation():{});
  disconnect();
}));
function suspend() {
  camera.stop('Paused while hidden. Restart the camera in the foreground.');
  clearTag();
}
document.addEventListener('visibilitychange',()=>document.hidden?suspend():poll());
window.addEventListener('pagehide',suspend);
window.addEventListener('pageshow',()=>poll());

async function init() {
  if (url.searchParams.get('view')==='floor') page='floor';
  if (invitation.has('code')&&!token) {
    page='join';
    $('request').elements.role.value=invitation.get('role');
    $('request').elements.code.value=invitation.get('code');
  }
  render();
  try {
    const result=await api('preflight');
    // The static files can be updated while a previous session is still running.
    document.querySelector('.reuse').hidden=!result.canReuseBeacon;
    siteStatus='Service reachable · '+(camera.supported()?'camera API available, permission unchecked':'camera unavailable');
    const target=result.experiments||location.protocol+'//'+location.hostname+':8501/';
    const experiments=new URL(target,location.origin);
    if (experiments.protocol==='https:' || isLocal&&experiments.protocol==='http:') {
      $('replay').href=experiments.href+'?mode=replay';
      $('simulation').href=experiments.href+'?mode=sim';
    }
    if (!result.experiments&&!isLocal) write('experiments','Use the host’s Streamlit site for these modes.');
  } catch(e) {siteStatus=e.message;error(e.message);}
  write('preflight',siteStatus+' · '+(isSecureContext?'secure browser context':'trusted HTTPS required'));
  if (!isSecureContext) error('Open the trusted HTTPS site. A plain LAN address does not support live setup.');
  await poll();
  setInterval(poll,750);
  setInterval(()=>{
    if (ticket) {
      const seconds=Math.ceil((ticket.expires-performance.now())/1000);
      if (seconds<=0) clearTicket();
      else write('expiry','Single use · expires in '+seconds+' s');
    }
    if (tag) refreshTag();
    if (session && (offline||performance.now()-received>1200)) render();
  },500);
}
init();
