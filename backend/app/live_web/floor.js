import {$, write, element} from './track.js';
import {drawQR} from './camera.js';

// Only user-saved geometry and a re-encoded image belong here. Session data stays ephemeral.
function openPlans() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('tracker-floor-plans', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('plans', {keyPath:'id'});
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

function transact(db, mode, operation) {
  return new Promise((resolve, reject) => {
    const transaction = db.transaction('plans', mode);
    const request = operation(transaction.objectStore('plans'));
    transaction.oncomplete = () => resolve(request.result);
    transaction.onabort = () => reject(transaction.error);
  });
}

async function decodePlan(file) {
  if (!['image/jpeg','image/png','image/webp'].includes(file.type) || file.size > 15 * 1024 * 1024)
    throw new Error('Choose a PNG, JPEG or WebP file up to 15 MB.');
  const source = await createImageBitmap(file);
  const copy = document.createElement('canvas');
  const scale = Math.min(1, 2400 / Math.max(source.width, source.height));
  copy.width = Math.max(1, Math.round(source.width * scale));
  copy.height = Math.max(1, Math.round(source.height * scale));
  copy.getContext('2d').drawImage(source, 0, 0, copy.width, copy.height);
  source.close();
  const blob = await new Promise(resolve => copy.toBlob(resolve, 'image/png'));
  if (!blob) throw new Error('The image could not be decoded. Try a smaller plan.');
  return {image:blob, width:copy.width, height:copy.height};
}

const letters = ['A', 'B'];
function pinReading(live, index) {
  if (!live || live.offline) return null;
  const reading = live.asset.readings[index];
  if (!reading.fresh || reading.age + live.elapsed >= 5) return null;
  return reading.rssiDbm == null ? 'Seen' : reading.rssiDbm + ' dBm';
}

function drawLayout(canvas, plan, background, live, pending, cursor) {
  const box = canvas.getBoundingClientRect();
  if (!box.width || !box.height) return;
  const scale = Math.min(window.devicePixelRatio || 1, 3);
  canvas.width = Math.round(box.width * scale);
  canvas.height = Math.round(box.height * scale);
  const ctx = canvas.getContext('2d');
  ctx.scale(scale, scale);
  const {width, height} = box;
  const pad = 23;
  const ratio = Math.min((width - 2 * pad) / plan.width, (height - 2 * pad) / plan.height);
  const w = plan.width * ratio, h = plan.height * ratio;
  const left = (width - w) / 2, top = (height - h) / 2;
  const x = p => left + p.x * w, y = p => top + p.y * h;
  function line(x1, y1, x2, y2) {
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
  }
  function circle(point, radius, color) {
    ctx.beginPath();
    ctx.arc(x(point), y(point), radius, 0, 2 * Math.PI);
    ctx.fillStyle = color;
    ctx.fill();
  }
  ctx.fillStyle = 'white';
  ctx.fillRect(left, top, w, h);
  if (background) {
    ctx.drawImage(background, left, top, w, h);
  } else {
    ctx.strokeStyle = '#dce7f0';
    const spacing = Math.max(1, Math.ceil(12 / ratio));
    for (let i = spacing; i < plan.width; i += spacing)
      line(left + ratio*i, top, left + ratio*i, top + h);
    for (let i = spacing; i < plan.height; i += spacing)
      line(left, top + ratio*i, left + w, top + ratio*i);
    ctx.lineWidth = 3;
    ctx.strokeStyle = '#324960';
    ctx.strokeRect(left, top, w, h);
  }
  ctx.lineWidth = 3;
  ctx.strokeStyle = '#324960';
  ctx.lineCap = 'round';
  for (const [a,b] of plan.walls) line(x(a), y(a), x(b), y(b));
  ctx.font = 'bold 14px system-ui';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  plan.pins.forEach((point,i) => {
    if (!point) return;
    const current = live?.zone && live.zone === live.session.stations[i].id;
    if (current) {
      circle(point, 34, '#0cb48336');
      circle(point, 23, '#00805e');
    }
    circle(point, 17, '#ffffff');
    circle(point, 14, current ? '#06654d' : '#203c69');
    ctx.fillStyle = 'white';
    ctx.fillText(letters[i], x(point), y(point));
    const reading = pinReading(live, i);
    if (reading) {
      const labelX = Math.max(42, Math.min(width - 42, x(point)));
      const labelY = y(point) + (y(point) > height - 48 ? -34 : 34);
      ctx.save();
      ctx.fillStyle = '#122e44';
      ctx.beginPath();
      ctx.roundRect(labelX - 38, labelY - 11, 76, 22, 6);
      ctx.fill();
      ctx.font = '600 12px system-ui';
      ctx.fillStyle = 'white';
      ctx.fillText(reading, labelX, labelY);
      ctx.restore();
    }
  });
  if (pending) circle(pending, 5, '#2056c7');
  if (cursor) {
    ctx.lineWidth = 2;
    ctx.strokeStyle = '#de5e13';
    line(x(cursor)-9, y(cursor), x(cursor)+9, y(cursor));
    line(x(cursor), y(cursor)-9, x(cursor), y(cursor)+9);
  }
  return {left, top, w, h};
}

export function createFloorPlan() {
  const canvas = $('layout'), sites = $('sites');
  const tools = document.querySelectorAll('[data-tool]');
  let db, initialized = false, busy = false, editing = false;
  let saved = [], plan, background, live, frame, pending, cursor, tool;
  const history = [];
  function message(text = '') {
    write('mapError', text);
    $('mapError').hidden = !text;
  }
  async function run(task) {
    if (busy) return;
    busy = true;
    document.querySelector('.map-card').inert = true;
    document.querySelector('.floor-head').inert = true;
    message();
    try {
      await task();
    } catch (error) {
      message(error instanceof DOMException ? 'Could not read the image or browser storage. Check the file and available space.' : error.message);
    } finally {
      busy = false;
      sites.value = plan?.id || '';
      document.querySelector('.map-card').inert = false;
      document.querySelector('.floor-head').inert = false;
    }
  }
  function paint() {
    if (plan && !$('floor').hidden) frame = drawLayout(canvas, plan, background, live, pending, cursor);
  }
  new ResizeObserver(paint).observe(canvas);
  function hint() {
    const text = tool === 'wall' ? (pending ? 'Tap the other end of the wall.' : 'Tap two endpoints per wall.') :
      'Tap the location of receiver ' + tool.toUpperCase() + '.';
    write('mapHint', text + ' Use arrow keys and Enter for precise placement.');
    $('undoPoint').disabled = !pending && !history.length;
    $('savePlan').disabled = !!pending;
  }
  function selectTool(name) {
    tool = name;
    pending = cursor = null;
    for (const button of tools) button.setAttribute('aria-pressed', button.dataset.tool === name);
    hint();
    paint();
  }
  function controls() {
    sites.replaceChildren(...saved.map(site => new Option(site.name, site.id)));
    sites.hidden = !plan || editing;
    sites.value = plan?.id || '';
    $('newPlan').hidden = sites.hidden;
    $('cancelNew').hidden = !saved.length;
    $('planStart').hidden = !!plan;
    $('mapArea').hidden = !plan;
    $('editTools').hidden = $('saveTools').hidden = !editing;
    $('planActions').hidden = editing;
    canvas.classList.toggle('editing', editing);
    canvas.tabIndex = editing ? 0 : -1;
    if (plan) {
      $('siteName').value = plan.name;
      write('mapSize', plan.image ? 'Imported plan' : plan.width + ' × ' + plan.height + ' m');
    }
    history.length = 0;
    selectTool('a');
    renderStations();
  }
  async function load(site, edit = false) {
    const bitmap = site?.image ? await createImageBitmap(site.image) : null;
    background?.close();
    background = bitmap;
    plan = site ? structuredClone(site) : null;
    editing = edit;
    controls();
  }
  async function initialize() {
    drawQR($('scanQR'), $('scanGuide').querySelector('a').href);
    try {
      db = await openPlans();
      saved = await transact(db, 'readonly', store => store.getAll());
      saved.sort((a,b) => b.modified - a.modified);
    } catch {
      message('Browser storage is unavailable. Plans can be used until this page closes.');
    }
    await load(saved[0]);
  }
  function begin(width, height, image = null) {
    return load({id:crypto.randomUUID(), name:'', width, height, image, pins:[null,null], walls:[]}, true);
  }
  function place(point) {
    if (tool === 'wall' && !pending) {
      pending = point;
    } else {
      if (pending && point.x === pending.x && point.y === pending.y) return;
      history.push({pins:[...plan.pins], walls:[...plan.walls]});
      if (tool === 'wall') plan.walls.push([pending, point]);
      else plan.pins[tool === 'a' ? 0 : 1] = point;
      pending = null;
    }
    hint();
    paint();
  }
  const clamp = value => Math.max(0, Math.min(1, value));
  canvas.onclick = event => {
    if (!editing || !frame) return;
    const {left,top,w,h} = frame;
    const x = (event.offsetX - left) / w, y = (event.offsetY - top) / h;
    if (x < -.02 || x > 1.02 || y < -.02 || y > 1.02) return;
    const snap = (v, size) => clamp(plan.image ? v : Math.round(v * size * 10) / (size * 10));
    cursor = null;
    place({x:snap(x,plan.width), y:snap(y,plan.height)});
  };
  canvas.onkeydown = e => {
    if (!editing) return;
    if (e.key === 'Escape') { selectTool(tool); return; }
    if (!['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Enter'].includes(e.key)) return;
    e.preventDefault();
    cursor ||= {x:.5, y:.5};
    if (e.key === 'Enter') { place({...cursor}); return; }
    const dx = Number(e.key === 'ArrowRight') - Number(e.key === 'ArrowLeft');
    const dy = Number(e.key === 'ArrowDown') - Number(e.key === 'ArrowUp');
    cursor.x = clamp(cursor.x + dx * (plan.image ? .01 : .1 / plan.width));
    cursor.y = clamp(cursor.y + dy * (plan.image ? .01 : .1 / plan.height));
    paint();
  };
  for (const button of tools) button.onclick = () => selectTool(button.dataset.tool);
  $('undoPoint').onclick = () => {
    if (pending) pending = null;
    else if (history.length) Object.assign(plan, history.pop());
    hint();
    paint();
  };
  $('dimensions').onsubmit = event => {
    event.preventDefault();
    const fields = event.currentTarget.elements;
    run(() => begin(fields.width.valueAsNumber, fields.depth.valueAsNumber));
  };
  $('importPlan').onclick = () => $('imageFile').click();
  $('imageFile').onchange = event => {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    run(async () => {
      const {width, height, image} = await decodePlan(file);
      await begin(width, height, image);
    });
  };
  sites.onchange = () => run(() => load(saved.find(s => s.id === sites.value)));
  $('newPlan').onclick = () => run(() => load(null));
  $('cancelNew').onclick = () => run(() => load(saved[0]));
  $('editPlan').onclick = () => { editing = true; controls(); };
  $('cancelEdit').onclick = () => run(() => load(saved.find(s => s.id === plan.id) || saved[0]));
  $('savePlan').onclick = () => run(async () => {
    const name = $('siteName').value.trim();
    if (!name) throw new Error('Name this location before saving.');
    if (saved.some(site => site.id !== plan.id && site.name.toLowerCase() === name.toLowerCase()))
      throw new Error('Choose a different location name.');
    const site = {...plan, name, modified:Date.now()};
    if (db) await transact(db, 'readwrite', store => store.put(site));
    else message('Saved for this tab only. Browser storage is unavailable.');
    saved = [site, ...saved.filter(s => s.id !== site.id)];
    plan = structuredClone(site);
    editing = false;
    controls();
  });
  $('removePlan').onclick = () => run(async () => {
    if (!confirm('Delete “' + plan.name + '” and its receiver pins from this browser?')) return;
    if (db) await transact(db, 'readwrite', store => store.delete(plan.id));
    saved = saved.filter(s => s.id !== plan.id);
    await load(saved[0]);
  });

  function renderStations() {
    $('mapLive').hidden = !live;
    if (!live) return;
    const {session} = live;
    write('mapStatus', $('headline').textContent);
    const rows = session.stations.map((station, i) => {
      const value = pinReading(live, i);
      const status = plan?.pins[i] ? '' : ' · Unplaced';
      const row = element('div', '', 'row map-reading');
      row.append(element('span', letters[i] + ' · ' + station.name + status), element('strong', value || '—', value ? 'ok' : ''));
      return row;
    });
    $('mapReadings').replaceChildren(...rows);
  }
  return {
    update(data) {
      const changed = data?.zone !== live?.zone || letters.some((_, i) => pinReading(data, i) !== pinReading(live, i));
      live = data;
      if ($('floor').hidden) return;
      if (!initialized) {
        initialized = true;
        run(initialize);
      }
      renderStations();
      if (changed) paint();
    }
  };
}
