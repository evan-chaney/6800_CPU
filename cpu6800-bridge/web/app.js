'use strict';
// ---------- terminal ----------
const term = new Terminal({ cursorBlink: true, fontSize: 14, convertEol: false,
  theme: { background: '#0f1114' }, scrollback: 5000 });
const fit = new FitAddon.FitAddon();
term.loadAddon(fit);
term.open(document.getElementById('term'));
fit.fit();
addEventListener('resize', () => fit.fit());

const $ = id => document.getElementById(id);
const hex = (v, n) => '$' + v.toString(16).toUpperCase().padStart(n, '0');
let ws, isOwner = false, irqHeld = false, state = {};

function connect() {
  ws = new WebSocket(`ws://${location.host}/ws`);
  ws.binaryType = 'arraybuffer';
  ws.onopen = () => { setPill('ws', 'connected', 'ok'); ws.send('{"cmd":"hello"}'); };
  ws.onclose = () => { setPill('ws', 'disconnected', 'bad'); setTimeout(connect, 1500); };
  ws.onmessage = ev => {
    if (typeof ev.data !== 'string') { term.write(new Uint8Array(ev.data)); return; }
    const m = JSON.parse(ev.data);
    if (m.t === 'state') { state = m; renderDash(); }
    else if (m.t === 'link') renderLink(m);
    else if (m.t === 'load') renderLoad(m);
    else if (m.t === 'hello') { setOwner(m.owner); $('net').textContent = m.net; }
    else if (m.t === 'owner_changed') ws.send('{"cmd":"hello"}');
  };
}
function setPill(id, text, cls) { const e = $(id); e.textContent = text; e.className = 'pill ' + (cls || ''); }
function setOwner(o) {
  isOwner = o;
  setPill('owner', o ? 'typing' : 'viewing', o ? 'ok' : '');
  $('take').classList.toggle('hidden', o);
}
term.onData(d => { if (isOwner && ws.readyState === 1) ws.send(new TextEncoder().encode(d)); });
$('take').onclick = () => ws.send('{"cmd":"take"}');
$('brk').onclick = () => ws.send('{"cmd":"break"}');
$('irq').onclick = () => {
  irqHeld = !irqHeld;
  ws.send(JSON.stringify({ cmd: 'irq', on: irqHeld }));
};

// ---------- upload ----------
$('file').onchange = async e => {
  const f = e.target.files[0]; e.target.value = '';
  if (!f) return;
  $('loadmsg').textContent = 'starting ' + f.name;
  const r = await fetch('/upload?run=' + ($('autorun').checked ? 1 : 0), { method: 'POST', body: await f.text() });
  if (!r.ok) $('loadmsg').textContent = 'not started: ' + await r.text();
};
$('abort').onclick = () => ws.send('{"cmd":"abort"}');
function renderLoad(m) {
  const busy = m.kind === 'progress' || m.kind === 'retry';
  $('prog').classList.toggle('hidden', !busy);
  $('abort').classList.toggle('hidden', !busy);
  $('prog').max = m.of; $('prog').value = m.line;
  $('loadmsg').textContent =
    m.kind === 'progress' ? `${m.line} / ${m.of} records` + (m.retries ? `, ${m.retries} retried` : '') :
    m.kind === 'retry'    ? `record ${m.line + 1} rejected, resending` :
    m.kind === 'done'     ? `${m.msg}: ${m.of} records, start ${hex(m.start, 4)}` :
                            `failed: ${m.msg}`;
}

// ---------- LEDs ----------
function ledRow(bits, names, value, groupSize, fixedMask = 0) {
  const wrap = document.createElement('div'); wrap.className = 'leds';
  let grp;
  for (let i = bits - 1; i >= 0; i--) {
    if (!grp || (groupSize && (i + 1) % groupSize === 0)) { grp = document.createElement('div'); grp.className = 'grp'; wrap.append(grp); }
    const b = document.createElement('div'); b.className = 'bit';
    const on = (value >> i) & 1;
    b.innerHTML = `<div class="led ${on ? 'on' : ''} ${(fixedMask >> i) & 1 ? 'fixed' : ''}"></div><small>${names ? names[bits - 1 - i] : i}</small>`;
    grp.append(b);
  }
  return wrap;
}
function row(label, ledsEl, valueHtml) {
  const r = document.createElement('div'); r.className = 'row';
  r.innerHTML = `<div class="label">${label}</div>`;
  const right = document.createElement('div');
  right.append(ledsEl);
  if (valueHtml) { const v = document.createElement('div'); v.className = 'val'; v.innerHTML = valueHtml; right.append(v); }
  r.append(right);
  return r;
}
const has = role => (state.present >> role) & 1;
const ascii = v => (v >= 32 && v < 127) ? `'${String.fromCharCode(v)}'` : '';
const signed = v => (v & 0x80 ? v - 256 : v);

