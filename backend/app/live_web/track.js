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

function chart(readings, elapsed, offline) {
  const series = readings.map(r => r.trace.map(([t,v]) => [t + elapsed, v]).filter(([t]) => t <= 30));
  const values = series.flat().map(point => point[1]);
  const high = Math.max(-30, Math.ceil(Math.max(...values) / 10) * 10);
  const low = Math.min(-90, Math.floor(Math.min(...values) / 10) * 10);
  const step = Math.ceil((high - low) / 15) * 5;
  replaceWhenChanged('plotTicks', high + '/' + step, () =>
    [0,1,2,3].map(i => element('span', String(high - i * step))));
  $('emptyGraph').hidden = values.length > 0;
  write('emptyGraph', offline ? 'Dashboard offline' : 'Waiting for readings');
  $('signalGraph').classList.toggle('dim', offline);
  for (const [i, points] of series.entries()) {
    let previous;
    const segments = [];
    for (const [seconds, value] of points) {
      const x = 900 - 30 * seconds;
      const y = 2 + (high - value) * 176 / (step * 3);
      // Draw isolated samples as dots and leave gaps when reception drops.
      const move = previous == null || previous - seconds > 3;
      segments.push((move ? 'M' : 'L') + x.toFixed(1) + ',' + y.toFixed(1) + 'h.1');
      previous = seconds;
    }
    $(i ? 'lineB' : 'lineA').setAttribute('d', segments.join(' '));
  }
}

function duration(seconds) {
  const whole = Math.floor(seconds);
  if (seconds > 0 && !whole) return '<1s';
  if (whole < 60) return whole + 's';
  return Math.floor(whole / 60) + 'm ' + whole % 60 + 's';
}

function renderMovement(session, asset, zone, offline) {
  if (!$('movement').open) return;
  const data = session.movement;
  const ready = data?.assetId === asset.assetId;
  const seen = ready && data.lastSeenAt;
  write('lastDetection', !ready ? 'Loading history…' : seen ?
    'Last seen ' + new Date(seen).toLocaleString() : 'No beacon readings yet.');
  const visits = ready ? data.visits : [];
  replaceWhenChanged('roomTotals', ready ? JSON.stringify(data.secondsByRoom) + session.sessionId : '', () =>
    ready ? session.stations.map(st => {
      const item = element('div', '');
      item.append(element('span', st.name), element('strong', duration(data.secondsByRoom[st.id])));
      return item;
    }) : []);
  replaceWhenChanged('visits', JSON.stringify([asset.assetId, ready, zone, offline, visits]), () => {
    if (!ready) return [];
    if (!visits.length) return [element('p', 'Confirmed room visits will appear here.')];
    const room = id => session.stations.find(st => st.id === id).name;
    return visits.map((visit, i) => {
      const active = visit.active && zone === visit.stationId && !offline;
      const previous = visits[i + 1]?.stationId;
      const changed = previous && previous !== visit.stationId;
      const item = element('div', '', 'visit');
      const label = changed ? room(previous) + ' → ' + room(visit.stationId) : room(visit.stationId);
      const range = time(visit.enteredAt) + ' – ' + (active ? 'Now' : time(visit.lastSeenAt));
      item.append(element('strong', label), element('time', range), element('span', duration(visit.durationSeconds)));
      return item;
    });
  });
}

function renderSignal(session, asset, live, zone, elapsed, offline, lost) {
  const calibratedMode = Boolean(asset.readings[0].thresholds);
  $('proximityMetric').hidden = $('movement').hidden = !calibratedMode;
  if (!calibratedMode) live = live.map(r=>({...r, filteredDbm:r.rssiDbm}));
  const best = live.find(r => r.stationId === zone) ||
    live.reduce((best, r) => !best || r.filteredDbm > best.filteredDbm ? r : best, null);
  const station = session.stations.find(st => st.id === best?.stationId);
  const level = best?.proximity;
  write('proximity', lost ? 'Signal Lost' : level || '—');
  $('proximity').className = level === 'Near' ? 'ok' : lost ? 'warn' : '';
  write('proximityNote', best ? (level ? 'To ' + station.name : 'Calibration needed') : '');
  write('signalValue', best?.filteredDbm != null ? String(best.filteredDbm) : '—');
  $('signalUnit').hidden = best?.filteredDbm == null;
  write('signalNote', best ? station.name + (calibratedMode ? ' · 5s median' : ' · Latest') : '');
  let hint = '', step = '';
  if (!offline && session.role === 'host') {
    const connected = session.stations.filter(st => ['scanning','starting','joined'].includes(st.status));
    if (!connected.length && !best) {
      hint = 'Connect a Windows laptop to start receiving Bluetooth signals.';
      step = 'invite';
    } else if (live.length === 2 && !asset.calibration.ready) {
      hint = calibratedMode ? 'Calibrate both rooms to estimate location and proximity.' : 'Calibrate both rooms to estimate location.';
      step = 'check';
    } else if (best && !level && calibratedMode) {
      hint = 'Measure a near and a far position for ' + station.name + '.';
      step = 'proximity';
    } else if (best && connected.length < 2) {
      hint = 'Connect the second laptop to estimate the room.';
      step = 'invite';
    }
  }
  $('cue').hidden = !step;
  write('hint', hint);
  write('nextStep', step === 'invite' ? 'Invite receiver' : 'Calibrate');
  $('nextStep').dataset.target = step;
  $('nextStep').dataset.station = best?.stationId || '';
  chart(asset.readings, elapsed, offline);
  replaceWhenChanged('legend', session.sessionId, () => session.stations.map(st => {
    const item = element('div', '');
    item.append(element('span', st.name), element('small', ''));
    return item;
  }));
  renderMovement(session, asset, zone, offline);
}

