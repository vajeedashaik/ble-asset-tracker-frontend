export const $ = id => document.getElementById(id);
export function write(id,value) {
  const node = $(id);
  if (node.textContent !== value) node.textContent = value;
}
export function element(tag, text, cls='') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = cls;
  return node;
}
export function replaceWhenChanged(id,key,render) {
  const box = $(id);
  if (box.dataset.key !== key) {
    box.dataset.key = key;
    box.replaceChildren(...render());
  }
}
export const ageText = age => age == null ? 'Never seen' : age < 1 ? 'Just now' : Math.floor(age) + ' s ago';
const age = (v, elapsed) => v == null ? null : v + elapsed;
const time = iso => new Date(iso).toLocaleTimeString();
const icon = '<svg viewBox="0 0 32 32" aria-hidden="true"><rect x="5" y="6" width="22" height="16" rx="2"/><path d="M5 22h22l4 4H1z"/></svg>';
const states = {
  offline:'Station disconnected', joined:'Station joined', starting:'Waiting for permission', paused:'Paused',
  disabled:'Radio unavailable · turn on Bluetooth', denied:'Check Windows Bluetooth permissions',
  missing:'No BLE adapter · check the driver', busy:'Adapter busy · close other scanners', failed:'Check radio and driver'
};

function chart(svg,trace,elapsed,color,low,high) {
  const points = trace.map(([t,v])=>[t+elapsed,v]).filter(([t])=>t<=30);
  svg.toggleAttribute('hidden',!points.length);
  if (!points.length) { svg.replaceChildren(); return; }
  let prev, path = '';
  for (const [t,value] of points) {
    const x = 300 - 10*t, y = 47 - (value-low)*42/(high-low);
    path += (prev === undefined || prev-t > 1.5 ? ' M' : ' L') + x + ',' + y + 'h.7';
    prev = t;
  }
  svg.innerHTML = '<path stroke="#dce2e8" d="M0 26H300 M100 0V52 M200 0V52"/>' +
    '<path fill="none" stroke="'+color+'" stroke-linecap="round" stroke-width="2.5" d="'+path+'"/>';
}

