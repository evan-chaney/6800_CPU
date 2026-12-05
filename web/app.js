// UI thread: renders the state the worker sends and forwards input to it.
'use strict';

const $ = (id) => document.getElementById(id);
const hex = (v, n) => v.toString(16).toUpperCase().padStart(n, '0');
const worker = new Worker('worker.js', { type: 'module' });
worker.postMessage({ cmd: 'init', config: self.SIM_CONFIG });
let running = false;
let examples = [];
let breakpoints = new Set();
let lastRegs = {};
let termText = '';

// ---- 7-segment display (SVG built once) ---------------------------------------------------
function buildDisplay() {
  const svg = $('display');
  const H = (y) => `14,${y} 18,${y - 4} 42,${y - 4} 46,${y} 42,${y + 4} 18,${y + 4}`;
  const V = (x, y1, y2) => `${x},${y1} ${x + 4},${y1 + 4} ${x + 4},${y2 - 4} ${x},${y2} ${x - 4},${y2 - 4} ${x - 4},${y1 + 4}`;
  const segs = { a: H(10), g: H(50), d: H(90), f: V(12, 12, 48), b: V(48, 12, 48),
                 e: V(12, 52, 88), c: V(48, 52, 88) };
  let out = '';
  for (const [digit, x0] of [['led2', 12], ['led1', 82]]) {   // high nibble on the left
    out += `<g transform="translate(${x0},5)">`;
    for (const [name, pts] of Object.entries(segs))
      out += `<polygon class="seg" id="${digit}-${name}" points="${pts}"/>`;
    out += `<circle class="seg" id="${digit}-dp" cx="56" cy="93" r="4"/></g>`;
  }
  svg.innerHTML = out;
  $('j13').innerHTML = [7, 6, 5, 4, 3, 2, 1, 0].map((b) =>
    `<div><div class="led" id="j13-${b}"></div><div class="bit">${b}</div></div>`).join('');
}

function renderDisplay(d) {
  for (const digit of ['led1', 'led2']) {
    const lit = new Set(d[digit] || []);
    for (const s of ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'dp'])
      $(`${digit}-${s}`).classList.toggle('on', lit.has(s));
  }
  for (let b = 0; b < 8; b++)
    $(`j13-${b}`).classList.toggle('on', d.latch !== null && ((d.latch >> b) & 1) === 1);
  $('disphist').textContent = d.latch === null ? 'display not written yet'
    : 'J13 $' + hex(d.latch, 2) + '   history: ' + d.history.map((v) => hex(v, 2)).join(' ');
}

// ---- terminal -------------------------------------------------------------------------------
function termAppend(items) {
  if (!items.length) return;
  for (const it of items) {
    if (typeof it === 'string') termText += `\u0000${it}\u0001`;      // bridge control byte
    else if (it === 13) continue;                                     // CR: LF follows
    else if (it === 8) termText = termText.slice(0, -1);
    else termText += String.fromCharCode(it);
  }
  if (termText.length > 20000) termText = termText.slice(-15000);
  const esc = termText.replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/\u0000(\w+)\u0001/g, '<span class="ctl">&lt;$1&gt;</span>');
  const term = $('term');
  term.innerHTML = esc + '<span class="cursor"> </span>';
  term.scrollTop = term.scrollHeight;
}

