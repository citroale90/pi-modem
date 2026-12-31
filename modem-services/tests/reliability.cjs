const assert=require('node:assert/strict');
exports.report=(days=1)=>{
 const now=Math.floor(Date.now()/1000);
 return {days,now,last:now-16,coverage:86.8,availability:99.94,count:1,mttr:45,completed:1,down_seconds:45,
 bins:Array.from({length:24},(_,i)=>({n:i<3?0:100,up:i<3?0:i===16?99:100})),
 observed:now, power:{current:5000,temp:52,cores:[2400,2400,2400,2400],reset:0,flags:0},
 summary:{vmin:5.03,peak:64.2},duo:{age:8,router:'armed',modem:'disabled'},
 checks:{hbbs:'ok',hbbr:'ok',termix:'ok',dns:'ok',scan:'ok',acl:'ok'},
          assurance:{success:now-104400,sent:now-1260},
          signal_quality:[{profile:'multi',n:1920*days,rsrq:-9.2,sinr:19.8},{profile:'b7',n:824*days,rsrq:-11,sinr:15.2}],
          latency:{idle:{n:1680*days,p50:22,p95:35},load:{n:77*days,p50:35,p95:59},
            call:{n:23*days,p50:24,p95:39},call_load:{n:6*days,p50:37,p95:days===1?null:67}},
 timeline:[{kind:'ethernet',t:now-50,end:now-46},{kind:'outage',t:now-3600,end:now-3555,sources:['ipv4','mobile'],change:now-3525},
  {kind:'change',t:now-3700},{kind:'repair',service:'termix',result:'verified',t:now-4300}],
 events:[{kind:'outage',t:now-3600,end:now-3555},{kind:'repair',service:'termix',result:'verified',t:now-4300}],
 radio:[{profile:'b7',rtt:32.5,sinr:15,rsrp:-87,n:29,layers:3,rate:94}]}
};
exports.verify=async(page,app=false)=>{
 await page.locator('#relWan').filter({hasText:'99,94%'}).waitFor({timeout:3000});
 for(const d of [7,30,1]){
  await page.locator('[data-days="'+d+'"]').click({timeout:2200});
  assert.equal(await page.locator('[data-days="'+d+'"]').getAttribute('aria-pressed'),'true');
 }
 assert.equal(await page.locator('#relTrack i').count(),24);
 assert.match(await page.locator('#relDuo').innerText(),/Disabilitato/);
 assert.equal(await page.locator('.rel').evaluate(x=>x.scrollWidth-x.clientWidth),0);
 if(!app){
  assert.match(await page.locator('#relEvents').innerText(),/Collegamento Ethernet[\s\S]*Disconnessione mobile[\s\S]*Cambio IP pubblico/);
  assert.equal(await page.locator('#relEvents .rel-entry').count(),4);
  const summary=page.locator('details:has(#relRadio) summary');
  if(!await page.locator('#relRadio').isVisible())await summary.click();
  await page.locator('#relRadio').filter({hasText:'Chiamata sotto carico · 6'}).waitFor({timeout:3000});
  assert.match(await page.locator('#relDuo').innerText(),/Scansione ClamAV[\s\S]*Ultimo invio CrowdSec/);
  assert.equal(await page.locator('.rel').evaluate(x=>x.scrollWidth-x.clientWidth),0);
 }
 if(process.env.PDM_SHOTS){
  const prefix=app?'android':'web', w=page.viewportSize().width;
  await page.screenshot({path:process.env.PDM_SHOTS+'/'+prefix+w+'.png',fullPage:!app});
 }
};