export function renderTrack(s,a,elapsed,offline,full) {
  const ble = s.source === 'windows_ble';
  const lab = key => s.stations.find(x=>x.id===key)?.name;
  const last = age(a.age,elapsed);
  const liveReadings = offline ? [] : a.readings.filter(r=>r.fresh && age(r.age,elapsed)<5);
  const n = liveReadings.length;
  const fresh = n > 0;
  const zone = fresh && (!ble || n === 2 && a.readings.every(r=>age(r.age,elapsed)<3)) && a.currentZone;
  const lost = !offline && last >= 15;
  const waiting = ble ? 'Waiting for BLE' : 'Waiting for camera';
  let title = waiting;
  if (offline) title = 'Dashboard disconnected';
  else if (zone) title = ble ? lab(zone) : 'Seen at ' + lab(zone) + ' checkpoint';
  else if (lost) title = ble ? 'Unknown' : 'Checkpoint out of view';
  else if (last >= 5) title = ble ? 'Waiting for signal' : 'Waiting for camera';
  else if (a.state === 'uncertain' && n >= (ble ? 2 : 1)) title = ble ? 'Room uncertain' : 'Checkpoint uncertain';
  else if (n) title = ble ? 'Signal only' : 'Awaiting confirmation';
  else if (ble && s.stations.every(x=>states[x.status] && !['joined','starting'].includes(x.status)))
    title = 'No receivers';
  write('alias',a.alias);
  write('headline', title);
  write('locationLabel', ble ? 'Estimated room' : 'Camera checkpoint');
  let connection = 'Waiting';
  if (offline) connection = 'Offline';
  else if (fresh) connection = ble ? 'Live · ' + n + ' of 2 receivers' : 'Live camera';
  else if (s.stations.some(st => st.status === 'scanning')) connection = 'Listening';
  else if (!s.stations.some(st => ['starting','joined'].includes(st.status))) connection = 'Disconnected';
  write('source',connection);
  $('source').className = fresh ? 'fresh' : 'idle';
  const details = [];
  if (last !== null) details.push('Last seen ' + ageText(last).toLowerCase());
  if (!zone && a.lastConfirmedZone) details.push('Last confirmed in ' + lab(a.lastConfirmedZone) + ' at ' + time(a.lastConfirmedAt));
  else if (ble && a.state === 'uncertain' && !offline) details.push('Checking both signals');
  if (!details.length && !offline) details.push(ble ? 'Waiting for a matching beacon' : 'Waiting for a sighting');
  write('seen',details.join(' · '));
  write('zoneTitle',ble?'Rooms':'Checkpoints');
  for (const id of ['proximityMetric','signalMetric','livePlot','movement']) $(id).hidden = !ble;
  if (ble) renderSignal(s,a,liveReadings,zone,elapsed,offline,lost);
  else $('cue').hidden = true;
  write('viewsTitle',ble ? 'Radar and rooms' : 'Camera checkpoints');
  write('evidenceTitle',ble?'Receiver details':'Sightings');
  write('support',offline?'Last snapshot · disconnected': n+' of 2 stations '+(ble?'receiving':'in view'));
  write('margin',ble && fresh && n===2 && a.delta!=null?'Corrected lead · '+Math.abs(a.delta).toFixed(1)+' dB':'');
  write('chartNote',ble ? 'The graph shows raw readings. The room estimate compares filtered signals from both receivers. Walls and phone orientation can affect strength.' :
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
    const cadence=ble && live ? ' · '+r.count+' in 15 s'+(r.cadenceMs==null?'':' · '+(r.cadenceMs/1000).toFixed(2)+' s median gap') : '';
    box.querySelector('small').textContent=state+(sampleAge==null?'':' · '+ageText(sampleAge))+cadence;
    if (ble) {
      const key = $('legend').children[i];
      key.querySelector('small').textContent = live ? r.rssiDbm + ' dBm' : state;
      key.classList.toggle('quiet', !live);
    }
    diagnostics.push(st.name+' · '+state+' · server receipt '+ageText(age(r.receiptAge,elapsed)));
    write('station'+i,st.name+' · '+state);
  });
  write('reason',offline?'Connection lost. No current location asserted.':a.reason+(ble?
    '. Room estimates compare five-second medians, extended to seven seconds for sparse readings.':''));
  write('diagnosis',diagnostics.join(' / '));
  write('history',full?'Recent only':'Full history');
  const events=s.events.filter(e=>!e.assetId||e.assetId===a.assetId).slice(0,full?100:3);
  replaceWhenChanged('events',JSON.stringify(events),()=>events.length?events.map(e=>{
    const item=element('div','','entry');
    item.append(element('time',time(e.time)),element('span',(e.source==='windows_ble'?'BLE':'Camera')+' · '+e.text,e.alert?'warn':''));
    return item;
  }):[element('p','No observations or station changes yet.')]);
  return zone;
}
