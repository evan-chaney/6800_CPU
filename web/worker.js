// Web Worker (module): runs the Python simulator (sim/sim6800) under Pyodide.
// The first message is {cmd: 'init', config}; then {cmd, ...args}.
// Messages out: {type: 'ready'|'state'|'asm'|'error'|'progress', ...}
let config = null;

let S = null;              // Python Session proxy
let running = false;
let timer = null;          // the one pending tick() timer
let wakeOnInt = false;     // stopped in WAI: an NMI/IRQ restarts the run
let speed = 0;             // microsteps per second, 0 = as fast as possible
let lastTick = 0;

function post(type, data) { self.postMessage(Object.assign({ type }, data || {})); }
function state(json) { post('state', { state: JSON.parse(json) }); }

async function init() {
  post('progress', { text: 'loading Python (Pyodide)…' });
  const { loadPyodide } = await import(config.pyodide + 'pyodide.mjs');
  const py = await loadPyodide({ indexURL: config.pyodide });
  post('progress', { text: 'loading the simulator…' });
  const zip = await (await fetch('sim.zip')).arrayBuffer();
  py.unpackArchive(zip, 'zip', { extractDir: '/repo' });
  py.runPython(`
import sys
sys.path.insert(0, '/repo/sim')
from sim6800.web import Session
S = Session()
`);
  S = py.globals.get('S');
  post('progress', { text: 'restoring the board at the monitor prompt…' });
  const snap = await (await fetch('boot_snapshot.json')).text();
  S.load_snapshot(snap);
  const examples = JSON.parse(await (await fetch('examples.json')).text());
  post('ready', { examples, version: config.version });
  state(S.state());
}

function startRun() {
  if (running) return;
  wakeOnInt = false;
  running = true;
  lastTick = performance.now();
  tick();
}

function stopRun() {          // cancels the pending timer, so a later Run can't leave two chains
  running = false;
  wakeOnInt = false;
  if (timer !== null) { clearTimeout(timer); timer = null; }
}

function tick() {
  timer = null;
  if (!running) return;
  const now = performance.now();
  const dt = Math.min(0.1, (now - lastTick) / 1000);
  lastTick = now;
  const budget = speed ? Math.max(1, Math.round(speed * dt)) : 1e9;
  let st;
  try {
    st = JSON.parse(S.run(budget, 40));
  } catch (err) {              // ticks come from timers, outside onmessage's try/catch
    stopRun();
    post('error', { text: String(err) });
    try { post('state', { state: JSON.parse(S.state()), running: false }); }
    catch (_e) { post('state', { state: null, running: false }); }
    return;
  }
  if (st.status !== 'running') {
    // stopped, faulted, or waiting in WAI: nothing more to simulate until the user acts (a WAI
    // also ends on NMI/IRQ, which restarts the run)
    const wai = st.status === 'wai';
    stopRun();
    wakeOnInt = wai;
  }
  post('state', { state: st, running });
  if (running) timer = setTimeout(tick, speed ? 16 : 0);
}

self.onmessage = (e) => {
  const m = e.data;
  if (m.cmd === 'init') {
    config = Object.assign({}, m.config);
    config.pyodide = new URL(config.pyodide, self.location.href).href;   // absolute
    init().catch((err) => post('error', { text: 'startup failed: ' + err }));
    return;
  }
  if (!S) { post('error', { text: 'still loading' }); return; }
  let res = null;            // state JSON returned by the Python call, if any
  try {
    switch (m.cmd) {
      case 'run': startRun(); return;
      case 'speed': speed = m.value; return;
      case 'pause': stopRun(); res = S.pause(); break;
      case 'step': stopRun(); res = S.step(); break;
      case 'micro': stopRun(); res = S.microstep(); break;
      case 'reset': stopRun(); S.reset(); break;
      case 'monitor': stopRun(); S.monitor(); break;
      case 'nmi': S.nmi(); if (wakeOnInt) startRun(); break;
      case 'irq': S.irq(m.level ? 1 : 0); if (m.level && wakeOnInt) startRun(); break;
      case 'send': S.send(m.text); break;
      case 'breakpoints': S.set_breakpoints(m.addrs); break;
      case 'microbreaks': S.set_micro_breaks(m.addrs); break;
      case 'typelines': post('asm', { result: { ok: true, info: true }, message: S.type_lines(m.text) }); startRun(); break;
      case 'memory': S.set_memory(m.addr); break;
      case 'assemble': {
        const r = JSON.parse(S.assemble(m.source));
        let message = '';
        if (r.ok && m.run === 'monitor') { stopRun(); message = S.load_via_monitor(); }
        else if (r.ok && m.run) { stopRun(); message = S.load_and_run(); }
        const loaded = !!(r.ok && m.run && S.last_load_ok);
        post('asm', { result: r, message, loaded });
        if (loaded) startRun();            // the worker owns the run state: no stale 'stopped' state follows

        break;
      }
    }
  } catch (err) {
    post('error', { text: String(err) });
  }
  // While running, the tick loop posts states (and picks up any terminal output).
  if (!running) post('state', { state: JSON.parse(res || S.state()), running });
};

