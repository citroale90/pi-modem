const assert=require('node:assert/strict');
exports.report=()=>({
 available:true,at:Math.floor(Date.now()/1000),checks:{api:true,appsec:true,web:true,filter:true,history:true,logs:true,chains:true,sets:false,routes:true,policy:true},
 sync:{web:Math.floor(Date.now()/1000),filter:Math.floor(Date.now()/1000)},days:[1,0,234,3,5,0,6],
 categories:{Crawl:232,'Brute force':3},review:{Nextcloud:1},web:1,firewall:5,
 blocks:[{kind:'web',reason:'Crawl',expires:Math.floor(Date.now()/1000)+210}]
});
exports.verify=async page=>{
 await page.locator('#protection .protect-issue').waitFor({state:'visible',timeout:3500});
 assert.equal(await page.locator('#protection meter').count(),9);
 assert.match(await page.locator('#protectBody').textContent(),/Nextcloud/);
 assert.equal(await page.locator('#protection').evaluate(n=>n.scrollWidth<=n.clientWidth+1),true);
};