// ---- state ----------------------------------------------------------------------------------
function render(st) {
  const s = $('status');
  s.textContent = { running: 'running', wai: 'WAI (clock stopped)', fault: 'fault',
                    stopped: 'stopped' }[st.status] || st.status;
  s.className = 'pill ' + st.status;
  const c = st.counts;
  $('counts').textContent = `${c.instructions.toLocaleString()} instr · ` +
    `${c.microsteps.toLocaleString()} µsteps` +
    (running && c.rate > 0 ? ` · ${Math.round(c.rate).toLocaleString()} µsteps/s` : '');
  $('msg').textContent = st.message || '';
  $('msg').className = 'msg' + (st.status === 'fault' ? ' err' : '');
  renderDisplay(st.display);
  termAppend(st.tx);

  const r = st.regs;
  const regs = [['PC', r.pc, 4], ['A', r.a, 2], ['B', r.b, 2], ['X', r.x, 4], ['SP', r.sp, 4],
                ['CC', r.cc, 2], ['IR', r.ir, 2], ['MAR', r.mar, 4], ['TEMP', r.temp, 2],
                ['R', r.r, 2], ['299', r.q, 2], ['step', r.step, 2]];
  $('regs').innerHTML = regs.map(([n, v, w]) =>
    `<span class="n">${n}</span><span class="v${lastRegs[n] !== undefined && lastRegs[n] !== v ? ' changed' : ''}">${hex(v, w)}</span>`).join('');
  lastRegs = Object.fromEntries(regs.map(([n, v]) => [n, v]));
  $('flags').innerHTML = ['h', 'i', 'n', 'z', 'v', 'c'].map((f) =>
    `<span class="flag${st.flags[f] ? ' on' : ''}">${f.toUpperCase()}</span>`).join('');
  const L = st.lines;
  $('lines').innerHTML = [['HALT', L.halt], ['IRQ', L.irq], ['NMI pend', L.nmi_pending],
    ['INT_TAKING', L.int_taking], ['RESET_LATCH', L.reset_latch], ['RX ready', L.rx_ready]]
    .map(([n, v]) => `<span class="flag${v ? ' on' : ''}">${n}</span>`).join('');

  $('disasm').innerHTML = st.disasm.map((d) =>
    `<div class="${d.pc ? 'pc' : ''}${breakpoints.has(d.addr) ? ' bp' : ''}" data-addr="${d.addr}">` +
    `${hex(d.addr, 4)}  ${d.bytes.padEnd(9)} ${d.text.padEnd(16)} <span class="src">${escapeHtml(d.src)}</span></div>`).join('');

  const nx = st.next;
  const f = nx.fields;
  $('next').innerHTML =
    `next microstep: ROM $${hex(nx.addr, 4)} = block $${hex(nx.block, 2)} step ${nx.step}` +
    `  word ${nx.raw.match(/../g).join(' ')}` +
    `<table><tr><td class="k">bus source</td><td>${f.src || '— (pull-ups $FF)'}</td>` +
    `<td class="k">destination</td><td>${f.dst || '—'}</td><td class="k">byte</td><td>${f.byte}</td></tr>` +
    `<tr><td class="k">ALU</td><td>${f.alu}${f.inv ? ' inv' : ''}${f.cin ? ' +C' : ''} B=${f.b}</td>` +
    `<td class="k">MAR</td><td>${f.mar_ld ? '← ' + f.mar_sel : '—'}</td>` +
    `<td class="k">shifter</td><td>${f.shift}</td></tr></table>` +
    `<div class="sigs">${nx.signals.map((n) => `<span class="sig">${n}</span>`).join('')}</div>`;
  $('trace').textContent = st.trace.length ? st.trace.map((t) => t.text).join('\n')
    : 'Use Step or Microstep to see each microstep: ROM address, block.step, control word,\n' +
      'bus value in each half of the step, bus driver, registers and active signals.';

  if (st.memory) renderMemory(st.memory);
}

function renderMemory(m) {
  const lines = [];
  for (let row = 0; row < m.bytes.length; row += 16) {
    const bytes = m.bytes.slice(row, row + 16);
    const ascii = bytes.map((b) => (b >= 32 && b < 127 ? String.fromCharCode(b) : '.')).join('');
    lines.push(`${hex((m.addr + row) & 0xFFFF, 4)}  ${bytes.map((b) => hex(b, 2)).join(' ')}  ${ascii}`);
  }
  $('memdump').textContent = lines.join('\n');
}

