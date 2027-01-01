// Serve just the generated files, with the same project subpath as GitHub Pages.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const types = {'.css':'text/css', '.js':'text/javascript', '.html':'text/html'};
const prefix = '/pi-modem/';

async function main() {
  const target = process.argv[2];
  const remote = target?.startsWith('https://');
  const files = new Map();
  let server, browser, url;
  try {
    if (remote) {
      url = new URL(target);
    } else {
      for (const name of fs.readdirSync(target)) {
        const mime = types[path.extname(name)];
        assert.ok(mime && !fs.lstatSync(path.join(target,name)).isSymbolicLink(),name);
        files.set(prefix + name, {mime, data:fs.readFileSync(path.join(target,name))});
      }
      server = http.createServer((req,res) => {
        const key = req.url.split('?')[0];
        const file = files.get(key === prefix ? prefix + 'index.html' : key);
        if (!file) return res.writeHead(404).end();
        res.writeHead(200, {'Content-Type':file.mime + '; charset=utf-8'}).end(file.data);
      });
      await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
      url = new URL('http://127.0.0.1:' + server.address().port + prefix);
    }
    browser = await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
    const page = await browser.newPage({locale:'it-IT',reducedMotion:'reduce', serviceWorkers:'block'});
    page.setDefaultTimeout(9000);
    const errors = [];
    let requests = 0;
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if(m.type()==='error') errors.push(m.text().slice(0,160)); });
    page.on('websocket', () => errors.push('WebSocket attempted'));
    page.on('response', r => {if (!r.ok()) errors.push(r.status() + ' ' + new URL(r.url()).pathname);});
    await page.route('**/*', route => {
      const r = route.request(), u = new URL(r.url());
      if (u.origin !== url.origin || !u.pathname.startsWith(url.pathname) ||
          r.method() !== 'GET' || !['script','stylesheet','document'].includes(r.resourceType())) {
        errors.push('Unexpected request ' + u.pathname);
        return route.abort();
      }
      requests++;
      return route.continue();
    });
    try {
      await page.goto(url.href, {timeout:30000});
      await page.waitForFunction(()=>document.querySelector('#meterLTE b')?.textContent?.includes('-'));
      const nav = await page.locator('#nav button:visible').evaluateAll(nodes=>nodes.map(el=>el.dataset.view));
      assert.deepEqual(nav,['overview','connection','docker','security','reliability','diagnostics','sms','telephone']);
      assert.match(await page.locator('h1').innerText(),/Demo/);
      assert.equal(await page.locator('#languageSelect').inputValue(),'en');
      assert.equal(await page.locator('#liveText').innerText(),'Simulated data');
      const view=async name=>{
        await page.locator('#nav [data-view="'+name+'"]').click();
        await page.locator('#'+name).waitFor();
      };
      page.on('dialog',d=>d.accept());
      const phone=page.frameLocator('#telephoneFrame');
      await view('telephone');
      await phone.locator('#history .row').first().waitFor();
      const initial = await page.evaluate(()=>state.modem.ts);
      const initialRequests = requests;
      await page.context().setOffline(true);
      for (const width of [1280,777,390,320]) {
        await page.setViewportSize({width,height:844});
        await page.locator('#themeSwitch').click();
        for (const tab of nav) {
          await view(tab);
          if (tab==='overview') {
            for(const metric of ['snr','rsrp']){
              await page.locator('[data-metric="'+metric+'"]').first().click();
              await page.waitForFunction(label=>document.querySelector('#signalChart')
                .getAttribute('aria-label').includes(label),metric==='snr'?'SINR':'RSRP');
            }
          } else if (tab==='connection') {
            await page.locator('#sqmNote').filter({hasText:'Limit adjusted to recent download speed.'}).waitFor();
            await page.locator('#sessionPanel').filter({hasText:'Session quality'}).waitFor();
            await page.locator('#bandChoice').filter({hasText:'Adaptive band selection'}).waitFor();
            assert.equal(await page.locator('#bandScores .q-hour').count(),3);
            await page.locator('#bandStop').filter({hasText:/Last interrupted test.*B3 .*Relay activity/}).waitFor();
            assert.match(await page.locator('#bandReason').innerText(),/Improvement confirmed/);
            await page.selectOption('#demoSSH','lan_ssh');
            await page.locator('#bandPolicy').filter({hasText:'Local SSH · Tests already running continue'}).waitFor();
            await page.locator('#bandReason').filter({hasText:'New tests and band changes on hold'}).waitFor();
            for(const path of ['vpn','nat','mixed']){
              await page.selectOption('#demoSSH',path);
              assert.match(await page.locator('.demo-ssh [role=status]').innerText(),/test stops/);
              await page.waitForFunction(()=>!document.querySelector('#bandPolicy').textContent.includes('Local SSH'));
            }
            await page.selectOption('#demoSSH','none');
            assert.match(await page.locator('#bandPolicy').textContent(),/Paired test.*Training · day 3\/7.*09:00–10:00 and 21:00–22:00.*One pair per 24 hours from.*Next possible test/);
            await page.waitForFunction(()=>document.querySelector('#testCells').textContent.includes('NR-ARFCN'));
            assert.match(await page.locator('#bandPair').innerText(),/B7 .*B1 .*B3 .*B7/);
            for(const summary of await page.locator('#sessionPanel summary').all()){
              await summary.click();
              assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'History overflow '+width);
            }
            assert.match(await page.locator('#sessionCells').textContent(),/630000/);
            assert.match(await page.locator('#sessionGaps').textContent(),/118.*→.*27/);
            assert.doesNotMatch(await page.locator('#sessionPanel').textContent(),/misure|frequenze|degrado|osservato|monitoraggio/i);
            for(const summary of await page.locator('#sessionPanel summary').all())await summary.click();
            for (const button of await page.locator('#connection [data-jump]').all()) {
              const selector = await button.getAttribute('data-jump');
              const area = page.locator('#connection ' + selector);
              assert.ok(await area.isVisible(), 'Inactive jump target: ' + selector);
              await button.click();
              assert.ok(await area.evaluate(el=>document.activeElement===el));
            }
            await page.locator('#dayMetric').selectOption('rsrq');
            await page.waitForFunction(()=>document.querySelector('#dayNote').textContent.includes('sampled'));
            assert.match(await page.locator('#interfaces').innerText(),/192\.0\.2\.10/);
          } else if(tab==='telephone'){
            assert.ok(await phone.locator('body').evaluate(n=>n.scrollWidth<=innerWidth+1),'Phone overflow '+width);
          }
          assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1),tab+'/'+width);
          if(process.env.PREVIEW_DIR&&(width===1280||width===390)){
            await page.evaluate(()=>window.scrollTo(0,0));
            await page.screenshot({path:path.join(process.env.PREVIEW_DIR,tab+width+'.png')});
          }
        }
        console.log('OK',width,'px',nav.join(', '));
      }
      await page.setViewportSize({width:1280,height:855});
      await view('docker');
      await page.waitForFunction(()=>document.querySelectorAll('#dockerRows tr').length===10);
      await page.fill('#dockerSearch','caddy');
      await page.click('[data-log="caddy"]');
      await page.locator('#modalBody pre').waitFor();
      await page.click('#modalClose');
      await page.click('[data-stop="caddy"]');
      await page.click('[data-start="caddy"]');
      await page.locator('[data-stop="caddy"]').waitFor();
      await view('security');
      await page.locator('#protectBody .protect-tags span').filter({hasText:'Notifications · OK'}).waitFor({state:'attached'});
      assert.equal(await page.locator('#protectBody .protect-tags span').count(),14);
      const report=page.locator('#protection');
      await report.getByText('14/14 checks passed').click();
      await report.locator('.protect-tags').waitFor();
      await report.locator('.protect-checks summary').click();
      await report.getByText('Upcoming expirations').click();
      assert.equal(await report.locator('.protect-expiry li:visible').count(),20);
      assert.equal(await report.locator('.protect-count').innerText(),'20 of 50');
      await report.locator('.protect-expiry summary').click();
      await page.locator('#sourceDirectoryRows [data-security-source]').first().click();
      await page.locator('#sourceTimeline li').first().waitFor();
      await page.click('#sourceTimelineMore');
      assert.equal(await page.locator('#sourceTimeline li').count(),30);
      if(process.env.PREVIEW_DIR)fs.writeFileSync(path.join(process.env.PREVIEW_DIR,'source.txt'),await page.locator('#sourceProfileBody').innerText());
      await page.keyboard.press('Escape');
      await page.selectOption('#sourceCountry','DE');
      await page.waitForFunction(()=>document.querySelectorAll('#sourceDirectoryRows [data-security-source]').length===1);
      await view('reliability');
      await page.locator('#relEvents').filter({hasText:'Mobile disconnection'}).waitFor();
      assert.equal(await page.locator('#relCount').innerText(),'2');
      assert.equal(await page.locator('#relMttr').innerText(),'1 min 7 s');
      assert.equal(await page.locator('#relEvents .rel-entry').count(),5);
      assert.match(await page.locator('#relEvents').innerText(),/Public IP change[\s\S]*Ethernet link[\s\S]*2 min 11 s/);
      assert.match(await page.locator('#relCaption').innerText(),/WAN downtime · 2 min 13 s/);
      await page.locator('details:has(#relRadio) summary').click();
      await page.locator('#relDuo').filter({hasText:'Last CrowdSec delivery'}).waitFor();
      assert.match(await page.locator('#relDuo').innerText(),/ClamAV scan[\s\S]*ntfy permissions/);
      assert.equal(await page.locator('#relRx .rx-weak').count(),1);
      assert.match(await page.locator('#relRx').textContent(),/Persistently weak signal/);
      assert.match(await page.locator('#relEvents').textContent(),/Caddy routes verified/);
      const radio=page.locator('#relRadio');
      assert.match(await radio.innerText(),/RSRQ[\s\S]*WAN latency[\s\S]*Call under load · 6\s+37 ms/);
      assert.doesNotMatch(await radio.innerText(),/67 ms|misure|chiamat/i);
      await page.click('[data-days="7"]');
      await page.waitForFunction(()=>document.querySelector('#relCount').textContent==='8');
      assert.match(await radio.innerText(),/Call under load · 42\s+37 ms \/ 67 ms/);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1));
      await view('diagnostics');
      await page.locator('#core-3 progress').waitFor();
      assert.match(await page.locator('#rxPolicy').innerText(),/USB IRQ 153 · CPU 2/);
      await page.locator('#imsGrid').filter({hasText:'Available'}).waitFor();
      await view('sms');
      await page.locator('.sms-thread').first().click();
      await page.fill('#smsReplyText','Network <test> / Rete');
      await page.click('#smsReplyBtn');
      await page.locator('.sms-msg.out').filter({hasText:'Network <test> / Rete'}).waitFor();
      await page.click('#smsCallBtn');
      await phone.locator('#dial').click();
      await phone.locator('#mute').click();
      await phone.locator('#hangup').click();
      await phone.locator('#incoming').click();
      await phone.locator('#answer').click();
      await phone.locator('#hangup').click();
      await view('connection');
      await page.click('#sqmSwitch');
      await page.waitForFunction(()=>document.querySelector('#sqmSwitch').getAttribute('aria-checked')==='false');
      assert.doesNotMatch(await page.locator('#sqmNote').textContent(),/Limit adjusted/);
      await page.click('#sqmSwitch');
      await page.waitForFunction(()=>document.querySelector('#sqmSwitch').getAttribute('aria-checked')==='true');
      await page.click('#speedBtn');
      await page.waitForFunction(()=>state.speed?.live?.phase==='download');
      await page.waitForFunction(()=>state.speed?.live?.phase==='upload');
      await page.waitForFunction(()=>!state.speed.running && state.speedHistory.length===13);
      console.log('OK simulated speed test, CAKE, service stop/start, source profile and filters, reliability, CPU, SMS and calls');
      // At a five-second boundary the feed may have advanced while the
      // dashboard is waiting for its next callback. Wait for the same cursor.
      await page.waitForFunction(ts=>state.modem.ts>ts && state.history.at(-1)?.ts===
        PDM.preview.read('/api/status').ts,initial);
      const history=await page.evaluate(()=>{
        const h=state.history;
        const read=PDM.preview.read;
        const cursor=h.at(-1).ts;
        const delta=read('/api/history?since='+h.at(-2).ts);
        return {size:h.length, ordered:h.every((r,i)=>!i||r.ts>h[i-1].ts),
          delta:delta.points[0]?.ts===cursor && !delta.reset,
          reset:read('/api/history?since=0').reset};
      });
      assert.deepEqual(history,{size:720,ordered:true,delta:true,reset:true});
      await page.waitForFunction(()=>PDM.preview.read('/api/history?since='+state.history.at(-1).ts).points.length===0);
      assert.equal(requests,initialRequests);
      await page.context().setOffline(false);
      await page.selectOption('#languageSelect','it');
      await page.locator('html[lang=it] #connection.active').waitFor();
      await page.selectOption('#demoSSH','lan_ssh');
      await page.locator('#bandPolicy').filter({hasText:'SSH locale · Le misure già avviate proseguono'}).waitFor();
      await page.selectOption('#demoSSH','mixed');
      assert.match(await page.locator('.demo-ssh [role=status]').innerText(),/misura si ferma/);
      await page.selectOption('#demoSSH','none');
      await page.locator('#bandStop').filter({hasText:/Ultima prova interrotta.*B3 .*Attività sul relay/}).waitFor();
      await page.locator('#sqmNote').filter({hasText:'Limite ricalcolato sul download recente.'}).waitFor();
      await page.locator('#sessionPanel').filter({hasText:'Qualità della sessione'}).waitFor();
      await page.locator('#bandChoice').filter({hasText:'Scelta adattiva delle bande'}).waitFor();
      assert.match(await page.locator('#bandPolicy').textContent(),/giorno 3\/7.*09:00–10:00 e 21:00–22:00.*Una coppia ogni 24 ore dal/);
      await page.locator('#liveText').filter({hasText:'Dati simulati'}).waitFor();
      await page.goto(url.href);
      await page.locator('html[lang=it] #overview.active').waitFor();
      await page.setViewportSize({width:360,height:800});
      for(const tab of nav){
        await view(tab);
        if(tab==='reliability'){
          await page.locator('details:has(#relRadio) summary').click();
          await page.locator('#relDuo').filter({hasText:'Ultima scansione riuscita'}).waitFor();
          await page.locator('#relEvents').filter({hasText:'Disconnessione mobile'}).waitFor();
          await page.click('[data-days="30"]');
          await page.waitForFunction(()=>document.querySelector('#relCount').textContent==='31');
          assert.equal(await page.locator('#relEvents .rel-entry').count(),34);
          await radio.filter({hasText:'Chiamata sotto carico · 180'}).waitFor();
        }
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1),'it '+tab);
      }
      await phone.locator('#incoming').filter({hasText:'Simula'}).waitFor();
      await page.selectOption('#languageSelect','en');
      await page.locator('html[lang=en] #telephone.active').waitFor();
      await phone.locator('#incoming').filter({hasText:'Simulate'}).waitFor();
      for (const [file,lang] of [['it.html','it'],['','en']]){
        const deep=new URL(file+'?lang='+lang+'&view=reliability',url);
        await page.goto(deep.href,{timeout:30000});
        await page.locator('html[lang='+lang+'] #reliability.active').waitFor();
        await page.locator('#relDuo').filter({hasText:'ClamAV'}).waitFor();
      }
      assert.deepEqual(errors,[]);
      console.log('OK',requests,'static requests, language preference, offline updates, no API or WebSocket');
    } finally { if(errors.length)console.error(errors.slice(0,6)); }
  } finally {
    if(browser) await browser.close();
    if(server) server.close();
  }
}
main().catch(e=>{console.error(e.stack.slice(0,640)); process.exitCode=1;});
