// Optional two-minute browser test. Run only against a disposable loopback server.
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const {setTimeout: sleep} = require('node:timers/promises');
const url = process.env.TEST_SITE;
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(url), 'Set TEST_SITE to a disposable loopback instance');

async function walk(browser) {
  const page = await browser.newPage({viewport:{width:390,height:844}});
  const errors = [];
  page.on('pageerror', e=>errors.push(e.message));
  page.setDefaultTimeout(20000);
  await page.goto(url+'/live');
  await page.click('[data-page=create]');
  await page.fill('[name=alias]','Test fixture');
  await page.click('.reuse summary');
  const uuid = crypto.randomUUID();
  await page.fill('[name=serviceUuid]',uuid);
  await page.click('#newSession button');
  await page.waitForFunction(id=>document.querySelector('#uuid').textContent===id, uuid);
  const token = await page.evaluate(()=>sessionStorage.access);
  async function api(action,body,key=token) {
    const res = await page.request.post(url+'/api/v1/live/'+action,{data:body,
      headers:{'X-Tracker':'1',Authorization:'Bearer '+key}});
    assert(res.ok(),action+' HTTP '+res.status());
    return res.json();
  }
  async function enroll(stationId) {
    const {code}=await api('invite',{generation:1,role:'receiver',stationId});
    const {credential,requestId}=await api('join',{role:'receiver',stationId,code});
    await api('approve',{requestId,generation:1});
    const {bindings,stream}=await api('start',{generation:1},credential);
    assert.equal(bindings[0].uuid,uuid);
    return {credential,stream,bindingId:bindings[0].bindingId,sequence:0};
  }
  const stations = [await enroll('lab-a')];
  const mid=[-65,-65], left=[-48,-81], right=[-81,-48];
  let pair=left, running=true, stopB=false;
  async function streamReadings() {
    while (running) {
      await Promise.all(stations.map(async (s,i)=>{
        if (stopB && i===1) return;
        if (!pair || !s.sequence) {
          await api('heartbeat',{streamId:s.stream.streamId,status:'scanning'},s.credential);
        }
        if (pair) {
          const sample = {bindingId:s.bindingId, sequence:++s.sequence, observedAt:new Date().toISOString(),
            sampleAgeMs:0, rssiDbm:pair[i]+(s.sequence%3)-1};
          await api('observations',{...s.stream,samples:[sample]},s.credential);
        }
      }));
      await sleep(620);
    }
  }
  const sender=streamReadings().catch(e=>errors.push(e.message));
  const until=(id,label)=>page.waitForFunction(([id,label])=>
    document.getElementById(id).textContent===label,[id,label]);
  try {
    await page.click('nav [data-page=track]');
    await until('headline','Signal only');
    await page.click('#nextStep');
    await page.click('#capturePoint');
    await until('capturePoint','Measure far');
    pair=right;
    await page.click('#capturePoint');
    await until('pointStatus','Proximity calibrated.');
    await page.click('nav [data-page=track]');
    await until('proximity','Far');
    await until('headline','Signal only');
    console.log('Single receiver calibration passed');
    pair=mid;
    stations.push(await enroll('lab-b'));
    await until('source','Live · 2 of 2 receivers');
    await page.click('#nextStep');
    for (const [i,levels] of [mid,left,right,left,right].entries()) {
      pair=levels;
      await page.click('#collect');
      await page.waitForFunction(step=>document.querySelector('#instruction').textContent.startsWith(step),
        i===4?'Calibration complete':'Step '+(i+2)+' of');
      console.log('Paired measurement',i+1,'passed');
    }
    await page.click('nav [data-page=track]');
    await until('headline','Lab B');
    await until('proximity','Near');
    await page.click('#movement summary');
    await page.waitForSelector('.visit');
    pair=mid;
    await until('headline','Room uncertain');
    await until('proximity','Medium');
    pair=left;
    await until('headline','Lab A');
    await page.waitForSelector('.visit strong:text("Lab B → Lab A")');
    for (const width of [320,390,1280]) {
      await page.setViewportSize({width,height:850});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      if (width>320) await page.screenshot({path:'evidence/live/walk-fixture-'+width+'.png',fullPage:true});
    }
    pair=null;
    await until('proximity','Signal Lost');
    assert.equal(await page.textContent('#signalValue'),'—');
    const totals=await page.textContent('#roomTotals');
    await sleep(1200);
    assert.equal(await page.textContent('#roomTotals'),totals);
    pair=right;
    await until('headline','Lab B');
    await until('proximity','Near');
    await page.waitForSelector('.visit strong:text("Lab A → Lab B")');
    stopB=true;
    await sleep(800);
    const b=stations[1];
    await api('stop',{status:'failed',streamId:b.stream.streamId},b.credential);
    await until('headline','Signal only');
    await until('proximity','Far');
    assert.deepEqual(errors,[]);
    console.log('PASS: dual calibration, proximity, room transitions, ambiguity, loss, recovery and receiver failure.');
  } catch (error) {
    console.error(await page.locator('#track').innerText(), errors);
    throw error;
  } finally {
    running=false;
    await sender;
    await api('end',{generation:1});
  }
}

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.TEST_CHROME});
  try { await walk(browser); } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
