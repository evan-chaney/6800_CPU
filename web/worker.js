// Web Worker (module): runs the Python simulator (sim/sim6800) under Pyodide.
// The first message is {cmd: 'init', config}; then {cmd, ...args}.
// Messages out: {type: 'ready'|'state'|'asm'|'error'|'progress', ...}
let config = null;

let S = null;              // Python Session proxy
let running = false;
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

function tick() {
  if (!running) return;
  const now = performance.now();
  const dt = Math.min(0.1, (now - lastTick) / 1000);
  lastTick = now;
  const budget = speed ? Math.max(1, Math.round(speed * dt)) : 1e9;
  const st = JSON.parse(S.run(budget, 40));
  if (st.status !== 'running' && st.status !== 'wai') running = false;
  post('state', { state: st, running });
  setTimeout(tick, speed ? 16 : 0);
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
      case 'run': if (!running) { running = true; lastTick = performance.now(); tick(); } return;
      case 'speed': speed = m.value; return;
      case 'pause': running = false; res = S.pause(); break;
      case 'step': running = false; res = S.step(); break;
      case 'micro': running = false; res = S.microstep(); break;
      case 'reset': running = false; S.reset(); break;
      case 'monitor': running = false; S.monitor(); break;
      case 'nmi': S.nmi(); break;
      case 'irq': S.irq(m.level ? 1 : 0); break;
      case 'send': S.send(m.text); break;
      case 'breakpoints': S.set_breakpoints(m.addrs); break;
      case 'microbreaks': S.set_micro_breaks(m.addrs); break;
      case 'typelines': post('asm', { result: { ok: true, info: true }, message: S.type_lines(m.text) }); break;
      case 'memory': S.set_memory(m.addr); break;
      case 'assemble': {
        const r = JSON.parse(S.assemble(m.source));
        let message = '';
        if (r.ok && m.run === 'monitor') { running = false; message = S.load_via_monitor(); }
        else if (r.ok && m.run) { running = false; message = S.load_and_run(); }
        post('asm', { result: r, message });
        break;
      }
    }
  } catch (err) {
    post('error', { text: String(err) });
  }
  // While running, the tick loop posts states (and picks up any terminal output).
  if (!running) post('state', { state: JSON.parse(res || S.state()), running });
};

