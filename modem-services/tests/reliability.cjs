const assert=require('node:assert/strict');
exports.report=(days=1)=>{
 const now=Math.floor(Date.now()/1000);
 return {days,now,last:now-16,coverage:86.8,availability:99.94,count:1,mttr:45,
 bins:Array.from({length:24},(_,i)=>({n:i<3?0:100,up:i<3?0:i===16?99:100})),
 observed:now, power:{current:5000,temp:52,cores:[2400,2400,2400,2400],reset:0,flags:0},
 summary:{vmin:5.03,peak:64.2},duo:{age:8,router:'armed',modem:'disabled'},
 checks:{hbbs:'ok',hbbr:'ok',termix:'ok',dns:'ok'},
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
 if(process.env.PDM_SHOTS){
  const prefix=app?'android':'web', w=page.viewportSize().width;
  await page.screenshot({path:process.env.PDM_SHOTS+'/'+prefix+w+'.png',fullPage:!app});
 }
};
