// UI thread: renders the state the worker sends and forwards input to it.
'use strict';

const $ = (id) => document.getElementById(id);
const hex = (v, n) => v.toString(16).toUpperCase().padStart(n, '0');
// Number format for the CPU and Datapath cards (each has its own selector): hex, dec or bin.
const fmtNum = (v, hexDigits, bits, base) => base === 'dec' ? String(v)
  : base === 'bin' ? v.toString(2).padStart(bits, '0') : hex(v, hexDigits);
const getBase = (id) => $(id).value;
// number in the chosen base; hex keeps the board's $ prefix
const numBase = (v, hexDigits, base) =>
  (base === 'hex' ? '$' : '') + fmtNum(v, hexDigits, hexDigits * 4, base);
// A datapath block's notes: strings, and {op, addr?, val} for a memory access (numbers, so the
// selector can format them).
const noteText = (items, base) => items.map((n) => (typeof n === 'string' ? n
  : n.op + (n.addr === undefined ? ' ' : ' ' + numBase(n.addr, 4, base) + '=') +
    numBase(n.val, 2, base))).join('; ');
const worker = new Worker('worker.js', { type: 'module' });
worker.postMessage({ cmd: 'init', config: self.SIM_CONFIG });
let running = false;
let examples = [];
let breakpoints = new Set();
// Tooltips for the condition code flags and the status lines (CPU panel).
const CCR_BIT = { h: 5, i: 4, n: 3, z: 2, v: 1, c: 0 };
const FLAG_TIPS = {
  h: 'H, half carry: set when an add carries out of bit 3 into bit 4. ' +
     'Only ABA, ADD and ADC change it; DAA uses it to correct BCD results.',
  i: 'I, interrupt mask: while set, IRQ is ignored (NMI, SWI and RESET are not masked). ' +
     'SEI sets it, CLI clears it; taking an interrupt sets it, RTI restores it.',
  n: 'N, negative: a copy of bit 7 of the result, so set when the result is negative ' +
     'as a signed number. 16-bit results (CPX, LDX, LDS) use bit 15.',
  z: 'Z, zero: set when the result is zero (all 8 or 16 bits). ' +
     'BEQ branches when it is set, BNE when it is clear.',
  v: 'V, overflow: set when a signed (two\'s complement) result does not fit, e.g. ' +
     '$7F + 1. BLT, BGE, BGT and BLE use it with N; BVS and BVC test it alone.',
  c: 'C, carry: set by a carry out of bit 7 on add, a borrow on subtract or compare, ' +
     'or the bit shifted out by a shift or rotate. BCS/BLO and BCC/BHS test it.',
};
const LINE_TIPS = {
  halt: 'HALT: the CPU is stopped in WAI, waiting for an interrupt.',
  irq: 'IRQ: the interrupt request line is active (from the IRQ button, a program\'s ' +
       '* SIM: stimulus or the ESP32 bridge). It is only taken while I is clear.',
  nmi_pending: 'NMI pend: an NMI edge has been latched and will be taken at the end of ' +
               'the current instruction.',
  int_taking: 'INT_TAKING: the CPU is running an interrupt entry sequence ' +
              '(pushing registers and fetching the vector).',
  reset_latch: 'RESET_LATCH: a reset is latched; the next sequence is the reset microcode, ' +
               'which loads PC from $FFFE.',
  rx_ready: 'RX ready: a received serial byte is waiting to be read from SDATA ($8000); bit 0 of SSTAT ($8001).',
};
// Written-out names for the register / block acronyms (CPU and Datapath cards).
const REG_TIPS = {
  PC: 'Program Counter: address of the next instruction byte to fetch (16 bits).',
  A: 'Accumulator A: 8-bit general register, the main arithmetic target.',
  B: 'Accumulator B: second 8-bit general register.',
  X: 'Index register X: 16-bit, used for indexed addressing (offset + X).',
  SP: 'Stack Pointer: 16-bit address of the next free stack byte.',
  CC: 'Condition Code register (CCR): flags H, I, N, Z, V, C in bits 5-0.',
  CCR: 'Condition Code Register: flags H, I, N, Z, V, C in bits 5-0.',
  IR: 'Instruction Register: the opcode byte being executed; it selects the microcode block.',
  MAR: 'Memory Address Register: drives the address bus (A15-A0).',
  TEMP: 'Temporary register (74HCT374): holds an operand for the ALU B input, through the B-operand mux.',
  R: 'Result register (74HCT574, U28): latches the ALU output when CTRL_ALU_RESULT_LD is set and drives it onto the data bus (bus source 5).',
  '299': "Shift register (74HCT299, U7): the shifter's 8-bit contents. It loads from the data bus, shifts one place per step and drives the bus (bus source 7).",
  step: 'Microcode step counter (5 bits): which microstep of the current block is next.',
  ALU: 'Arithmetic Logic Unit: adds, subtracts and does the logic operations.',
  SHIFT: 'Shifter (74HCT299, U7): loads from the data bus and shifts one place per step. The right shifts (LSR, ASR, ROR) use it; ASL and ROL run on the adder.',
  VEC: 'Vector address: puts the address of the vector, $FFF8 IRQ, $FFFA SWI, $FFFC NMI or $FFFE RESET, on the bus a byte at a time for MAR (bus source 9). The ALU adds 1 for the second vector byte.',
  MEM: 'Memory: RAM, ROM and I/O on the data bus.',
  SEQ: 'Sequencer: 5-bit microstep counter (2x 74HCT161, U56/U67). It counts through the 32 steps of the microcode block that IR selects, and goes back to step 0 when UEND ends the instruction. Lit when UEND, BR_COND, HALT_WAI or NMI_CLR is active.',
};
function flagSpan(name, on, tip, attrs) {
  const t = (tip + (on ? ' Now: set.' : ' Now: clear.')).replace(/"/g, '&quot;');
  return `<span class="flag${on ? ' on' : ''}" title="${t}"${attrs || ''}>${name}</span>`;
}

let lastRegs = {};
// microsteps per second, measured here from the counts (resampled about every 300 ms)
// A new run starts a new window (setRunning), and nothing is shown until it has a sample.
let rateAt = { t: 0, steps: 0, rate: 0, fresh: false };
function microRate(steps) {
  const now = performance.now();
  if (now - rateAt.t >= 300) {
    rateAt = { t: now, steps, fresh: true,
               rate: steps >= rateAt.steps ? (steps - rateAt.steps) / ((now - rateAt.t) / 1000) : 0 };
  }
  return rateAt.fresh ? rateAt.rate : 0;
}
let termItems = [];       // characters (strings of length 1) and {ctl: 'ENQ'} items

// ---- 7-segment display (SVG built once) ---------------------------------------------------
function buildDisplay() {
  const svg = $('display');
  const H = (y) => `14,${y} 18,${y - 4} 42,${y - 4} 46,${y} 42,${y + 4} 18,${y + 4}`;
  const V = (x, y1, y2) => `${x},${y1} ${x + 4},${y1 + 4} ${x + 4},${y2 - 4} ${x},${y2} ${x - 4},${y2 - 4} ${x - 4},${y1 + 4}`;
  const segs = { a: H(10), g: H(50), d: H(90), f: V(12, 12, 48), b: V(48, 12, 48),
                 e: V(12, 52, 88), c: V(48, 52, 88) };
  let out = '';
  for (const digit of ['led2', 'led1']) {
    out += `<g id="${digit}-grp">`;   // not "-g": that is segment g's id
    for (const [name, pts] of Object.entries(segs))
      out += `<polygon class="seg" id="${digit}-${name}" points="${pts}"/>`;
    out += `<circle class="seg" id="${digit}-dp" cx="56" cy="93" r="4"/></g>`;
  }
  svg.innerHTML = out;
  // reading order: LED2 (high nibble) on the left, LED1 (low nibble) on the right
  $('led2-grp').setAttribute('transform', 'translate(12,5)');
  $('led1-grp').setAttribute('transform', 'translate(82,5)');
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

// ---- buses ----------------------------------------------------------------------------------
function ledRow(v, bits) {
  let row = '';
  for (let b = bits - 1; b >= 0; b--)
    row += `<span class="led${v !== null && (v >> b) & 1 ? ' on' : ''}${b % 4 === 0 && b ? ' gap' : ''}" title="bit ${b}"></span>`;
  return `<span class="ledrow">${row}</span>`;
}
function renderBuses(b) {
  // The data bus is only driven during a microstep: show the last one. In its second half the
  // bus can differ (registers latched at the mid-step edge). Floating = pull-ups R6-R13 ($FF).
  const d = b.data_b !== null ? b.data_b : b.data_a;
  const dtext = d === null ? '<span class="dim">not driven: pull-ups read $FF</span>'
    : `$${hex(d, 2)} <span class="dim">from ${b.driver || '?'}` +
      (b.data_a !== null && b.data_b !== null && b.data_a !== b.data_b
        ? `, $${hex(b.data_a, 2)} in the first half` : '') + '</span>';
  $('buses').innerHTML =
    `<div class="busrow"><span class="n">address</span>${ledRow(b.address, 16)}` +
    `<span class="v" title="the address bus is the MAR register's outputs, A15-A0">$${hex(b.address, 4)}</span><span class="dim">= MAR</span></div>` +
    `<div class="busrow"><span class="n">data</span>${ledRow(d === null ? 0xFF : d, 8)}` +
    `<span class="v">${dtext}</span></div>`;
}

// ---- terminal -------------------------------------------------------------------------------
function clearTerm() {
  termItems = [];
  $('term').innerHTML = '<span class="cursor"> </span>';
}

// Terminal contents are a list of items: one-character strings and {ctl: 'ENQ'} objects for the
// bridge's control bytes. Backspace and truncation only ever remove whole items.
function termApply(list, incoming) {
  for (const it of incoming) {
    if (typeof it === 'string') list.push({ ctl: it });               // bridge control byte
    else if (it === 13) continue;                                     // CR: LF follows
    else if (it === 8) { if (list.length && typeof list[list.length - 1] === 'string') list.pop(); }
    else list.push(String.fromCharCode(it));
  }
  return list.length > 20000 ? list.slice(-15000) : list;
}

function termHtml(list) {
  return list.map((t) => typeof t !== 'string' ? `<span class="ctl">&lt;${t.ctl}&gt;</span>`
    : t === '&' ? '&amp;' : t === '<' ? '&lt;' : t).join('');
}

function termAppend(items) {
  if (!items.length) return;
  termItems = termApply(termItems, items);
  const term = $('term');
  term.innerHTML = termHtml(termItems) + '<span class="cursor"> </span>';
  term.scrollTop = term.scrollHeight;
}

// ---- state ----------------------------------------------------------------------------------
// While running, the worker sends light states (no disassembly, memory, microcode or datapath);
// those views keep what they showed. The last light state and the last heavy one are kept apart
// (never merged), so a format change redraws the card it belongs to from one consistent state.
let lastLight = null, lastHeavy = null;
function render(st) {
  lastLight = st;
  updateBack();
  showPcLine(st);
  if (st.disasm !== undefined) lastHeavy = st;
  const s = $('status');
  s.textContent = { running: 'running', wai: 'WAI (clock stopped)', fault: 'fault',
                    stopped: 'stopped' }[st.status] || st.status;
  s.className = 'pill ' + st.status;
  const c = st.counts;
  const rate = microRate(c.microsteps);        // sampled on every state, running or not
  $('counts').textContent = `${c.instructions.toLocaleString()} instr · ` +
    `${c.microsteps.toLocaleString()} µsteps` +
    (running && rate > 0 ? ` · ${Math.round(rate).toLocaleString()} µsteps/s` : '');
  $('msg').textContent = st.message || '';
  $('msg').className = 'msg' + (st.status === 'fault' ? ' err' : '');
  renderDisplay(st.display);
  renderBuses(st.buses);
  if (st.tx_reset) clearTerm();           // the board printed something else after a rewind
  termAppend(st.tx);

  renderRegs(st, false);
  $('flags').innerHTML = ['h', 'i', 'n', 'z', 'v', 'c'].map((f) => flagSpan(
    f.toUpperCase(), st.flags[f], FLAG_TIPS[f] + ' Bit ' + CCR_BIT[f] + ' of the CCR. Click to flip it while stopped.',
    ` data-flagbit="${CCR_BIT[f]}"`)).join('');
  const L = st.lines;
  $('lines').innerHTML = [['HALT', L.halt, 'halt'], ['IRQ', L.irq, 'irq'],
    ['NMI pend', L.nmi_pending, 'nmi_pending'], ['INT_TAKING', L.int_taking, 'int_taking'],
    ['RESET_LATCH', L.reset_latch, 'reset_latch'], ['RX ready', L.rx_ready, 'rx_ready']]
    .map(([n, v, k]) => flagSpan(n, v, LINE_TIPS[k])).join('');

  if (st.disasm) $('disasm').innerHTML = st.disasm.map((d) =>
    `<div class="${d.pc ? 'pc' : ''}${breakpoints.has(d.addr) ? ' bp' : ''}" data-addr="${d.addr}">` +
    `${hex(d.addr, 4)}  ${d.bytes.padEnd(9)} ${d.text.padEnd(16)} <span class="src">${escapeHtml(d.src)}</span></div>`).join('');

  if (st.next) renderMicro(st);
  if (st.memory) {
    renderMemory(st.memory, `${st.counts.microsteps}:${st.edits}`);
    if ($('memfollow').value) $('memaddr').value = hex(st.memory.addr, 4);
  }
  if (st.datapath !== undefined) renderDatapath(st.datapath);
}

// The registers; `redraw` repaints the same state (a format change) and keeps the highlight of
// the registers that changed in the last real update.
let prevRegs = {};
function renderRegs(st, redraw) {
  const r = st.regs;
  // name, value, hex digits, bits (the step counter is 5 bits: U56 + U67 Q0)
  const regs = [['PC', r.pc, 4, 16], ['A', r.a, 2, 8], ['B', r.b, 2, 8], ['X', r.x, 4, 16],
                ['SP', r.sp, 4, 16], ['CC', r.cc, 2, 8], ['IR', r.ir, 2, 8], ['MAR', r.mar, 4, 16],
                ['TEMP', r.temp, 2, 8], ['R', r.r, 2, 8], ['299', r.q, 2, 8], ['step', r.step, 2, 5]];
  const was = redraw ? prevRegs : lastRegs;
  const changed = (n, v) => was[n] !== undefined && was[n] !== v;
  const leds = $('regleds').checked;
  $('regs').className = leds ? 'regs bits' : 'regs';
  $('regs').innerHTML = regs.map(([n, v, w, bits]) => {
    const head = `<span class="n" title="${REG_TIPS[n] || ''}">${n}</span><span class="v${changed(n, v) ? ' changed' : ''}"${EDITABLE_REGS.includes(n) ? ` data-reg="${n}" data-w="${bits}"` : ''}>${fmtNum(v, w, bits, getBase('cpubase'))}</span>`;
    if (!leds) return head;
    let row = '';
    for (let b = bits - 1; b >= 0; b--)
      row += `<span class="led${(v >> b) & 1 ? ' on' : ''}${b % 4 === 0 && b ? ' gap' : ''}" title="bit ${b}"></span>`;
    return head + `<span class="ledrow">${row}</span>`;
  }).join('');
  if (!redraw) { prevRegs = lastRegs; lastRegs = Object.fromEntries(regs.map(([n, v]) => [n, v])); }
}

function renderMicro(st) {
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
}

// ---- datapath block diagram ------------------------------------------------------------------
// Blocks above the bus (top) and below it (bottom); each has a wire to the bus.
const DP_TOP = [['A', 20, 70], ['B', 95, 70], ['TEMP', 170, 70], ['ALU', 245, 110],
                ['R', 365, 70], ['SHIFT', 440, 75, "'299"], ['CCR', 525, 70], ['IR', 600, 65],
                ['VEC', 675, 65]];
const DP_BOT = [['PC', 20, 70], ['SP', 95, 70], ['X', 170, 70], ['MAR', 245, 110],
                ['MEM', 365, 175, 'MEM (RAM/ROM/IO)'], ['SEQ', 550, 190, 'sequencer']];
function renderDatapath(dp) {
  const svg = $('dpsvg');
  if (!dp) { svg.innerHTML = ''; return; }
  $('dpwhere').textContent = (dp.executed ? 'executed: ' : 'next: ') + dp.where;
  const B = dp.blocks;
  const cls = (name) => (B[name] ? B[name].state.join(' ') : '');
  const note = (name) => (B[name] ? noteText(B[name].note, getBase('dpbase')) : '');
  const fit = (s, w) => (s.length * 7.2 > w - 8 ? s.slice(0, Math.floor((w - 8) / 7.2) - 1) + '…' : s);
  const busOn = Object.values(B).some((b) => b.state.includes('drive'));
  const base = getBase('dpbase');
  const bv = (v) => (base === 'hex' ? `$${hex(v, 2)}` : fmtNum(v, 2, 8, base));
  const busVal = dp.bus_a === null ? (busOn ? '' : 'not driven ($FF pull-ups)')
    : bv(dp.bus_a) + (dp.bus_b !== null && dp.bus_b !== dp.bus_a ? ` then ${bv(dp.bus_b)}` : '');
  let out = `<rect class="bus${busOn ? ' on' : ''}" x="10" y="112" width="740" height="22" rx="4"/>` +
    `<text class="bustext" x="18" y="128">DATA BUS ${busVal}</text>`;
  const block = (name, x, w, y, label) => {
    const c = cls(name);
    const wireY = y < 100 ? [y + 64, 112] : [134, y];
    const wc = c.includes('drive') ? 'drive' : c.includes('load') ? 'load' : '';
    const midx = x + w / 2;
    let s = '';
    if (!['ALU', 'SEQ'].includes(name))
      s += `<line class="wire ${wc}" x1="${midx}" y1="${wireY[0]}" x2="${midx}" y2="${wireY[1]}"/>`;
    s += `<g class="blk ${c}"><title>${escapeHtml(REG_TIPS[name] ? REG_TIPS[name] + (note(name) ? '\n' + note(name) : '') : note(name))}</title><rect x="${x}" y="${y}" width="${w}" height="64"/>` +
      `<text class="name" x="${x + 6}" y="${y + 17}">${label || name}</text>` +
      `<text x="${x + 6}" y="${y + 36}">${escapeHtml(fit(note(name), w))}</text></g>`;
    return s;
  };
  // internal paths: TEMP -> ALU (B input), bus -> ALU (A input), ALU -> R, MAR -> MEM
  const aluOn = cls('ALU').includes('active');
  out += `<line class="wire ${aluOn ? 'load' : ''}" x1="240" y1="40" x2="245" y2="40"/>` +
    `<line class="wire ${aluOn ? 'load' : ''}" x1="300" y1="112" x2="300" y2="94"/>` +
    `<line class="wire ${cls('R').includes('load') ? 'load' : ''}" x1="355" y1="40" x2="365" y2="40"/>` +
    `<line class="wire ${cls('MEM') ? 'drive' : ''}" x1="355" y1="200" x2="365" y2="200"/>`;
  for (const [n, x, w, label] of DP_TOP) out += block(n, x, w, 30, label);
  for (const [n, x, w, label] of DP_BOT) out += block(n, x, w, 166, label);
  svg.innerHTML = out;
}

// ---- share links: the program travels in the URL (#p=deflate+base64url) ----------------------
async function packSource(text) {
  const cs = new Blob([text]).stream().pipeThrough(new CompressionStream('deflate-raw'));
  const buf = new Uint8Array(await new Response(cs).arrayBuffer());
  let bin = '';
  buf.forEach((b) => { bin += String.fromCharCode(b); });
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
const MAX_LINK_SOURCE = 256 * 1024;       // bytes of source a shared link may inflate to
const MAX_FILE_SOURCE = 256 * 1024;       // bytes of source an opened file may have
async function unpackSource(s) {
  const bin = atob(s.replace(/-/g, '+').replace(/_/g, '/'));
  const buf = Uint8Array.from(bin, (c) => c.charCodeAt(0));
  const ds = new Blob([buf]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
  const reader = ds.getReader();                 // a link must not inflate to something huge
  const parts = [];
  let total = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.length;
    if (total > MAX_LINK_SOURCE) { reader.cancel(); throw new Error('program in the link is too large'); }
    parts.push(value);
  }
  return new TextDecoder().decode(await new Blob(parts).arrayBuffer());
}

// The dump: every byte is a span (click to edit while stopped); bytes that differ from the last
// look at the same window, one step or edit earlier, are marked. `key` says when "one step
// earlier" moves on (a redraw of the same state keeps the marks).
let memKey = null, memBase = new Map(), memCur = new Map();
function renderMemory(m, key) {
  // (keyed by absolute address, so a window that moves with PC/SP keeps its marks)
  if (key !== memKey) { memBase = memCur; memCur = new Map(); memKey = key; }
  m.bytes.forEach((b, i) => memCur.set((m.addr + i) & 0xFFFF, b));
  const lines = [];
  for (let row = 0; row < m.bytes.length; row += 16) {
    const bytes = m.bytes.slice(row, row + 16);
    const ascii = bytes.map((b) => (b >= 32 && b < 127 ? String.fromCharCode(b) : '.')).join('');
    const cells = bytes.map((b, i) => {
      const a = (m.addr + row + i) & 0xFFFF;
      const ch = memBase.has(a) && memBase.get(a) !== b;
      return `<span class="mb${ch ? ' changed' : ''}" data-a="${a}">${hex(b, 2)}</span>`;
    }).join(' ');
    lines.push(`${hex((m.addr + row) & 0xFFFF, 4)}  ${cells}  ${escapeHtml(ascii)}`);
  }
  $('memdump').innerHTML = lines.join('\n');
  $('memdump').classList.toggle('live', running);       // no marks while running: they would flicker
}

function escapeHtml(s) { return (s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;'); }

// Memory, Datapath and Microcode only refresh between batches while running; at max speed
// that is too fast to follow, so flag it on those cards.
function updateLiveNotes() {
  const stale = running && $('speed').value === '0';
  document.querySelectorAll('.livenote').forEach((el) => { el.hidden = !stale; });
}
function setRunning(r) {
  if (r && !running)
    rateAt = { t: performance.now(), steps: lastLight ? lastLight.counts.microsteps : 0, rate: 0, fresh: false };
  running = r;
  $('run').textContent = r ? 'Pause' : 'Run';
  updateLiveNotes();
}

// ---- examples and shared programs: the page loads these itself, so the editor is usable while
// Pyodide is still downloading -----------------------------------------------------------------
// Every control that sends the worker a command is off until the worker says it is ready; the
// editor, the example menu, Share and the format selectors work from the start. send() also drops
// commands before then, for the events a disabled control does not stop (keys typed in the
// terminal, clicks on disassembly lines).
// Add the id of any new control that calls send() to this list.
const NEEDS_SIM = ['memfollow', 'run', 'step', 'micro', 'reset', 'monitor', 'assemble', 'loadrun', 'loadmon',
                   'typelines', 'termsend', 'termline', 'nmi', 'irq', 'speed', 'memaddr', 'memgo',
                   'mbblock', 'mbstep', 'mbadd', 'mbclear'];
let simReady = false;
function setReady(ok) {
  simReady = ok;
  NEEDS_SIM.forEach((id) => { $(id).disabled = !ok; });
  document.querySelectorAll('button[data-mem]').forEach((b) => { b.disabled = !ok; });
  updateBack();
}
// The back buttons need the simulator and an earlier state to go to (the history the simulator
// keeps: every instruction start, and snapshots to replay from). Back to breakpoint also needs
// a breakpoint set.
function updateBack() {
  const h = lastLight && lastLight.history;
  const can = simReady && !!h && h.can_back;
  $('stepback').disabled = !can;
  $('microback').disabled = !can;
  $('runback').disabled = !can || breakpoints.size === 0;
  $('histinfo').textContent = h && h.can_back
    ? `${h.depth.toLocaleString()} instructions of history` : '';
}
setReady(false);
(async () => {
  try {
    examples = await (await fetch('examples.json')).json();
  } catch (e) { examples = []; }
  $('examples').innerHTML = '<option value="">examples…</option>' +
    examples.map((x, i) => `<option value="${i}">${x.name}</option>`).join('');
  if (location.hash.startsWith('#p=')) {
    try {
      setSource(await unpackSource(location.hash.slice(3)));
      $('asmmsg').className = 'msg ok';
      $('asmmsg').textContent = 'program from the link: press Load & run';
    } catch (e) { $('asmmsg').textContent = 'could not read the program in the link'; }
  } else if (examples.length && !$('src').value) setSource(examples[0].source);
})();

// ---- source-level view: the editor line for the current PC, and the line the assembler
// rejected. The bars are positioned from the textarea's scroll, with a fixed 18 px line height. ---
const SRC_LINE_PX = 18, SRC_PAD_PX = 8;
let assembledSource = null;       // the editor text the worker's program was assembled from
let pcLine = null, errLine = null;
function placeBar(id, line) {
  const bar = $(id);
  const y = SRC_PAD_PX + (line - 1) * SRC_LINE_PX - $('src').scrollTop;
  bar.hidden = line == null || y < -SRC_LINE_PX || y > $('src').clientHeight;
  bar.style.top = y + 'px';
}
function placeBars() { placeBar('hl-pc', pcLine); placeBar('hl-err', errLine); }
function showPcLine(st) {
  // only while stopped, and only if the editor still holds what was assembled
  const ok = st.status !== 'running' && st.src_line && $('src').value === assembledSource;
  const line = ok ? st.src_line : null;
  if (line !== pcLine && line) {            // scroll the line into view when the PC moves
    const t = $('src'), top = (line - 1) * SRC_LINE_PX, h = t.clientHeight;
    if (top < t.scrollTop || top + SRC_LINE_PX + SRC_PAD_PX * 2 > t.scrollTop + h) {
      t.scrollTop = Math.max(0, top - h / 3);
    }
  }
  pcLine = line;
  placeBars();
}
// Text put into the editor from code (an example, a link) fires no input event: drop the marks.
function setSource(text) {
  $('src').value = text;
  pcLine = errLine = null;
  placeBars();
}
$('src').addEventListener('scroll', placeBars);
$('src').addEventListener('input', () => {
  if ($('src').value !== assembledSource) pcLine = null;
  errLine = null;                           // the error mark is for the text that failed
  placeBars();
});
new ResizeObserver(placeBars).observe($('src'));

// ---- worker messages ------------------------------------------------------------------------
worker.onmessage = (e) => {
  const m = e.data;
  if (m.type === 'progress') $('loadtext').textContent = m.text;
  else if (m.type === 'ready') {
    $('loading').classList.add('hidden');
    setReady(true);
    $('version').textContent = m.version ? `Build ${m.version}.` : '';
  } else if (m.type === 'state') {
    if (m.running !== undefined) setRunning(m.running);
    if (m.state) render(m.state);        // null after a fault that also broke state()
  } else if (m.type === 'asm') {
    const r = m.result;
    const box = $('asmmsg');
    if (r.info) { $('msg').className = 'msg'; $('msg').textContent = m.message; return; }
    if (!r.ok) {
      box.className = 'msg err'; box.textContent = r.error;
      errLine = r.error_line || null; pcLine = null; placeBars();
      if (errLine) { const t = $('src'), top = (errLine - 1) * SRC_LINE_PX;
        if (top < t.scrollTop || top > t.scrollTop + t.clientHeight - 2 * SRC_LINE_PX) t.scrollTop = Math.max(0, top - t.clientHeight / 3); placeBars(); }
      return;
    }
    assembledSource = m.source; errLine = null; placeBars();
    box.className = 'msg ok';
    box.textContent = `assembled ${r.bytes} bytes: ` +
      r.ranges.map(([a, b]) => `$${hex(a, 4)}-$${hex(b, 4)}`).join(', ') +
      (r.rom ? '  (ROM program)' : `  (RAM program, start $${hex(r.start, 4)})`) +
      (m.message ? `\n${m.message}` : '');
    if (m.loaded) { clearTerm(); setRunning(true); }       // the worker starts the run
  } else if (m.type === 'error') {
    $('loadtext').textContent = m.text + (simReady ? '' : ' Reload the page to try again.');
    $('msg').textContent = m.text;
    $('msg').className = 'msg err';
  }
};

// ---- controls -------------------------------------------------------------------------------
const send = (cmd, extra) => {
  if (!simReady) return false;
  worker.postMessage(Object.assign({ cmd }, extra || {}));
  return true;
};
$('run').onclick = () => send(running ? 'pause' : 'run');
$('step').onclick = () => send('step');
$('micro').onclick = () => send('micro');
$('stepback').onclick = () => send('stepback');
$('microback').onclick = () => send('microback');
$('runback').onclick = () => send('runback');
$('reset').onclick = () => { clearTerm(); send('reset'); };
$('monitor').onclick = () => { clearTerm(); send('monitor'); };
$('nmi').onclick = () => send('nmi');
const irq = $('irq');
const irqDown = (e) => { e.preventDefault(); irq.classList.add('held'); send('irq', { level: 1 }); };
const irqUp = () => { if (irq.classList.contains('held')) { irq.classList.remove('held'); send('irq', { level: 0 }); } };
irq.addEventListener('pointerdown', irqDown);
irq.addEventListener('pointerup', irqUp);
irq.addEventListener('pointerleave', irqUp);
irq.addEventListener('pointercancel', irqUp);     // a touch the browser took over (scroll, dialog)
window.addEventListener('blur', irqUp);
$('speed').onchange = (e) => { send('speed', { value: Number(e.target.value) }); updateLiveNotes(); };
for (const id of ['cpubase', 'dpbase']) {
  $(id).value = localStorage.getItem(id) || 'hex';
  $(id).onchange = (e) => {
    localStorage.setItem(id, e.target.value);
    if (id === 'cpubase' && lastLight) renderRegs(lastLight, true);
    if (id === 'dpbase' && lastHeavy) renderDatapath(lastHeavy.datapath);
  };
}
$('assemble').onclick = () => send('assemble', { source: $('src').value, run: false });
$('loadrun').onclick = () => send('assemble', { source: $('src').value, run: true });
$('loadmon').onclick = () => send('assemble', { source: $('src').value, run: 'monitor' });
$('share').onclick = async () => {
  const url = location.href.split('#')[0] + '#p=' + await packSource($('src').value);
  history.replaceState(null, '', url);
  let ok = false;
  try { await navigator.clipboard.writeText(url); ok = true; } catch (e) { /* not allowed */ }
  $('asmmsg').className = 'msg ok';
  $('asmmsg').textContent = ok ? 'link copied to the clipboard' : 'link is in the address bar';
};
$('regleds').checked = localStorage.getItem('regleds') === '1';
$('regleds').onchange = (e) => {
  localStorage.setItem('regleds', e.target.checked ? '1' : '0');
  if (lastLight) renderRegs(lastLight, true);
};
$('typelines').onclick = () => {
  send('typelines', { text: $('script').value });      // the worker starts the run
};
let microBreaks = [];
const showMicroBreaks = () => {
  $('mblist').textContent = microBreaks.map(([b, st]) => `$${hex(b, 2)}.${st}`).join(' ');
  send('microbreaks', { pairs: microBreaks });
};
$('mbadd').onclick = () => {
  if (!simReady) return;
  const blkText = $('mbblock').value.trim(), stText = ($('mbstep').value.trim() || '0');
  if (!/^[0-9a-f]{1,2}$/i.test(blkText) || !/^\d{1,2}$/.test(stText)) return;   // block hex, step 0-31
  const blk = parseInt(blkText, 16), st = parseInt(stText, 10);
  if (st > 31) return;
  if (!microBreaks.some(([b, s2]) => b === blk && s2 === st)) microBreaks.push([blk, st]);
  showMicroBreaks();
};
$('mbclear').onclick = () => { if (simReady) { microBreaks = []; showMicroBreaks(); } };
// Open a text file from the user's computer into the editor: the Open button, or a drop on the
// editor. Oversized or binary files are refused and the editor is left as it was.
async function openSourceFile(file) {
  const box = $('asmmsg');
  const refuse = (why) => { box.className = 'msg err'; box.textContent = `${file.name}: ${why}`; };
  if (file.size > MAX_FILE_SOURCE) return refuse(`too large (${Math.ceil(file.size / 1024)} KB, the limit is ${MAX_FILE_SOURCE / 1024} KB)`);
  let bytes;
  try { bytes = await file.arrayBuffer(); }
  catch (e) { return refuse('could not read the file'); }
  let text;
  try { text = new TextDecoder('utf-8', { fatal: true }).decode(bytes); }
  catch (e) { return refuse('not a text file'); }
  if (text.includes('\0')) return refuse('not a text file');
  // Typed into the editor as one edit, so Ctrl+Z brings the old program back (assigning .value
  // would leave nothing to undo); fall back to assigning if the browser refuses.
  const src = $('src');
  src.focus(); src.select();
  if (!document.execCommand('insertText', false, text) || src.value !== text) src.value = text;
  $('examples').value = '';              // so the same example can be picked again
  box.className = 'msg ok';
  box.textContent = `opened ${file.name} (${text.split('\n').length} lines)`;
}
$('openfile').onclick = () => $('filein').click();
$('filein').onchange = (e) => {
  const f = e.target.files[0];
  e.target.value = '';                    // so choosing the same file again fires again
  if (f) openSourceFile(f);
};
$('src').addEventListener('dragover', (e) => {
  if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) e.preventDefault();
});
$('src').addEventListener('drop', (e) => {
  const f = e.dataTransfer && e.dataTransfer.files[0];
  if (!f) return;                          // dropped text: the textarea's own behaviour
  e.preventDefault();
  openSourceFile(f);
});
$('examples').onchange = (e) => {
  if (e.target.value !== '') setSource(examples[Number(e.target.value)].source);
};
const sendLine = () => {
  const el = $('termline');
  if (send('sendline', { text: el.value })) el.value = '';
};
$('termsend').onclick = sendLine;
$('termline').onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); sendLine(); } };
$('clearterm').onclick = clearTerm;
$('disasm').onclick = (e) => {
  const div = e.target.closest('div[data-addr]');
  if (!div || !simReady) return;
  const a = Number(div.dataset.addr);
  breakpoints.has(a) ? breakpoints.delete(a) : breakpoints.add(a);
  updateBack();
  send('breakpoints', { addrs: [...breakpoints] });
};
const memGo = (v) => {
  const a = parseInt(v, 16);
  if (simReady && !Number.isNaN(a)) { $('memfollow').value = ''; $('memaddr').value = hex(a & 0xFFFF, 4); send('memory', { addr: a & 0xFFFF }); }
};
$('memfollow').onchange = (e) => send('follow', { mode: e.target.value });
$('memgo').onclick = () => memGo($('memaddr').value);
$('memaddr').onkeydown = (e) => { if (e.key === 'Enter') memGo(e.target.value); };
document.querySelectorAll('button[data-mem]').forEach((b) => { b.onclick = () => memGo(b.dataset.mem); });

// ---- editing: a memory byte, a register, a flag. Only while the board is stopped; the worker
// refuses too. Values: $hex or 0xhex, %bin or 0bbin, otherwise in the base the box is showing. ---
const EDITABLE_REGS = ['PC', 'A', 'B', 'X', 'SP', 'CC'];
function parseNum(text, base) {
  const t = text.trim().toLowerCase();
  let n = NaN;
  if (/^(\$|0x)[0-9a-f]+$/.test(t)) n = parseInt(t.replace(/^\$|^0x/, ''), 16);
  else if (/^(%|0b)[01]+$/.test(t)) n = parseInt(t.replace(/^%|^0b/, ''), 2);
  else if (base === 'hex' && /^[0-9a-f]+$/.test(t)) n = parseInt(t, 16);
  else if (base === 'bin' && /^[01]+$/.test(t)) n = parseInt(t, 2);
  else if (base === 'dec' && /^\d+$/.test(t)) n = parseInt(t, 10);
  return Number.isNaN(n) ? null : n;
}
function canEdit() {
  if (!simReady) return false;
  if (running) { $('msg').className = 'msg'; $('msg').textContent = 'pause the board to edit'; return false; }
  return true;
}
// Replace `el`'s text with a small input; Enter hands the number to `done` (if it parses and is
// below `limit`), Esc or leaving puts the old text back. Only this element is touched, so a click
// that moved the focus to another editable cell still reaches it.
function editInline(el, text, base, limit, done) {
  const input = document.createElement('input');
  input.value = text; input.style.width = Math.max(2, text.length) + 'ch'; input.className = 'inline-edit';
  el.textContent = ''; el.appendChild(input);
  input.focus(); input.select();
  let over = false;
  const finish = (commit) => {
    if (over) return; over = true;
    const n = commit ? parseNum(input.value, base) : null;
    if (commit && (n === null || n >= limit)) {
      $('msg').className = 'msg err';
      $('msg').textContent = n === null ? `not a number: ${input.value}`
        : `${input.value} does not fit (the limit is ${limit - 1} / $${(limit - 1).toString(16).toUpperCase()})`;
    }
    el.textContent = text;
    if (n !== null && n < limit) done(n);
  };
  input.onkeydown = (e) => { if (e.key === 'Enter') finish(true); else if (e.key === 'Escape') finish(false); };
  input.onblur = () => finish(false);
}
$('memdump').addEventListener('click', (e) => {
  const el = e.target.closest('.mb');
  if (!el || el.querySelector('input') || !canEdit()) return;
  const addr = Number(el.dataset.a);
  editInline(el, el.textContent, 'hex', 256, (n) => send('poke', { addr, value: n }));
});
$('regs').addEventListener('click', (e) => {
  const el = e.target.closest('.v[data-reg]');
  if (!el || el.querySelector('input') || !canEdit()) return;
  const name = el.dataset.reg, base = getBase('cpubase');
  editInline(el, el.textContent, base, 2 ** Number(el.dataset.w), (n) => send('setreg', { name, value: n }));
});
$('flags').addEventListener('click', (e) => {
  const el = e.target.closest('[data-flagbit]');
  if (!el || !canEdit() || !lastLight) return;
  send('setreg', { name: 'cc', value: lastLight.regs.cc ^ (1 << Number(el.dataset.flagbit)) });
});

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
