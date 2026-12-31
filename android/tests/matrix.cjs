const {chromium}=require('playwright'),fs=require('fs');
process.chdir(require('path').join(__dirname,'..','..'));
(async()=>{
 const b=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
 try{

 let failed=0
 for (const test of ['layout','check']){
 const sizes=test==='layout'?[[320,460],[320,568],[345,540],[360,640],[390,760],[412,790],[500,810],[768,920],[568,225],[640,264],[720,288],[844,335],[915,370],[1024,450]]:[[345,595],[390,760],[412,790]];
 for(const [width,height] of sizes){
 const p=await b.newPage({viewport:{width,height},reducedMotion:'reduce',isMobile:false,hasTouch:true,colorScheme:'light'});
 p.on('pageerror',e=>console.log(e.message));
 await p.route('**/*',r=>{
  const k=new URL(r.request().url()).pathname;

  if(k==='/')return r.fulfill({body:fs.readFileSync('android/assets/mobile.html','utf8').replace('<script defer src="rtc.js">','<script defer src="fixture.js"></script><script defer src="rtc.js">'),contentType:'text/html; charset=utf-8'});
  if(k==='/fixture.js')return r.fulfill({path:'android/tests/fixture.js'});
  if(/^\/(rtc.js|mobile.(js|css))$/.test(k))return r.fulfill({body:fs.readFileSync('android/assets'+k,'utf8').replaceAll('__PI_TIMEZONE__','Etc/UTC').replaceAll('PDM_STUN_PORT',''),contentType:k.endsWith('.css')?'text/css':'text/javascript'});
  return r.abort()
 });

 await p.goto('https://localhost/');
 const res=p.evaluate(()=>new Promise((resolve,reject)=>{
    window.addEventListener('message',e=>resolve(e.data),{once:true});
    setTimeout(()=>reject(Error("timeout")),6000);
    })); await p.evaluate(fs.readFileSync('android/tests/'+test+'.js','utf8')); const result=await res;
 console.log(test,width,height,result.errors);failed+=result.errors.length;
 if(test==='layout'){
  await p.evaluate(report=>{const prev=window.fetch;window.fetch=(url,opt)=>url==='/api/security/protection'?Promise.resolve({ok:true,json:async()=>report}):prev(url,opt);if(!document.querySelector('#prefs').open)document.querySelector('#prefs').showModal();document.querySelector('#showProtection').click()},require('../../modem-services/tests/protection.cjs').report());
  await require('../../modem-services/tests/protection.cjs').verify(p,true);
  await p.locator('#closeProtection').click({timeout:2000});
  const rel=require('../../modem-services/tests/reliability.cjs');
  await p.evaluate(report=>{
   const prev=window.fetch;
   window.fetch=(url,opt)=>String(url).startsWith('/api/reliability?days=')?Promise.resolve({ok:true,json:async()=>({...report,days:Number(url.split('=')[1])})}):prev(url,opt);
   document.querySelector('#prefs').showModal();document.querySelector('#showRel').click()
  },rel.report());
  await rel.verify(p,true);
  await p.locator('#closeRel').click({timeout:2000});
 }
 await p.close();
 }}
 if(failed)throw Error('errors: '+failed);
 }finally{await b.close()}
})().catch(e=>{console.error(e.message.slice(0,200));process.exitCode=1});
