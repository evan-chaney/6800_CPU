// Unit tests for the pure parts of the web page that need no browser:
//   node web/term_test.js
// - the terminal item list (backspace and truncation never split a control token)
// - the worker's run loop (one tick chain; WAI stops it; NMI/IRQ restart it)
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

// ---- terminal ----
const app = fs.readFileSync(path.join(__dirname, 'app.js'), 'utf8');
const fn = (name) => app.match(new RegExp(`function ${name}\\([\\s\\S]*?\\n}\\n`))[0];
const T = new Function(`${fn('termApply')}\n${fn('termHtml')}\nreturn { termApply, termHtml };`)();

let list = T.termApply([], [72, 'ENQ', 8, 105]);          // H, <ENQ>, BS, i
assert.strictEqual(T.termHtml(list), 'H<span class="ctl">&lt;ENQ&gt;</span>i',
  'backspace right after a control token must not eat or split it');
list = T.termApply([], [60, 38, 13, 10]);
assert.strictEqual(T.termHtml(list), '&lt;&amp;\n');
const big = T.termApply([], Array.from({ length: 20001 }, (_, i) => (i % 7 === 0 ? 'ACK' : 65)));
assert.ok(big.length === 15000 && big.every((t) => typeof t === 'string' || typeof t.ctl === 'string'));
assert.ok(!T.termHtml(big).includes('\u0000') && !T.termHtml(big).includes('\u0001'));

// ---- worker run loop ----
function worker(runResults) {
  const timers = new Map(); let nextId = 1;
  const posted = []; const calls = { run: 0, refuse: false };
  let status = runResults;
  const S = {
    run: () => { calls.run++; return JSON.stringify({ status: typeof status === 'function' ? status() : status }); },
    pause: () => JSON.stringify({ status: 'stopped' }), state: () => JSON.stringify({ status: 'stopped' }),
    nmi: () => null, irq: () => null, step: () => '{}', reset: () => null,
    last_load_ok: false, state: () => JSON.stringify({ status: 'stopped' }),
    assemble: () => JSON.stringify({ ok: true }),
    load_via_monitor: () => { S.last_load_ok = calls.refuse ? false : true; return calls.refuse ? 'only RAM programs' : 'monitor: L'; },
  };
  const ctx = {
    self: { postMessage: (m) => posted.push(m), location: { href: 'http://x/' } },
    performance: { now: () => 0 }, URL, JSON, Math, String, Object, console,
    setTimeout: (f) => { const id = nextId++; timers.set(id, f); return id; },
    clearTimeout: (id) => timers.delete(id),
    fetch: () => { throw new Error('no fetch'); },
  };
  vm.createContext(ctx);
  const src = fs.readFileSync(path.join(__dirname, 'worker.js'), 'utf8')
    .replace('let S = null;', 'let S = globalThis.__S;');
  ctx.__S = S;
  vm.runInContext(src, ctx);
  const send = (cmd, extra) => ctx.self.onmessage({ data: Object.assign({ cmd }, extra) });
  const fire = () => { const [id, f] = [...timers][0]; timers.delete(id); f(); };
  return { send, timers, posted, calls, fire, setStatus: (s) => { status = s; } };
}

// Pause then Run before the old timer fires: still exactly one pending timer.
let w = worker('running');
w.send('run'); assert.strictEqual(w.timers.size, 1);
w.send('pause'); assert.strictEqual(w.timers.size, 0, 'pause cancels the pending tick');
w.send('run'); assert.strictEqual(w.timers.size, 1, 'one chain after pause + run');
w.fire(); assert.strictEqual(w.timers.size, 1);

// WAI: the loop stops (no busy loop); an NMI restarts it.
w = worker('wai');
w.send('run');
assert.strictEqual(w.timers.size, 0, 'WAI must not reschedule');
const before = w.calls.run;
w.setStatus('running');
w.send('nmi');
assert.strictEqual(w.timers.size, 1, 'NMI after WAI restarts the run');
assert.ok(w.calls.run > before);

// "Load via monitor" refused (ROM program): the page is told nothing was loaded
w = worker('stopped');
w.calls.refuse = true;
w.send('assemble', { source: '', run: 'monitor' });
let asm = w.posted.filter((m) => m.type === 'asm').pop();
assert.strictEqual(asm.loaded, false); assert.ok(asm.message.includes('only RAM'));
w.calls.refuse = false;
w.send('assemble', { source: '', run: 'monitor' });
asm = w.posted.filter((m) => m.type === 'asm').pop();
assert.strictEqual(asm.loaded, true);

// a loaded program is started by the worker itself (no stale 'stopped' state follows)
w = worker('running');
w.send('assemble', { source: '', run: 'monitor' });
assert.strictEqual(w.timers.size, 1, 'worker starts the run after a successful load');
assert.ok(!w.posted.some((m) => m.type === 'state' && m.running === false));

// an exception inside a timer-driven tick is reported and stops the run
w = worker('running');
w.send('run');
w.setStatus(() => { throw new Error('boom'); });
w.fire();
assert.strictEqual(w.timers.size, 0, 'no further tick after an error');
assert.ok(w.posted.some((m) => m.type === 'error' && /boom/.test(m.text)));
assert.ok(w.posted.some((m) => m.type === 'state' && m.running === false));
w.setStatus('running');
w.send('run');
assert.strictEqual(w.timers.size, 1, 'Run works again after the error');
console.log('term_test: ok');
