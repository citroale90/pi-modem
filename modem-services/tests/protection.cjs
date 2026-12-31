const assert=require('node:assert/strict');
exports.report=()=>({
 available:true,at:Math.floor(Date.now()/1000),checks:{api:true,appsec:true,web:true,filter:true,history:true,logs:true,chains:true,sets:false,routes:true,policy:true},
 sync:{web:Math.floor(Date.now()/1000),filter:Math.floor(Date.now()/1000)},days:[1,0,234,3,5,0,6],
 categories:{Crawl:232,'Brute force':3},review:{Nextcloud:1},web:0,firewall:65,
 blocks:Array.from({length:20},(_,i)=>({kind:'firewall',reason:i%2?'HTTP':'AppSec',expires:Math.floor(Date.now()/1000)+800+i*1200}))
});
exports.verify=async (page,android=false)=>{
 await page.locator('#protection .protect-issue').waitFor({state:'visible',timeout:3500});
 assert.equal(await page.locator('#protection meter').count(),9);
 assert.match(await page.locator('#protectBody').textContent(),/Nextcloud/);
 const report=page.locator('#protection'),expiry=report.locator('.protect-expiry');
 assert.deepEqual(await report.locator('.protect-grid > div > strong').allTextContents(),['0','65']);
 assert.equal(await report.evaluate(n=>n.scrollWidth<=n.clientWidth+1),true);
 if(android){
   assert.equal(await report.locator('.protect-grid > div > small').innerText(),'Altri 45');
   return;
 }
 assert.equal(await expiry.locator('.protect-count').innerText(),'20 di 65');
 assert(await expiry.locator('ol').isHidden());
 const height=await report.locator('.protect-grid').evaluate(n=>n.offsetHeight);
 await expiry.locator('summary').click();
 assert.equal(await expiry.locator('li:visible').count(),20);
 assert(await expiry.locator('ol').evaluate(n=>n.clientHeight>0&&n.clientHeight<n.scrollHeight));
 assert.equal(await report.locator('.protect-grid').evaluate(n=>n.offsetHeight),height);
 assert(await expiry.evaluate(n=>n.scrollWidth<=n.clientWidth+1));
 await expiry.locator('summary').click();
 assert.equal(await page.locator('#protection').evaluate(n=>n.scrollWidth<=n.clientWidth+1),true);
};
