const {chromium}=require('playwright'),fs=require('fs'),assert=require('node:assert/strict');
const path=require('path').join(__dirname,'..','services','modem-ui','static');
(async()=>{
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
try {
 for(const mode of ['demo','full','partial']){
 const page=await browser.newPage({viewport:{width:1280,height:840},reducedMotion:'reduce'});
 const errors=[],bad=[];
 let started=0,liveReads=0,deltas=0;
 const live=mode!=='demo',profiles=mode==='demo'?[]:mode==='partial'?['modem','sms']:['modem','management','security','sms','recovery','voice'];
 page.on('pageerror',err=>errors.push(err.stack.slice(0,200)));
 await page.addInitScript(()=>{ window.WebSocket=class{readyState=1;static OPEN=1;constructor(){setTimeout(()=>this.onopen?.(),20)}send(){}close(){}} });
 await page.route('**/*',async r=>{
  const u=new URL(r.request().url()),p=u.pathname;
  if(p==='/api/reliability'&&mode==='full')return r.fulfill({json:require('./reliability.cjs').report(Number(u.searchParams.get('days')))});
  if(p==='/api/security/protection'&&mode==='full')return r.fulfill({json:require('./protection.cjs').report()});
  const k=p,now=Date.now()/1000;
  if(u.host==='dashboard.example.org'&&mode==='full'){
   if(p==='/api/history'&&u.searchParams.has('since'))deltas++;
   if(p==='/api/speedtest/start'&&r.request().method()==='POST'){
     assert.equal(r.request().headers()['x-modem-ui'],'1');
     started++;
     return r.fulfill({status:202,json:{running:true,started_at:1,live:{phase:'connecting'}}});
   }
   if(p==='/api/speedtest'&&!started)return r.fulfill({json:{running:false,available:true}});
   if(p==='/api/speedtest'&&started){
     liveReads++;
     const live={phase:'download',download_mbps:101,download_samples:[10,50,101],download_latency_ms:33,progress:.45};
     if(liveReads<4)return r.fulfill({json:{running:true,live,started_at:1}});
     return r.fulfill({json:{running:false,result:{...live,timestamp:new Date().toISOString(),upload_mbps:20,packet_loss:0}}});
   }
 const trace=Array.from({length:60},(_,i)=>[now-60+i,i<5?2:i<30?100+Math.sin(i)*15+i:2,i<30||i>50?.5:32+Math.cos(i)*3,null,null,11,i<30?'dl':'ul',28+Math.sin(i)*3]);
  if(k==='/api/network')return r.fulfill({json:{default_route:{dev:'wwan0'},interfaces:[
   {name:'wwan0',present:true,state:'UNKNOWN',wan_status:'active',mtu:1500,addresses:[{address:'192.0.2.7',prefixlen:30}]},
   {name:'eth1',present:true,state:'UP',mtu:1500},{name:'br0',present:true,state:'UP',mtu:1500}
  ]}});
  if(k==='/api/diagnostics/rx'){
   const t=Math.floor(now*100);
   const cpu=Object.fromEntries([.38,.29,.26,.33].map((x,i)=>[i,[t,Math.floor(t*x),t]]));
   return r.fulfill({json:{ok:true,at:now,bytes:t*142000,dropped:0,errors:0,mask:15,selected:[0,1,2,3],index:6,cpu}})
  }
  if(k==='/api/radio/day')return r.fulfill({json:{minutes:0,points:[],until:now}});
  if(k==='/api/sqm')return r.fulfill({json:{ok:true,enabled:true,master:true,iface:'wwan0',mode:'active',rates:[mode==='full'?null:110,null],target:30,delay:1.6,traffic:[.2,.1],ping:[30.7,25],base:[28.9,17.7],trace,down_mode:'responsive',up_mode:'full',queues:[{drops:1},{drops:2}]}});
  if(k==='/api/sqm/quality')return r.fulfill({json:{ok:true,active:true,enabled:true,observed:now,preferred:'prefer_b7_n78',profile:'b7',reason:'preferenza',changed:now-80,ddns:'sync',storage:true,learned:125,history:[{t:now,p:'multi',down:138.1,up:60,dl:100.5,ul:95,idle:35}]}});
  if(k.startsWith('/api/radio/live'))return r.fulfill({json:{mode:'live',active:true,total:[1,20,16,0],sample:{blocks:[2,8,10,0],channel:636480,ts:Date.now()/1000},now:Date.now()/1000,checked:Date.now()/1000,bands:[{state:'primary',band:'B7',width:20}],snr:4.5,nr:'n78',arfcn:636480,rx:[-90,-94,-91,-93]}});
  }
  if(u.host!=='dashboard.example.org'||r.request().method()!=='GET'){bad.push(p);return r.abort()}
  if(p==='/features.js')return r.fulfill({contentType:'application/javascript',body:'window.PDM='+JSON.stringify({profiles,live,sqm:mode==='full',mimo:mode==='full',actions:live,apk:live,prefix:'+39',wan:'wwan0',lan:'eth0'})+';'});
  if(p==='/api/status')return r.fulfill({json:{ts:Date.now()/1000,errors:[],demo:!live,status:{state:'connected',operator:'Demo',access_tech:['lte','5g'],signal_quality:88},signal:{lte:{rsrp:-87,snr:12},nr5g:{rsrp:-90,snr:16}},active_radio:{lte:true,nr5g:true},cell:{},point:{},radio:{},monitor:{measured:true,valid:true,phone:true,traffic:.2}}});
  if(p==='/api/history')return r.fulfill({json:{points:Array.from({length:20},(_,i)=>({ts:Date.now()/1000-95+5*i,lte_rsrp:-90+i%5,nr_rsrp:-102+i%7,lte_snr:17,nr_snr:12}))}});
  if(p==='/api/speedtest/history'&&live)return r.fulfill({json:{results:[{timestamp:new Date().toISOString(),download_mbps:370,upload_mbps:52,ping_ms:20}]}});
  if(['/api/network','/api/system','/api/radio/day'].includes(p)||live&&p.startsWith('/api/'))return r.fulfill({json:{points:[],interfaces:[],services:[],threads:[],available:false}});
  if(p==='/telefono/api/contacts'&&profiles.includes('voice'))return r.fulfill({json:{contacts:[]}});
  // Exercise the real phone markup and cascade without starting the phone client.
  if(p==='/telefono/'&&profiles.includes('voice')){
    const html=fs.readFileSync(path+'/../../telephone-service/web/index.html','utf8');
    return r.fulfill({body:html.replace(/<script[^>]*><\/script>/g,''),contentType:'text/html; charset=utf-8'});
  }
  if(p==='/telefono/style.css'&&profiles.includes('voice'))
    return r.fulfill({path:path+'/../../telephone-service/web/style.css'});
  if(p==='/'||/^\/[a-z.-]+\.(js|css|json)$/.test(p))return r.fulfill({path:path+(p==='/'?'/index.html':p)});
  bad.push(p);return r.fulfill({status:404});
 });
 await page.goto('https://dashboard.example.org/');
 await page.waitForTimeout(500);
 const nav=await page.locator('#nav button:visible').evaluateAll(nodes=>nodes.map(el=>el.dataset.view));
 console.log(mode,nav);
 assert.equal(nav.length,mode==='demo'?3:mode==='partial'?4:8);
 if(mode==='full'){
   await page.locator('button[data-view="connection"]').click();
   await page.waitForFunction(()=>document.querySelector('#speedBtn:enabled')&&document.querySelector('#testState').textContent==='Ultimo risultato');
   assert.equal(started,0);
   assert.ok(deltas>0);
   await page.locator('#speedBtn').click();
   await page.waitForFunction(()=>document.querySelector('#dialPhase').textContent==='Download'&&document.querySelector('.test-face.testing'));
   assert.ok((await page.locator('#downPlot').getAttribute('d')).includes('L'));
   assert.ok((await page.locator('#downDelay').innerText()).includes('33'));
   assert.ok(await page.locator('#speedBtn').isDisabled());
   await page.waitForFunction(()=>document.querySelector('#testState').textContent==='Ultimo risultato');
   assert.equal(started,1);
   assert.ok(await page.locator('#speedBtn').isEnabled());
   await page.locator('button[data-view="overview"]').click();
 }
 // A foldable can resize in place. A menu one button per line also passes the overflow test.
 if(mode==='full'){
   for(const width of [664,390,320,460,461,520,600,760,761,768,820,1000,1001,1120,1121,664]){
     await page.setViewportSize({width,height:820});
     const layout=await page.locator('#nav').evaluate(menu=>{
       const rows=new Map(),clipped=[];
       for(const button of menu.querySelectorAll('button')){
         const box=button.getBoundingClientRect();
         const icon=button.querySelector('.navicon').getBoundingClientRect();
         if(!rows.has(box.top))rows.set(box.top,[]);
         rows.get(box.top).push(box.width);
         if(button.scrollWidth>button.clientWidth+1||!icon.width||getComputedStyle(button).flexDirection!=='row')
           clipped.push(button.dataset.view);
       }
       return {rows:[...rows.values()],clipped,height:menu.getBoundingClientRect().height};
     });
     const expected=width<=460?[3,3,2]:width<=1120?[4,4]:[8];
     assert.deepEqual(layout.rows.map(row=>row.length),expected,'navigation rows at '+width);
     assert.deepEqual(layout.clipped,[],'navigation labels and icons at '+width);
     if(expected.length>1){
       assert.ok(layout.height<=expected.length*56,'navigation height at '+width);
       for(const row of layout.rows)
         assert.ok(Math.max(...row)-Math.min(...row)<1,'navigation widths at '+width);
     }
   }
 }
 if(!live)assert.equal(await page.locator('#resetBtn:visible,#speedBtn:visible,#reconnectBtn:visible,.android-row:visible').count(),0);
 for(const width of [1280,768,390,320]){
   await page.setViewportSize({width,height:820});
   if(width===768||width===390)await page.locator('#themeSwitch').click();
   for(const name of nav) {
     await page.locator('button[data-view="'+name+'"]').click({timeout:2000});
     await page.waitForTimeout(170);
     const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
     if(overflow>1)errors.push(name+'/'+width+':'+overflow);
     if(name==='reliability')await require('./reliability.cjs').verify(page);
     if(name==='security')await require('./protection.cjs').verify(page);
     if(name==='telephone'){
       const phone=page.frameLocator('#telephoneFrame');
       const dial=phone.locator('#dial');
       await dial.waitFor({state:'visible',timeout:3000});
       const theme=await page.locator('html').getAttribute('data-theme');
       assert.equal(await phone.locator('html').getAttribute('data-theme'),theme);
       const colors=await dial.evaluate(button=>{
         const read=()=>{const css=getComputedStyle(button);return [css.color,css.backgroundColor,css.opacity]};
         const disabled=read();
         button.disabled=false;
         const enabled=read();
         button.disabled=true;
         return {disabled,enabled};
       });
       assert.deepEqual(colors.enabled,['rgb(255, 255, 255)','rgb(0, 118, 99)','1']);
       assert.notEqual(colors.disabled[0],colors.disabled[1]);
       assert.notEqual(colors.enabled[1],colors.disabled[1]);
     }
     if(name==='overview'){
       await page.locator('[data-metric="snr"]').click({timeout:1500});
       if(!(await page.locator('#signalChart').getAttribute('aria-label')).includes('SINR'))errors.push('trend');
       await page.locator('[data-metric="rsrp"]').click({timeout:1500});
       const gap=await page.evaluate(()=>{const m=document.querySelector('.meters').getBoundingClientRect(),c=document.querySelector('.carrier').getBoundingClientRect();return Math.max(m.left-c.right,m.top-c.bottom)});
       if(gap<0)errors.push('gap '+width+' '+gap);
       if(await page.locator('#meterLTE b').textContent()!=='-87')errors.push('no signal');
     }
     if(name==='diagnostics'&&mode==='full'&&width===1280){
       await page.locator('#rxPanel').scrollIntoViewIfNeeded();
       await page.waitForFunction(()=>document.querySelectorAll('#rxCores progress').length===4,null,{timeout:5600});
       if(process.env.GALLERY==='1')await page.locator('#rxPanel').screenshot({style:'#nav{position:static!important}',path:require('path').join(__dirname,'../../docs/assets/rx.png')});
     }
     if(name==='connection'&&mode==='full'){
       const card=page.locator('#interfaces .iface').first();
       await card.waitFor({state:'visible',timeout:3000});
       assert.match(await card.innerText(),/Attiva/);
       assert.equal(await card.locator('.led.good').count(),1);
       assert.doesNotMatch(await card.innerText(),/UNKNOWN/);
       await page.waitForFunction(()=>document.querySelector('#sqmUp').textContent==='Senza limite'&&document.querySelector('#rlNr').textContent.includes('n78'),null,{timeout:4200});
       if(process.env.GALLERY==='1'&&[1280,390].includes(width)){
         const file=key=>require('path').join(__dirname,'../../docs/assets/',key+(width===390?'-mobile':'')+'.png');
         await page.locator('#sqm').screenshot({style:'#nav{position:static!important}',path:file('quality')});
         await page.locator('.nr-history').screenshot({style:'#nav{position:static!important}',path:file('connection')});
       }
     }
     if(name==='connection'&&mode!=='full')assert.equal(await page.locator('#sqm:visible,#rlStart:visible,#rawLabel:visible').count(),0);
     if(name==='connection')assert.equal(await page.locator('#connection .rat-bars i').count(),10);
   }
 }
 console.log('errors',errors.slice(0,4),'unexpected calls',bad.slice(0,6));
 if(errors.length+bad.length)process.exitCode=1;
 await page.close()
 }
} finally {await browser.close()}
})().catch(e=>{console.error(e.message.slice(0,185));process.exitCode=1});
