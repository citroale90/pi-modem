// Static site only. The inputs come from demo_source.py at build time.
'use strict';
(() => {
  const fixtures = __SAMPLES__;
  const start = Math.floor(Date.now() / 1000);
  const period = 5;
  const limit = fixtures.points.length;
  const tick = () => Math.floor((Date.now() / 1000 - start) / period);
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
    return {...sample, ts: row.ts, point: row, history_limit: limit,
      ui_uptime: row.ts - start, monitor: {}, link_events: {}, speed_running: false};
  }

  function read(path) {
    const url = new URL(path, location.href);
    const now = tick();
    switch (url.pathname) {
      case '/api/status': return snapshot();
      case '/api/network': return structuredClone(fixtures.network);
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
      default: throw new Error('Unsupported request in demo');
    }
  }

  function subscribe(update) {
    if (timer !== undefined) return;
    timer = setInterval(() => {
      if (!document.hidden) update(snapshot());
    }, period * 1000);
  }

  // The actual speed test needs a live modem. Show the bands and link to signal history instead.
  const jump = document.querySelector('[data-jump=".speed-panel"]');
  jump.dataset.jump = '.radio-trends';
  jump.textContent = 'Segnale';
  const tile = document.querySelector('#connSpeed').parentElement;
  tile.querySelector('small').textContent = 'Bande';
  const bands = tile.querySelector('b');
  bands.removeAttribute('id');
  bands.textContent = fixtures.sample.status.bands.join(' · ');
  const caption = tile.querySelector('span');
  caption.removeAttribute('id');
  caption.textContent = 'LTE e 5G';
  for (const el of document.querySelectorAll('.nr-split, .nr-caption, .link-cards')) {
    el.setAttribute('data-inactive','');
  }
  document.querySelector('#outages').closest('article').setAttribute('data-inactive','');

  window.PDM = {profiles: [], live: false, actions: false, sqm: false, mimo: false,
    apk: false, wan: 'wwan0', lan: 'eth0', preview: {read, subscribe}};
})();
