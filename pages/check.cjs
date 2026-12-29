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
    const page = await browser.newPage({reducedMotion:'reduce', serviceWorkers:'block'});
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
      assert.deepEqual(nav,['overview','connection','diagnostics']);
      assert.match(await page.locator('h1').innerText(),/Demo/);
      assert.equal(await page.locator('#liveText').innerText(),'Dati simulati');
      assert.equal(await page.evaluate(()=>window.PDM.live || window.PDM.actions),false);
      const initial = await page.evaluate(()=>state.modem.ts);
      const initialRequests = requests;
      await page.context().setOffline(true);
      for (const width of [1280,777,390,320]) {
        await page.setViewportSize({width,height:844});
        await page.locator('#themeSwitch').click();
        for (const tab of nav) {
          await page.locator('#nav [data-view="'+tab+'"]').click();
          await page.locator('#'+tab).waitFor({state:'visible'});
          if (tab==='overview') {
            for(const metric of ['snr','rsrp']){
              await page.locator('[data-metric="'+metric+'"]').first().click();
              await page.waitForFunction(label=>document.querySelector('#signalChart')
                .getAttribute('aria-label').includes(label),metric==='snr'?'SINR':'RSRP');
            }
          } else if (tab==='connection') {
            for (const button of await page.locator('#connection [data-jump]').all()) {
              const selector = await button.getAttribute('data-jump');
              const area = page.locator('#connection ' + selector);
              assert.ok(await area.isVisible(), 'Inactive jump target: ' + selector);
              await button.click();
              assert.ok(await area.evaluate(el=>document.activeElement===el));
            }
            await page.locator('#dayMetric').selectOption('rsrq');
            await page.waitForFunction(()=>document.querySelector('#dayNote').textContent.includes('campionati'));
            assert.match(await page.locator('#interfaces').innerText(),/192\.0\.2\.10/);
          } else {
            assert.match(await page.locator('#healthChecks').innerText(),/simulati/);
          }
          assert.equal(await page.locator('#speedBtn:visible,#resetBtn:visible,#reconnectBtn:visible,#sqmSwitch:visible').count(),0);
          assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1),tab+'/'+width);
          if(process.env.PREVIEW_DIR && (width===1280||width===390)){
            await page.evaluate(()=>window.scrollTo(0,0));
            await page.waitForTimeout(300);
            await page.screenshot({path:path.join(process.env.PREVIEW_DIR,tab+width+'.png'),fullPage:true});
          }
        }
        console.log('OK',width,'px',nav.join(', '));
      }
      await page.waitForFunction(ts=>state.modem.ts>ts,initial);
      assert.equal(await page.evaluate(()=>{
        const h=state.history;
        return h.length===720 && h.every((r,i)=>!i||r.ts>h[i-1].ts)
          && PDM.preview.read('/api/history?since='+h.at(-1).ts).points.length===0
          && PDM.preview.read('/api/history?since=0').reset;
      }),true);
      assert.equal(requests,initialRequests);
      assert.deepEqual(errors,[]);
      console.log('OK',requests,'static requests, offline updates, no API or WebSocket');
    } finally { if(errors.length)console.error(errors.slice(0,6)); }
  } finally {
    if(browser) await browser.close();
    if(server) server.close();
  }
}
main().catch(e=>{console.error(e.message.slice(0,420)); process.exitCode=1;});
