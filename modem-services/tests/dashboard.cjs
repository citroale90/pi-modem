const {chromium}=require('playwright'),fs=require('fs'),assert=require('node:assert/strict');
const path=require('path').join(__dirname,'..','services','modem-ui','static');
(async()=>{
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
try {
 for(const mode of ['demo','full','partial']){
 const page=await browser.newPage({viewport:{width:1280,height:840},reducedMotion:'reduce'});
 const errors=[],bad=[];
 const live=mode!=='demo',profiles=mode==='demo'?[]:mode==='partial'?['modem','sms']:['modem','management','security','sms','recovery','voice'];
 page.on('pageerror',err=>errors.push(err.stack.slice(0,200)));
 await page.addInitScript(()=>{ window.WebSocket=class{readyState=1;static OPEN=1;constructor(){setTimeout(()=>this.onopen?.(),20)}send(){}close(){}} });
 await page.route('**/*',async r=>{
  const u=new URL(r.request().url()),p=u.pathname;
  if(u.host!=='dashboard.example.org'||r.request().method()!=='GET'){bad.push(p);return r.abort()}
  if(p==='/features.js')return r.fulfill({contentType:'application/javascript',body:'window.PDM='+JSON.stringify({profiles,live,actions:live,apk:live,prefix:'+39',wan:'wwan0',lan:'eth0'})+';'});
  if(p==='/api/status')return r.fulfill({json:{ts:Date.now()/1000,errors:[],demo:!live,status:{state:'connected',operator:'Demo',access_tech:['lte','5g'],signal_quality:88},signal:{lte:{rsrp:-87,snr:12},nr5g:{rsrp:-90,snr:16}},active_radio:{lte:true,nr5g:true},cell:{},point:{},radio:{},monitor:{}}});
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
 assert.equal(nav.length,mode==='demo'?3:mode==='partial'?4:7);
 if(!live)assert.equal(await page.locator('#resetBtn:visible,#speedBtn:visible,#reconnectBtn:visible,.android-row:visible').count(),0);
 for(const width of [1280,768,390,320]){
   await page.setViewportSize({width,height:820});
   if(width===768||width===390)await page.locator('#themeSwitch').click();
   for(const name of nav) {
     await page.locator('button[data-view="'+name+'"]').click({timeout:2000});
     await page.waitForTimeout(170);
     const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
     if(overflow>1)errors.push(name+'/'+width+':'+overflow);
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
     if(name==='connection')assert.equal(await page.locator('#connection .rat-bars i').count(),10);
   }
 }
 console.log('errors',errors.slice(0,4),'unexpected calls',bad.slice(0,6));
 if(errors.length+bad.length)process.exitCode=1;
 await page.close()
 }
} finally {await browser.close()}
})().catch(e=>{console.error(e.message.slice(0,185));process.exitCode=1});
