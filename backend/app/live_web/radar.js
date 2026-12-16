import {$, write, element, replaceWhenChanged} from './track.js';

function median(samples) {
  samples.sort((a, b) => a - b);
  const mid = Math.floor(samples.length / 2);
  return samples.length % 2 ? samples[mid] : (samples[mid - 1] + samples[mid]) / 2;
}

// Compare disjoint windows on the same receiver. A single spike is a poor motion cue.
export function signalSummary(reading, elapsed, offline) {
  if (offline || !reading.fresh || reading.age == null || reading.age + elapsed >= 5) return null;
  const recent = [], prior = [];
  for (const [age, value] of reading.trace) {
    const seconds = age + elapsed;
    if (seconds < 5) recent.push(value);
    else if (seconds < 10) prior.push(value);
  }
  if (!recent.length) return null;
  const value = median(recent);
  let trend = '';
  if (recent.length >= 2 && prior.length >= 2) {
    const delta = value - median(prior);
    trend = Math.abs(delta) < 5 ? 'Steady' : delta > 0 ? '↑ Stronger' : '↓ Weaker';
  }
  return {value, trend};
}

export function createRadar(selectAsset, refresh) {
  let view = 'radar', sessionId, manualStation = false;
  const station = $('radarStation');
  const scope = $('scope');
  function setPaused(paused) {
    scope.classList.toggle('paused', paused);
    write('pauseSweep', paused ? 'Resume sweep' : 'Pause sweep');
  }
  setPaused(matchMedia('(prefers-reduced-motion: reduce)').matches);
  $('pauseSweep').onclick = () => setPaused(!scope.classList.contains('paused'));
  $('showRadar').onclick = () => { view = 'radar'; refresh(); };
  $('showZones').onclick = () => { view = 'zones'; refresh(); };
  station.onchange = () => { manualStation = true; refresh(); };

  return function renderRadar(session, selected, elapsed, offline) {
    const ble = session.source === 'windows_ble';
    const visible = ble && view === 'radar';
    $('viewSwitch').hidden = !ble;
    $('zonePanel').hidden = visible;
    $('radar').hidden = station.hidden = !visible;
    $('showRadar').setAttribute('aria-pressed', visible);
    $('showZones').setAttribute('aria-pressed', !visible);
    if (!visible) return;
    if (sessionId !== session.sessionId) {
      sessionId = session.sessionId;
      manualStation = false;
      station.replaceChildren(...session.stations.map(s => new Option(s.name, s.id)));
    }
    const assets = session.assets;
    if (!manualStation && !offline) {
      // Prefer the first active receiver once, then keep the reference point fixed.
      const active = session.stations.findIndex((_, i) => assets.some(a => a.readings[i].fresh));
      if (active >= 0) {
        station.selectedIndex = active;
        manualStation = true;
      }
    }
    const index = station.selectedIndex;
    const key = sessionId + ':' + session.generation;
    replaceWhenChanged('blips', key, () => assets.map((asset, i) => {
      const dot = element('button', String(i + 1), 'blip');
      dot.tabIndex = -1; // The adjacent list provides the keyboard controls.
      dot.title = asset.alias;
      dot.onclick = () => selectAsset(asset.assetId);
      return dot;
    }));
    replaceWhenChanged('contactList', key, () => assets.map((asset, i) => {
      const row = element('button', '', 'contact');
      row.append(element('span', String(i + 1)), element('strong', asset.alias), element('small', ''));
      row.onclick = () => selectAsset(asset.assetId);
      return row;
    }));
    let count = 0;
    for (const [i, asset] of assets.entries()) {
      const reading = asset.readings[index];
      const summary = signalSummary(reading, elapsed, offline);
      const dot = $('blips').children[i], row = $('contactList').children[i];
      const current = asset.assetId === selected.assetId;
      dot.hidden = !summary;
      dot.classList.toggle('selected', current);
      row.setAttribute('aria-pressed', current);
      const line = row.lastChild;
      if (!summary) {
        line.textContent = offline ? 'Disconnected' : reading.age == null ? 'Waiting' : 'No fresh signal';
        continue;
      }
      count++;
      // Radius is a clipped dBm scale. Stable slots have no physical bearing.
      const radius = Math.min(.91, Math.max(.18, (-30 - summary.value) / 75));
      const angle = [30, 210, 150, 330, 90, 270][i] * Math.PI / 180;
      dot.style.left = (50 + 50 * radius * Math.sin(angle)) + '%';
      dot.style.top = (50 - 50 * radius * Math.cos(angle)) + '%';
      line.textContent = [summary.value + ' dBm', summary.trend].filter(Boolean).join(' · ');
    }
    write('contactCount', offline ? 'Offline' : count + ' of ' + assets.length + ' detected');
    scope.classList.toggle('offline', offline);
  };
}