function escapeHtml(s) { return (s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;'); }

function setRunning(r) {
  running = r;
  $('run').textContent = r ? 'Pause' : 'Run';
}

// ---- worker messages ------------------------------------------------------------------------
worker.onmessage = (e) => {
  const m = e.data;
  if (m.type === 'progress') $('loadtext').textContent = m.text;
  else if (m.type === 'ready') {
    $('loading').classList.add('hidden');
    examples = m.examples;
    $('examples').innerHTML = '<option value="">examples…</option>' +
      examples.map((x, i) => `<option value="${i}">${x.name}</option>`).join('');
    if (examples.length) $('src').value = examples[0].source;
    $('version').textContent = m.version ? `Build ${m.version}.` : '';
  } else if (m.type === 'state') {
    if (m.running !== undefined) setRunning(m.running);
    render(m.state);
  } else if (m.type === 'asm') {
    const r = m.result;
    const box = $('asmmsg');
    if (!r.ok) { box.className = 'msg err'; box.textContent = r.error; return; }
    box.className = 'msg ok';
    box.textContent = `assembled ${r.bytes} bytes: ` +
      r.ranges.map(([a, b]) => `$${hex(a, 4)}-$${hex(b, 4)}`).join(', ') +
      (r.rom ? '  (ROM program)' : `  (RAM program, start $${hex(r.start, 4)})`) +
      (m.message ? `\n${m.message}` : '');
    if (m.message) { termText = ''; worker.postMessage({ cmd: 'run' }); setRunning(true); }
  } else if (m.type === 'error') {
    $('loadtext').textContent = m.text;
    $('msg').textContent = m.text;
    $('msg').className = 'msg err';
  }
};

// ---- controls -------------------------------------------------------------------------------
const send = (cmd, extra) => worker.postMessage(Object.assign({ cmd }, extra || {}));
$('run').onclick = () => { send(running ? 'pause' : 'run'); setRunning(!running); };
$('step').onclick = () => send('step');
$('micro').onclick = () => send('micro');
$('reset').onclick = () => { termText = ''; send('reset'); };
$('monitor').onclick = () => { termText = ''; send('monitor'); };
$('nmi').onclick = () => send('nmi');
const irq = $('irq');
const irqDown = (e) => { e.preventDefault(); irq.classList.add('held'); send('irq', { level: 1 }); };
const irqUp = () => { if (irq.classList.contains('held')) { irq.classList.remove('held'); send('irq', { level: 0 }); } };
irq.addEventListener('pointerdown', irqDown);
irq.addEventListener('pointerup', irqUp);
irq.addEventListener('pointerleave', irqUp);
$('speed').onchange = (e) => send('speed', { value: Number(e.target.value) });
$('assemble').onclick = () => send('assemble', { source: $('src').value, run: false });
$('loadrun').onclick = () => send('assemble', { source: $('src').value, run: true });
$('examples').onchange = (e) => {
  if (e.target.value !== '') $('src').value = examples[Number(e.target.value)].source;
};
const sendLine = () => {
  const el = $('termline');
  send('send', { text: el.value + '\r' });
  el.value = '';
};
$('termsend').onclick = sendLine;
$('termline').onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); sendLine(); } };
$('clearterm').onclick = () => { termText = ''; termAppend([]); $('term').innerHTML = ''; };
$('disasm').onclick = (e) => {
  const div = e.target.closest('div[data-addr]');
  if (!div) return;
  const a = Number(div.dataset.addr);
  breakpoints.has(a) ? breakpoints.delete(a) : breakpoints.add(a);
  send('breakpoints', { addrs: [...breakpoints] });
};
const memGo = (v) => {
  const a = parseInt(v, 16);
  if (!Number.isNaN(a)) { $('memaddr').value = hex(a & 0xFFFF, 4); send('memory', { addr: a & 0xFFFF }); }
};
$('memgo').onclick = () => memGo($('memaddr').value);
$('memaddr').onkeydown = (e) => { if (e.key === 'Enter') memGo(e.target.value); };
document.querySelectorAll('button[data-mem]').forEach((b) => { b.onclick = () => memGo(b.dataset.mem); });

// Terminal keyboard: printable keys, Enter = CR, Backspace = BS; paste sends the text.
const term = $('term');
term.addEventListener('keydown', (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  let t = null;
  if (e.key === 'Enter') t = '\r';
  else if (e.key === 'Backspace') t = '\b';
  else if (e.key.length === 1) t = e.key;
  if (t !== null) { e.preventDefault(); send('send', { text: t }); }
});
term.addEventListener('paste', (e) => {
  e.preventDefault();
  send('send', { text: e.clipboardData.getData('text').replace(/\r?\n/g, '\r') });
});

buildDisplay();
