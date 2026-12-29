// Static site only. The inputs come from demo_source.py at build time.
'use strict';
(() => {
  const fixtures = __SAMPLES__;
  const startedAt = performance.now();
  const start = Math.floor(Date.now() / 1000);
  const period = 5;
  const limit = fixtures.points.length;
  // Anchor samples to the page clock, even across wall clock adjustments.
  const tick = () => Math.floor((performance.now() - startedAt) / (period * 1000));
  const model = createDemo(start, fixtures);
  let timer;

  function point(index) {
    const row = fixtures.points[((index % limit) + limit) % limit];
    return {...row, ts: start + index * period};
  }

  function snapshot() {
    const row = point(tick());
    const sample = structuredClone(fixtures.sample);
    for (const [prefix, radio] of [['lte', 'lte'], ['nr', 'nr5g']]) {
      for (const metric of ['rsrp', 'rsrq', 'snr']) {
        sample.signal[radio][metric] = row[prefix + '_' + metric];
      }
    }
    sample.radio.updated_at = row.ts;
    Object.assign(sample.status, {modes:'LTE + NR NSA',primary_port:'cdc-wdm0',ports:['wwan0','cdc-wdm0','ttyUSB0'],
      drivers:['qmi_wwan','option'],plugin:'generic',manufacturer:'Example',model:'Demo 5G',
      model_note:'Demo',chipset:'5G NR',revision:'DEMO-1.0',power:'on'});
    return {...sample, ts: row.ts, point: row, history_limit: limit,
      ...model.status()};
  }

  function read(path) {
    const url = new URL(path, location.href);
    const now = tick();
    switch (url.pathname) {
      case '/api/status': return snapshot();
      case '/api/network': {
        const network = structuredClone(fixtures.network);
        for (const [i,link] of network.interfaces.entries()) {
          link.rx_bytes += now * (i ? 254000 : 1280000);
          link.tx_bytes += now * (i ? 1280000 : 254000);
        }
        return network;
      }
      case '/api/system': return {...fixtures.system, uptime_seconds: fixtures.system.uptime_seconds + now * period};
      case '/api/history': {
        const since = url.searchParams.get('since');
        const index = (Number(since) - start) / period;
        const valid = since !== null && Number.isInteger(index) && index <= now && index > now - limit;
        const size = valid ? now - index : limit;
        return {points: Array.from({length: size}, (_, i) => point(now - size + 1 + i)),
          reset: since !== null && !valid};
      }
      case '/api/radio/day': {
        const day = structuredClone(fixtures.day);
        const delta = start + now * period - day.until;
        day.until += delta;
        for (const row of day.points) row.ts += delta;
        return day;
      }
      default: return structuredClone(model.api(url));
    }
  }

  function subscribe(update) {
    if (timer !== undefined) return;
    timer = setInterval(() => {
      if (!document.hidden) update(snapshot());
    }, period * 1000);
  }

  // The dashboard also has HTTP paths outside get() for commands, live radio and RX.
  // Route all of them locally. connect-src 'none' is a second, independent barrier.
  window.fetch = async (path,options={})=>{
    const url = new URL(path,location.href);
    const data = model.api(url, options.body ? JSON.parse(options.body) : {}, options.method);
    return new Response(JSON.stringify(data),{headers:{'Content-Type':'application/json'}});
  };
  window.PDM = {profiles:['modem','management','security','recovery','sms','voice','firewall'],
    live:true, actions:true, sqm:true, mimo:true, apk:false, prefix:'+1',
    wan:'wwan0', lan:'eth0', preview:{read,subscribe}};
})();
