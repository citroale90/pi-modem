const { chromium }=require('playwright'),fs=require('fs'),assert=require('node:assert/strict');
process.chdir(require('path').join(__dirname,'..','..'));
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
 try{
 for(const reduced of [false,true]){
  const p=await browser.newPage({viewport:{width:390,height:815},deviceScaleFactor:2,hasTouch:true,isMobile:true,reducedMotion:reduced?'reduce':'no-preference',colorScheme:'light'});
  const faults=[];
  p.on('pageerror',e=>faults.push(e.message));
  await p.route('**/*',r=>{
   const k=new URL(r.request().url()).pathname;
   if(k==='/')return r.fulfill({body:fs.readFileSync('android/assets/mobile.html','utf8').replace('<script defer src="rtc.js">','<script defer src="fixture.js"></script><script defer src="rtc.js">'),contentType:'text/html; charset=utf-8'});
   if(k==='/fixture.js')return r.fulfill({path:'android/tests/fixture.js'});
   if(/^\/(rtc.js|mobile.(js|css))$/.test(k))return r.fulfill({body:fs.readFileSync('android/assets'+k,'utf8').replaceAll('__PI_TIMEZONE__','Etc/UTC').replaceAll('PDM_STUN_PORT',''),contentType:k.endsWith('css')?'text/css':'text/javascript'});
   return r.abort();
  });
  await p.goto('https://localhost/');
  await p.locator('.row').first().waitFor({timeout:4000});
  const capture=async (name)=>{
   await p.waitForTimeout(540);
   if(!reduced&&process.env.GALLERY)await p.screenshot({path:'docs/assets/android'+name+'.png'});
  };
  await capture('');
  for(const name of ['sms','book','keys','calls']){
   const count=await p.evaluate(tab=>{
     document.querySelector('[data-tab='+tab+']').click();
     return document.getAnimations().filter(a=>a instanceof Animation&&!(a instanceof CSSTransition)&&!(a instanceof CSSAnimation)).length;
   },name);
   assert.equal(count>0,!reduced,'motion '+name);
   await capture(name==='calls'?'':'-'+name);
   assert.equal(await p.locator('.slideTab').count(),0);
   if(name==='sms'){
    await p.locator('.row .person').first().tap();
    await capture('-thread');
    await p.locator('#leave').tap();
   }
   if(name==='keys'){
    await p.locator('#digits button').first().tap();
    assert.equal(await p.inputValue('#number'),'1');
   }
  }
  await p.emulateMedia({colorScheme:'dark'});
  await capture('-dark');
  await p.evaluate(()=>{for(let i=0;i<24;i++)document.querySelectorAll('nav button')[i%4].click()});
  await p.waitForTimeout(640);
  assert.equal(await p.locator('.slideTab').count(),0);
  assert.equal(await p.locator('nav [aria-current]').count(),1);
  assert.deepEqual(faults,[]);assert.deepEqual(await p.evaluate(()=>window.errors),[]);
  console.log(reduced?'motion reduced OK':'motion normal OK');
  await p.close();
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