export function renderTrack(s,a,elapsed,offline,full) {
  const ble = s.source === 'windows_ble';
  const lab = key => s.stations.find(x=>x.id===key)?.name;
  const last = age(a.age,elapsed);
  const n = a.readings.filter(r=>r.fresh && age(r.age,elapsed)<5).length;
  const fresh = !offline && n>0;
  const zone = fresh && n >= (ble?2:1) && (!ble || a.readings.every(r=>age(r.age,elapsed)<3)) && a.currentZone;
  const waiting = ble?'Waiting for BLE':'Waiting for camera';
  let title = waiting;
  if (offline) title = 'Dashboard disconnected';
  else if (zone) title = (ble?'Estimated near ':'Seen at ') + lab(zone) + (ble?'':' checkpoint');
  else if (last >= 15) title = ble?'Signal lost':'Checkpoint out of view';
  else if (last >= 5) title = 'Stale observation';
  else if (a.state === 'uncertain') title = ble?'Between zones':'Checkpoint uncertain';
  else if (n) title = ble?'Signal only':'Awaiting confirmation';
  else if (ble && s.stations.every(x=>states[x.status] && !['joined','starting'].includes(x.status)))
    title = 'Live Bluetooth unavailable';
  write('alias',a.alias);
  write('headline',title);
  write('source',fresh ? (ble?'Live BLE · measured signal':'Live camera · checkpoint') :
    last == null ? waiting : (ble?'BLE · last observation':'Camera · last sighting'));
  $('source').className = fresh?'fresh':'';
  const details = [];
  if (last !== null) details.push('Last observation · '+ageText(last)+(ble?'':' at '+time(a.lastObservedAt)));
  if (ble && fresh && !zone) details.push(a.reason);
  if (!zone && a.lastConfirmedZone)
    details.push('Last '+(ble?'estimate near ':'seen at ')+lab(a.lastConfirmedZone)+' · '+ageText(age(a.confirmedAge,elapsed)));
  if (!details.length) details.push(ble?'Waiting for matching beacon readings from Windows receivers.':'Waiting for a confirmed sighting.');
  write('seen',details.join('   /   '));
  write('zoneTitle',ble?'Zones':'Checkpoints');
  write('evidenceTitle',ble?'Signal strength':'Sightings');
  write('support',offline?'Last snapshot · disconnected': n+' of 2 stations '+(ble?'receiving':'in view'));
  write('margin',ble && fresh && n===2 && a.delta!=null?'Corrected lead · '+Math.abs(a.delta).toFixed(1)+' dB':'');
  const values = ble?a.readings.flatMap(r=>r.trace.map(x=>x[1])):[];
  const low = Math.min(-90,...values), high = Math.max(-35,...values);
  write('scale',values.length?'30 s · raw':'');
  write('chartNote',ble ? (values.length?'Shared scale '+low+' to '+high+' dBm · gaps mean no readings':'Only matching advertisements count.') :
    'Sightings require line of sight. Location between checkpoints is unknown.');
  const key = s.sessionId+s.generation;
  replaceWhenChanged('rooms',key,()=>s.stations.map(st=>{
    const box=element('div','','room');
    box.innerHTML=icon;
    box.append(element('strong',st.name),element('small',''));
    box.append(element('small',st.restricted?'Restricted':'','warn'));
    return box;
  }));
  replaceWhenChanged('readings',key,()=>s.stations.map(st=>{
    const box=element('div','','station');
    box.innerHTML='<div class="row"><strong></strong><b></b></div><small></small>';
    box.querySelector('strong').textContent=st.name;
    if (ble) box.insertAdjacentHTML('beforeend','<svg aria-hidden="true" viewBox="0 0 300 52" preserveAspectRatio="none"></svg>');
    return box;
  }));
  const diagnostics=[];
  s.stations.forEach((st,i)=>{
    const room=$('rooms').children[i], box=$('readings').children[i], r=a.readings[i];
    const past=!zone && st.id===a.lastConfirmedZone;
    room.className='room'+(zone===st.id?' current':past?' last':'');
    room.querySelector('small').textContent=zone===st.id?(ble?'Estimated zone':'Seen here'):past?
      'Last · '+ageText(age(a.confirmedAge,elapsed)):(ble?'Station ':'Checkpoint ')+(i?'B':'A');
    const sampleAge=age(r.age,elapsed);
    const live=fresh && r.fresh && sampleAge<5;
    const state=offline?'Disconnected':live?'Receiving':states[st.status] ||
      (sampleAge==null?(ble?'Waiting for beacon':'Waiting for tag'):sampleAge>=15?(ble?'Signal lost':'Out of view'):'Stale');
    const value=box.querySelector('b');
    value.textContent=ble && r.rssiDbm!=null?(live?'':'Last ')+r.rssiDbm+' dBm':live?'Seen':'—';
    value.className=live?'ok':'';
    box.querySelector('small').textContent=state+(sampleAge==null?'':' · '+ageText(sampleAge));
    if (ble) chart(box.querySelector('svg'),r.trace,elapsed,i?'#2056c7':'#087660',low,high);
    diagnostics.push(st.name+' · '+state+' · server receipt '+ageText(age(r.receiptAge,elapsed)));
    write('station'+i,st.name+' · '+state);
  });
  write('reason',offline?'Connection lost. No current location asserted.':a.reason+(ble?
    '. Three-second median. Two anchors cannot validate X/Y.':''));
  write('diagnosis',diagnostics.join(' / '));
  write('history',full?'Recent only':'Full history');
  const events=s.events.filter(e=>!e.assetId||e.assetId===a.assetId).slice(0,full?100:3);
  replaceWhenChanged('events',JSON.stringify(events),()=>events.length?events.map(e=>{
    const item=element('div','','entry');
    item.append(element('time',time(e.time)),element('span',(e.source==='windows_ble'?'BLE':'Camera')+' · '+e.text,e.alert?'warn':''));
    return item;
  }):[element('p','No observations or station changes yet.')]);
}
