// Browser acceptance against a disposable loopback instance. Test data never ships in the site.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const url = process.env.TEST_SITE || 'http://127.0.0.1:8017';
assert.equal(new URL(url).hostname, '127.0.0.1');
const screens = [[1280,720],[390,844],[360,800],[430,932],[768,1024],[844,390],[1440,900],[640,360]];
const errors = [];
async function capture(p,name) {
  for (const [width,height] of screens) {
    await p.setViewportSize({width,height});
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),name+' overflow at '+width);
    if (width===390||width===1280) {
      await p.evaluate(()=>{
        const label=document.createElement('div');
        label.id='fixture';
        label.textContent='AUTOMATED FIXTURE';
        label.style='text-align:center;background:#14202b;color:white;padding:3px 8px;font-size:12px';
        document.body.prepend(label);
      });
      await p.screenshot({path:'evidence/live/'+name+'-'+width+'.png',fullPage:true});
      await p.locator('#fixture').evaluate(n=>n.remove());
    }
  }
  await p.setViewportSize({width:1280,height:720});
}

async function test(browser) {
  console.log('Chromium',browser.version());
  async function page(options={}) {
    const p=await browser.newPage(options);
    p.setDefaultTimeout(12000);
    p.on('pageerror',e=>errors.push(e.message));
    await p.goto(url+'/live');
    return p;
  }
  const p=await page();
  // A floor can be prepared before enrollment and must survive a new page load.
  await p.goto(url+'/live?view=floor');
  await p.fill('#dimensions [name=width]','8');
  await p.fill('#dimensions [name=depth]','5');
  await p.click('#dimensions button');
  await p.fill('#siteName','Test floor');
  await p.locator('#layout').click({position:{x:160,y:140}});
  await p.click('[data-tool=wall]');
  await p.locator('#layout').click({position:{x:250,y:120}});
  assert(await p.isDisabled('#savePlan'));
  await p.locator('#layout').click({position:{x:250,y:260}});
  await p.click('#savePlan');
  await p.waitForSelector('#editPlan');
  const planImage=await p.locator('#layout').screenshot();
  await p.click('#newPlan');
  await p.setInputFiles('#imageFile',{name:'scan.png',mimeType:'image/png',buffer:planImage});
  await p.fill('#siteName','Test scan');
  await p.click('#savePlan');
  await p.waitForSelector('#editPlan');
  await p.goto(url+'/live?view=floor');
  await p.waitForSelector('#sites');
  assert.equal(await p.locator('#sites option:checked').textContent(),'Test scan');
  await p.selectOption('#sites',{label:'Test floor'});
  await p.waitForFunction(()=>document.querySelector('#mapSize').textContent==='8 × 5 m');
  await p.click('nav [data-page=track]');
  async function api(action,body,key) {
    const token=key||await p.evaluate(()=>sessionStorage.access);
    const res=await p.request.fetch(url+'/api/v1/live/'+action,{method:body?'POST':'GET',
      data:body,headers:{'X-Tracker':'1',Authorization:'Bearer '+token}});
    assert.equal(res.status(),200,action+' HTTP '+res.status());
    return res.json();
  }
  let generation=1;
  async function enroll(role,stationId,assetId) {
    const {code}=await api('invite',{generation,role,stationId,assetId});
    const join=await api('join',{role,stationId,code,device:crypto.randomUUID()});
    await api('approve',{requestId:join.requestId,generation});
    if (role==='tag') return join;
    return {...join,...await api('start',{generation},join.credential)};
  }
  await p.waitForSelector('#welcome');
  await capture(p,'default');
  await p.locator('[data-page=create]').focus();
  await p.keyboard.press('Enter');
  await p.selectOption('[name=restricted]','lab-b');
  await p.click('#newSession button');
  await p.waitForFunction(()=>document.querySelector('#uuid').textContent.length===36);
  await p.click('.steps [data-step=invite]');
  await p.selectOption('#inviteRole','viewer');
  await p.click('#issue button');
  await p.waitForSelector('#ticket');
  const joinLink=await p.evaluate(()=>{
    const c=document.querySelector('#joinQR');
    return jsQR(c.getContext('2d').getImageData(0,0,c.width,c.height).data,c.width,c.height).data;
  });
  const v=await page({hasTouch:true,viewport:{width:390,height:844}});
  await v.goto('about:blank');
  await v.goto(joinLink);
  await v.tap('#request button');
  await v.waitForSelector('#pending');
  await p.getByRole('button',{name:'Approve'}).click();
  await v.waitForSelector('#track');
  await p.click('[data-page=track]');
  await capture(p,'offline');
  await p.click('#nextStep');
  assert.equal(await p.inputValue('#inviteRole'),'receiver:lab-a');
  await p.click('#issue button');
  await p.waitForSelector('#receiverCommand');
  const command=await p.textContent('#receiverCommand');
  assert(command.includes('--station lab-a') && command.includes(url));
  assert(!command.includes(await p.textContent('#code')));
  await p.click('nav [data-page=track]');
  console.log('Create, QR join, host approval and disconnected state passed');
  const a=await enroll('receiver','lab-a'), b=await enroll('receiver','lab-b');
  async function emit(r,value) {
    await api('heartbeat',{streamId:r.stream.streamId,status:'scanning'},r.credential);
    const samples=Array.from({length:10},(_,i)=>({bindingId:r.bindings[0].bindingId,
      sequence:i+1,observedAt:new Date().toISOString(),sampleAgeMs:(9-i)*145,rssiDbm:value+(i%4)}));
    await api('observations',{...r.stream,samples},r.credential);
  }
  await Promise.all([emit(a,-52),emit(b,-79)]);
  const submitted=performance.now();
  await p.waitForFunction(()=>document.querySelector('#support').textContent.startsWith('2 of'));
  await v.waitForSelector('text=Signal only');
  await p.waitForFunction(()=>['lineA','lineB'].every(id=>document.getElementById(id).getAttribute('d')?.includes('L')));
  assert.equal(await p.locator('#signalValue').textContent(),'-51');
  assert.equal(await p.locator('#proximityNote').textContent(),'Calibration needed');
  assert(!await p.isVisible('#radar'));
  await capture(p,'dashboard');
  await p.click('#views > summary');
  await p.waitForSelector('.blip:visible');
  const radius=()=>p.locator('.blip').evaluate(dot=>
    Math.hypot(parseFloat(dot.style.left)-50,parseFloat(dot.style.top)-50));
  const radiusA=await radius();
  await p.selectOption('#radarStation','lab-b');
  assert(await radius()>radiusA);
  await p.selectOption('#radarStation','lab-a');
  console.log('Synthetic batch acknowledgments to both dashboards observed',Math.round(performance.now()-submitted),'ms');
  await capture(p,'signal');
  await p.click('#present');
  await p.keyboard.press('Escape');
  assert(!await p.evaluate(()=>document.body.classList.contains('present')));
  await v.context().setOffline(true);
  await v.waitForSelector('#offline');
  await p.waitForSelector('#headline:text("Waiting for signal")');
  assert.equal(await p.locator('#signalValue').textContent(),'—');
  assert.equal(await p.locator('.blip:visible').count(),0);
  assert.equal(await v.locator('.blip:visible').count(),0);
  await capture(p,'stale');
  await v.context().setOffline(false);
  await v.waitForSelector('#offline',{state:'hidden'});
  await v.click('#movement > summary');
  await v.waitForSelector('#lastDetection:text("Last seen")');
  assert.equal(await v.locator('.visit').count(),0);
  console.log('Two synthetic senders, presentation, offline aging and stale UI passed');
  await p.click('#setup');
  await p.click('.steps [data-step=guide]');
  p.on('dialog',d=>d.accept());
  // Delay the old snapshot across a completed configuration change.
  let release, captured;
  const held=new Promise(resolve=>{release=resolve;});
  const ready=new Promise(resolve=>{captured=resolve;});
  await p.route('**/api/v1/live/snapshot',async route=>{
    const response=await route.fetch();
    captured();
    await held;
    await route.fulfill({response});
  },{times:1});
  await ready;
  const switched=p.waitForResponse(r=>r.url().endsWith('/configure')&&r.ok());
  await p.click('#switch');
  await switched;
  await p.waitForTimeout(150);
  release();
  generation++;
  await p.waitForSelector('#cameraGuide');
  assert.equal(await p.locator('#uuid').textContent(),'');
  await v.waitForFunction(()=>document.querySelector('#evidenceTitle').textContent==='Sightings');
  assert(!/dBm/.test(await v.locator('body').innerText()));
  const assetId=a.bindings[0].assetId;
  const tag=await enroll('tag',null,assetId);
  const phone=await page();
  await phone.evaluate(key=>sessionStorage.access=key,tag.credential);
  await phone.reload();
  await phone.click('#showTag');
  await phone.waitForFunction(()=>document.querySelector('#tagQR').width>300);
  const station=await page();
  const {code}=await api('invite',{role:'checkpoint',stationId:'lab-a',generation});
  await station.click('[data-page=join]');
  await station.selectOption('#request select','checkpoint:lab-a');
  await station.fill('#request input',code);
  await station.click('#request button');
  await p.getByRole('button',{name:'Approve'}).click();
  await station.waitForSelector('#startCamera');
  await station.evaluate(()=>{
    navigator.mediaDevices.getUserMedia=async()=>{throw new DOMException('no','NotAllowedError');};
  });
  await station.click('#startCamera');
  await station.waitForFunction(()=>document.querySelector('#cameraState').textContent.includes('permission denied'));
  console.log('Permission denial passed');
  const pixels=await phone.evaluate(()=>document.querySelector('#tagQR').toDataURL());
  assert(pixels.startsWith('data:image/png') && pixels.length>1000,'Visual code is blank');
  await station.evaluate(async encoded=>{
    const bytes=Uint8Array.from(atob(encoded.split(',')[1]),c=>c.charCodeAt(0));
    const image=await createImageBitmap(new Blob([bytes],{type:'image/png'}));
    window.testStreams=[];
    navigator.mediaDevices.getUserMedia=async()=>{
      const c=document.createElement('canvas');
      c.width=c.height=500;
      const stream=c.captureStream(8);
      const timer=setInterval(()=>{
        if (!stream.active) clearInterval(timer);
        c.getContext('2d').drawImage(image,0,0,500,500);
      },120);
      testStreams.push(stream);
      return stream;
    };
  },pixels);
  await station.click('#startCamera');
  try {
    await v.waitForFunction(()=>document.querySelector('#headline').textContent==='Seen at Lab A checkpoint');
  } catch(e) {
    console.log(await station.locator('#cameraState').textContent(),await v.locator('#headline').textContent());
    throw e;
  }
  await capture(v,'camera');
  for(let i=0;i<10;i++){
    await station.click('#stopCamera');
    await station.waitForFunction(()=>testStreams.every(s=>!s.active));
    await station.click('#startCamera');
    await station.waitForFunction(()=>document.querySelector('#cameraState').textContent.startsWith('Camera on'));
  }
  await station.click('#stopCamera');
  await station.waitForFunction(()=>testStreams.every(s=>!s.active));
  await p.click('[data-page=devices]');
  const alias='<img src=x onerror=alert(1)>';
  await p.fill('#add input',alias);
  await p.click('#add button');
  await v.waitForSelector('#assets');
  await v.selectOption('#assets',{label:alias});
  await v.reload();
  await v.waitForFunction(label=>document.querySelector('#alias').textContent===label,alias);
  assert.equal(await v.locator('img').count(),0);
  await v.waitForSelector('text=Waiting for camera',{strict:false});
  await p.click('#leave');
  await v.waitForSelector('#welcome');
  assert.deepEqual(errors,[]);
  console.log('Camera denial, local QR decode, 10 stream restarts, teardown and layout checks passed');
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.TEST_CHROME||undefined});
  try {await test(browser);} finally {await browser.close();}
})().catch(e=>{console.error(e.stack.split('\n').slice(0,6).join('\n'));process.exitCode=1;});
