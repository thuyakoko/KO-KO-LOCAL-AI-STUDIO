'use strict';
(() => {
  const byId = id => document.getElementById(id);
  const unavailable = 'Unavailable';
  let previous = null;
  let installed = null;
  let polling = false;

  const samples = [];
  const chart = byId('activity-chart');
  const windowMs = 120000;
  const metrics = {
    cpu: {label:'Host CPU', keys:['cpu'], unit:'%'},
    memory: {label:'Model GPU memory', keys:['memory'], unit:'GB'},
    network: {label:'Network traffic', keys:['rx','tx'], unit:'Mbps'}
  };
  let selected = 'cpu';

  function draw() {
    const width = chart.clientWidth, height = chart.clientHeight;
    if (!width || !height) return;
    const ratio = window.devicePixelRatio || 1;
    chart.width = Math.round(width * ratio);
    chart.height = Math.round(height * ratio);
    const ctx = chart.getContext('2d');
    ctx.scale(ratio, ratio);
    const metric = metrics[selected];
    byId('plot-key').hidden = selected !== 'network';
    const latest = samples.at(-1);
    const values = samples.flatMap(s => metric.keys.map(k => s[k])).filter(Number.isFinite);
    const high = selected === 'cpu' ? 100 : Math.max(0.1, Math.ceil(Math.max(0, ...values) * 10) / 10);
    const style = getComputedStyle(document.body);
    const right = width - 5, left = 34, top = 9, bottom = height - 7;
    const now = latest?.at ?? performance.now();
    const x = t => right - (now - t) / windowMs * (right - left);
    const y = v => bottom - v / high * (bottom - top);
    ctx.font = '10px system-ui';
    ctx.textAlign = 'right';
    for (const fraction of [0, 0.5, 1]) {
      const row = y(high * fraction);
      ctx.fillStyle = style.getPropertyValue('--muted');
      ctx.fillText(Number((high * fraction).toFixed(2)), left - 6, row + 3);
      ctx.strokeStyle = style.getPropertyValue('--border');
      ctx.beginPath(); ctx.moveTo(left, row); ctx.lineTo(right, row); ctx.stroke();
    }
    metric.keys.forEach((key, i) => {
      const color = style.getPropertyValue(i ? '--send-line' : '--receive-line');
      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.lineWidth = 2;
      let prior;
      for (const sample of samples) {
        if (Number.isFinite(sample[key])) {
          const px = x(sample.at), py = y(sample[key]);
          if (prior && Number.isFinite(prior[key]) && sample.at - prior.at < 9000) {
            ctx.beginPath(); ctx.moveTo(x(prior.at), y(prior[key])); ctx.lineTo(px, py); ctx.stroke();
          }
          ctx.beginPath(); ctx.arc(px, py, 2, 0, Math.PI * 2); ctx.fill();
        }
        prior = sample;
      }
    });
    const read = key => Number.isFinite(latest?.[key])
      ? Number(latest[key].toFixed(selected === 'cpu' ? 0 : 2)) + ' ' + metric.unit : '—';
    byId('chart-value').textContent = selected === 'network'
      ? '↓ ' + read('rx') + '   ↑ ' + read('tx') : read(selected);
    byId('plot-message').hidden = metric.keys.some(key => Number.isFinite(latest?.[key]));
    byId('plot-message').textContent = samples.length < 2 ? 'Collecting samples…' : metric.label + ' reading unavailable';
    chart.setAttribute('aria-label', metric.label + ', last two minutes. Latest reading ' + byId('chart-value').textContent);
  }

  for (const button of document.querySelectorAll('[data-chart]')) {
    button.addEventListener('click', () => {
      selected = button.dataset.chart;
      document.querySelectorAll('[data-chart]').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
      draw();
    });
  }
  new ResizeObserver(draw).observe(chart);
  new MutationObserver(draw).observe(document.body, {attributes:true, attributeFilter:['class']});

  function bytes(n) {
    if (!Number.isFinite(n)) return unavailable;
    if (n === 0) return '0 GB';
    return n >= 1e9 ? (n / 1e9).toFixed(2) + ' GB' : (n / 1e6).toFixed(1) + ' MB';
  }

  function list(id, lines, fallback) {
    byId(id).replaceChildren(...(lines.length ? lines : [fallback]).map(text => {
      const item = document.createElement('li');
      item.textContent = text;
      return item;
    }));
  }

  function showLibrary() {
    const query = byId('model-filter').value.trim().toLowerCase();
    const matches = (installed || []).filter(m => m.name.toLowerCase().includes(query));
    list('installed', matches.map(m => m.name + ' · ' + bytes(m.size)),
      installed === null ? 'Ollama unavailable' : installed.length ? 'No matching models' : 'No installed models');
    const url = new URL('https://ollama.com/search');
    if (query) url.searchParams.set('q', query);
    byId('catalog-link').href = url.href;
  }

  function ring(id, value, fraction, detail, split = false) {
    const el = byId('ring-' + id);
    el.querySelector('b').textContent = value;
    el.style.setProperty('--arc', (Number.isFinite(fraction) ? Math.min(1, Math.max(0, fraction)) * 100 : 0) + '%');
    el.classList.toggle('split', split);
    byId('detail-' + id).textContent = detail;
  }

  function display(data) {
    const dt = data.time - previous?.time;
    const cpuTicks = data.cpu && previous?.cpu ? data.cpu[0] - previous.cpu[0] : 0;
    const percent = cpuTicks > 0 ? Math.round(100 * (1 - (data.cpu[1] - previous.cpu[1]) / cpuTicks)) : null;
    const validCPU = percent !== null && percent >= 0 && percent <= 100;
    byId('cpu-load').textContent = validCPU ? percent + '%' : '—';
    byId('cpu-dial').style.setProperty('--load', (validCPU ? percent : 0) + '%');
    const sample = {at:performance.now(), cpu:validCPU && dt < 9 ? percent : null};
    for (const [index, id] of ['rx', 'tx'].entries()) {
      const delta = data.network && previous?.network ? data.network[index] - previous.network[index] : null;
      sample[id] = dt > 0 && dt < 9 && delta !== null && delta >= 0 ? delta * 8 / dt / 1e6 : null;
      byId(id).textContent = dt > 0 && delta !== null && delta >= 0
        ? (delta * 8 / dt / 1e6).toFixed(2) + ' Mbps' : '—';
    }
    const loaded = data.loaded;
    byId('vram').textContent = loaded && loaded.every(m => Number.isFinite(m.vram))
      ? bytes(loaded.reduce((total, m) => total + m.vram, 0)) : unavailable;
    sample.memory = loaded && loaded.every(m => Number.isFinite(m.vram))
      ? loaded.reduce((total, m) => total + m.vram, 0) / 1e9 : null;
    ring('cpu', sample.cpu === null ? '—' : sample.cpu + '%', sample.cpu / 100,
      sample.cpu === null ? 'Awaiting CPU samples' : 'Busy across all cores');
    const allocation = sample.memory === null ? null : sample.memory * 1e9;
    const resident = loaded?.every(m => Number.isFinite(m.size))
      ? loaded.reduce((total, m) => total + m.size, 0) : null;
    ring('gpu', allocation === null ? '—' : bytes(allocation),
      resident > 0 && allocation !== null ? allocation / resident : null,
      allocation === null ? 'Allocation unavailable' : resident > 0 ? 'GPU share of ' + bytes(resident) + ' loaded' :
      loaded.length ? 'GPU allocation' : 'No models loaded');
    const throughput = sample.rx === null || sample.tx === null ? null : sample.rx + sample.tx;
    ring('network', throughput === null ? '—' : Number(throughput.toFixed(2)) + ' Mbps',
      throughput > 0 ? sample.rx / throughput : null,
      throughput === null ? 'Awaiting network samples' :
      '↓ ' + sample.rx.toFixed(2) + ' / ↑ ' + sample.tx.toFixed(2) + ' Mbps', throughput > 0);
    samples.push(sample);
    while (samples[0].at < sample.at - windowMs) samples.shift();
    draw();
    list('loaded', (loaded || []).map(m => m.name + ' · GPU ' + bytes(m.vram)),
      loaded ? 'No model loaded' : 'Ollama unavailable');
    byId('storage').textContent = bytes(data.model_bytes);
    byId('free').textContent = bytes(data.disk_free);
    installed = data.installed ?? null;
    showLibrary();
    previous = data;
  }

  async function poll() {
    if (document.hidden || polling) return;
    polling = true;
    try {
      const result = await fetch('/studio/metrics', {cache:'no-store', signal:AbortSignal.timeout(6000)});
      if (!result.ok) throw new Error();
      display(await result.json());
      byId('sample-status').textContent = 'Updated ' + new Date().toLocaleTimeString() + ' · 4 s interval';
    } catch {
      display({});
      previous = null;
      byId('sample-status').textContent = 'Monitor disconnected';
    } finally {
      polling = false;
    }
  }
  byId('model-filter').addEventListener('input', showLibrary);
  byId('refresh').addEventListener('click', poll);
  if (matchMedia('(max-width:720px)').matches) byId('monitor').open = false;
  document.addEventListener('visibilitychange', poll);
  poll();
  setInterval(poll, 4000);
})();