function renderDash() {
  const d = $('dash'); d.textContent = '';
  if (!state.present) { d.innerHTML = '<div class="note">No expanders answering on I²C.</div>'; return; }
  if (has(1)) d.append(row('Address', ledRow(16, null, state.addr, 4),
      `<b>${hex(state.addr, 4)}</b><span>${state.addr}</span>`));
  if (has(0)) {
    d.append(row('Data', ledRow(8, null, state.data, 4),
      `<b>${hex(state.data, 2)}</b><span>${state.data}</span><span>${signed(state.data)}</span><span>${ascii(state.data)}</span>`));
    d.append(row('CCR', ledRow(8, ['1', '1', 'H', 'I', 'N', 'Z', 'V', 'C'], state.ccr, 0, 0xC0),
      `<b>${hex(state.ccr, 2)}</b>`));
  }
  if (has(2)) {
    const blk = state.int_taking ? 0x02 : state.ir;
    const u = UCODE[blk.toString(16).toUpperCase().padStart(2, '0')];
    const name = state.reset_latch ? 'RESET' : u ? `${u.n} ${u.m}` : '?';
    const desc = u && u.s[state.step] ? u.s[state.step] : '(idle step)';
    const total = u ? u.s.length : '?';
    const st = document.createElement('div'); st.className = 'leds';
    st.append(ledRow(3, ['INT', 'RST', 'HALT'],
      (state.int_taking << 2) | (state.reset_latch << 1) | state.halt));
    d.append(row('IR', ledRow(8, null, state.ir, 4),
      `<b>${hex(state.ir, 2)}</b><span>${name}</span>`));
    d.append(row('Step', ledRow(5, null, state.step, 0),
      `<span class="step">step ${state.step} of ${total}: ${desc}</span>`));
    d.append(row('Status', st));
  }
  const regs = [];
  if (has(3)) regs.push(['A', state.a, 2], ['B', state.b, 2]);
  if (has(4)) regs.push(['X', state.x, 4]);
  if (has(5)) regs.push(['SP', state.sp, 4]);
  if (has(6)) regs.push(['PC', state.pc, 4]);
  if (has(7)) regs.push(['TEMP', state.temp, 2], ['R', state.r, 2]);
  if (regs.length) {
    const g = document.createElement('div'); g.className = 'regs';
    for (const [n, v, w] of regs) g.insertAdjacentHTML('beforeend',
      `<div class="reg"><div class="n">${n}</div><div class="v">${hex(v, w)}</div></div>`);
    d.append(row('Registers', g));
  }
  $('irq').classList.toggle('active', !!state.irq);
  irqHeld = !!state.irq;
}

function renderLink(m) {
  const l = $('link'); l.textContent = '';
  l.append(ledRow(4, ['RX', 'TX', 'STALL', 'LOAD'],
    (m.rx_ready << 3) | ((m.tx_empty ? 0 : 1) << 2) | (m.stalled << 1) | m.locked, 0));
  const t = document.createElement('span'); t.className = 'note';
  t.style.marginLeft = '8px';
  t.textContent = m.stalled ? 'CPU is not reading (step mode, halted or crashed?)'
                            : `${m.to_cpu} bytes to CPU, ${m.from_cpu} from CPU`;
  l.append(t);
}

// ---------- OTA ----------
$('ota').onchange = async e => {
  const f = e.target.files[0]; e.target.value = '';
  if (!f || !confirm(`Flash ${f.name} to the bridge and restart it?`)) return;
  $('otamsg').textContent = 'uploading...';
  const r = await fetch('/ota', { method: 'POST', body: f });
  $('otamsg').textContent = await r.text();
};

connect();
