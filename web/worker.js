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
let owed = 0;              // microsteps the clock owes the simulator at a fixed speed
let steps = null;          // microstep count in the last state seen (null = unknown)
let lastHeavy = 0;         // when the last full state (disassembly, memory, ...) was sent
const HEAVY_MS = 250;      // while running, the heavy views are refreshed this often

function post(type, data) { self.postMessage(Object.assign({ type }, data || {})); }
function seen(st) { if (st && st.counts) steps = st.counts.microsteps; return st; }
function state(json) { post('state', { state: seen(JSON.parse(json)) }); }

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
  post('ready', { version: config.version });
  state(S.state());
}

function startRun() {
  if (running) return;
  wakeOnInt = false;
  running = true;
  lastTick = performance.now();
  owed = 0;
  post('state', { state: null, running: true });   // the Run button follows the worker, not the click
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
  // run() executes whole instructions (6-13 microsteps) and may overshoot its budget, so at a
  // fixed speed keep a running account: the clock adds to what is owed, what ran is subtracted.
  // Below about 500 microsteps/s most ticks then run nothing, which is what the speed means.
  let budget = 1e9;
  if (speed) {
    owed = Math.min(owed + speed * dt, speed * 0.1 + 16);
    if (owed < 1) { timer = setTimeout(tick, 16); return; }
    budget = Math.ceil(owed);
  }
  // the heavy views cost more than the microsteps at slow speeds, and nobody can read them at
  // fast ones: while running, they come a few times a second (or always at slow speeds)
  const heavy = (speed > 0 && speed <= 1000) || now - lastHeavy >= HEAVY_MS;
  const prevSteps = steps;
  let st;
  try {
    st = seen(JSON.parse(S.run(budget, 40, heavy)));
  } catch (err) {              // ticks come from timers, outside onmessage's try/catch
    stopRun();
    post('error', { text: String(err) });
    try { post('state', { state: seen(JSON.parse(S.state())), running: false }); }
    catch (_e) { post('state', { state: null, running: false }); }
    return;
  }
  if (st.heavy) lastHeavy = now;
  // with no earlier count to measure from, charge nothing rather than the whole total
  if (speed && prevSteps !== null) owed -= st.counts.microsteps - prevSteps;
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
      case 'stepback': stopRun(); res = S.step_back(); break;
      case 'microback': stopRun(); res = S.micro_back(); break;
      case 'runback': stopRun(); res = S.run_back(); break;
      case 'reset': stopRun(); S.reset(); break;
      case 'monitor': stopRun(); S.monitor(); break;
      case 'nmi': S.nmi(); if (wakeOnInt) startRun(); break;
      case 'irq': S.irq(m.level ? 1 : 0); if (m.level && wakeOnInt) startRun(); break;
      case 'send': S.send(m.text); break;
      case 'sendline': S.send_line(m.text); break;
      case 'breakpoints': S.set_breakpoints(m.addrs); break;
      case 'microbreaks': S.set_micro_breaks(m.pairs); break;
      case 'typelines': post('asm', { result: { ok: true, info: true }, message: S.type_lines(m.text) }); startRun(); break;
      case 'memory': S.set_memory(m.addr); break;
      case 'follow': S.set_follow(m.mode); break;
      case 'poke': if (!running) S.poke(m.addr, m.value); break;       // edits only while stopped
      case 'setreg': if (!running) S.set_reg(m.name, m.value); break;
      case 'assemble': {
        const r = JSON.parse(S.assemble(m.source));
        let message = '';
        if (r.ok && m.run === 'monitor') { stopRun(); message = S.load_via_monitor(); }
        else if (r.ok && m.run) { stopRun(); message = S.load_and_run(); }
        const loaded = !!(r.ok && m.run && S.last_load_ok);
        post('asm', { result: r, message, loaded, source: m.source });
        if (loaded) startRun();            // the worker owns the run state: no stale 'stopped' state follows

        break;
      }
    }
  } catch (err) {
    post('error', { text: String(err) });
  }
  // While running, the tick loop posts states (and picks up any terminal output).
  if (!running) post('state', { state: seen(JSON.parse(res || S.state())), running });
};

