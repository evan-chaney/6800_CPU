// Browser smoke test for the built site (web/dist), with Playwright and Chromium.
//
//   python3 web/build.py [--local-pyodide DIR]
//   node web/ui_test.js
//
// Serves web/dist on a free port, then checks: the page comes up at the monitor prompt; each
// of the 16 digit values lights exactly the hex-font segments in both digits (the display
// shows $00, $11, ... $FF, each written by a small ROM program); the one-light-per-bit register
// view shows A's bits; the flags have tooltips; no page errors. Exit code 0 = pass.
'use strict';
const http = require('http');
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const DIST = path.join(__dirname, 'dist');
const FONT = ['abcdef', 'bc', 'abdeg', 'abcdg', 'bcfg', 'acdfg', 'acdefg', 'abc', 'abcdefg',
              'abcdfg', 'abcefg', 'cdefg', 'adef', 'bcdeg', 'adefg', 'aefg'];
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript',
                '.css': 'text/css', '.json': 'application/json', '.wasm': 'application/wasm',
                '.zip': 'application/zip' };

function serve() {
  const server = http.createServer((req, res) => {
    const rel = decodeURIComponent(req.url.split('?')[0].split('#')[0]);
    const file = path.join(DIST, rel.endsWith('/') ? rel + 'index.html' : rel);
    if (!file.startsWith(DIST) || !fs.existsSync(file)) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { 'Content-Type': TYPES[path.extname(file)] || 'application/octet-stream' });
    fs.createReadStream(file).pipe(res);
  });
  return new Promise((resolve) => server.listen(0, () => resolve(server)));
}

(async () => {
  const fail = [];
  const server = await serve();
  const url = `http://localhost:${server.address().port}/`;
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  // Hold sim.zip back so the loading window is as long as the test needs, and count what the page
  // posts to the worker meanwhile (anything but the init message is a command that got through).
  let release;
  const held = new Promise((r) => { release = r; });
  await page.route('**/sim.zip', async (route) => { await held; await route.continue(); });
  await page.addInitScript(() => {
    window.__posts = [];
    const post = Worker.prototype.postMessage;
    Worker.prototype.postMessage = function (m, ...rest) {
      if (m && m.cmd && m.cmd !== 'init') window.__posts.push(m.cmd);
      return post.call(this, m, ...rest);
    };
  });
  await page.goto(url);
  // While Pyodide loads (issue: controls that send worker commands were live): every one is
  // disabled, the ones a disabled control doesn't stop are dropped, and nothing errors.
  const SIM_CONTROLS = ['run', 'step', 'micro', 'reset', 'monitor', 'assemble', 'loadrun', 'loadmon',
    'typelines', 'termsend', 'termline', 'nmi', 'irq', 'speed', 'memaddr', 'memgo', 'mbblock',
    'mbstep', 'mbadd', 'mbclear'];
  {
    const on = await page.$$eval(SIM_CONTROLS.map((i) => '#' + i).join(','), (els) =>
      els.filter((e) => !e.disabled).map((e) => e.id));
    const memOn = await page.$$eval('button[data-mem]', (els) => els.filter((e) => !e.disabled).length);
    if (on.length || memOn) fail.push(`enabled while loading: ${on.join(' ')} ${memOn} mem buttons`);
    await page.evaluate(() => {         // events a disabled control does not stop
      const t = document.getElementById('termline');
      t.value = 'x';
      t.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
      document.getElementById('term').dispatchEvent(new KeyboardEvent('keydown', { key: 'a', bubbles: true }));
      document.getElementById('nmi').click();
      document.getElementById('memgo').click();
    });
    await page.waitForTimeout(300);
    const msg = await page.textContent('#msg');
    if (msg.trim()) fail.push(`message while loading: ${msg}`);
    const posts = await page.evaluate(() => window.__posts);
    if (posts.length) fail.push(`commands reached the worker while loading: ${posts.join(' ')}`);
    if ((await page.inputValue('#termline')) !== 'x') fail.push('typed line lost while loading');
    release();
  }
  await page.waitForSelector('#loading.hidden', { state: 'attached', timeout: 180000 });
  await page.waitForTimeout(300);
  const stillOff = await page.$$eval(SIM_CONTROLS.map((i) => '#' + i).join(','), (els) =>
    els.filter((e) => e.disabled).map((e) => e.id));
  if (stillOff.length) fail.push(`disabled after ready: ${stillOff.join(' ')}`);
  if (!(await page.textContent('#term')).includes('MONITOR')) fail.push('no monitor banner');

  // for each value: a ROM program that writes $vv to the display and stops (BRA *)
  for (let v = 0; v < 16; v++) {
    const vv = (v * 0x11).toString(16).toUpperCase().padStart(2, '0');
    await page.fill('#src', `        ORG $E000\nSTART   LDAA #$${vv}\n        STAA $8002\n` +
                            '        BRA *\n        ORG $FFFE\n        FDB START\n');
    await page.click('#loadrun');
    await page.waitForFunction((want) => document.getElementById('disphist').textContent
      .startsWith(want), `J13 $${vv}`, { timeout: 10000 }).catch(() => fail.push(`value ${vv} never shown`));
    for (const digit of ['led1', 'led2']) {
      const lit = await page.$$eval(`#display .seg.on[id^="${digit}-"]`, (els) => els.map((e) => e.id.split('-')[1]));
      const got = lit.sort().join('');
      if (got !== FONT[v]) fail.push(`${digit} value ${vv}: lit ${got}, want ${FONT[v]}`);
    }
  }
  // the last program left A = $FF; the LED view shows its 8 bits lit, PC's 16 bits
  await page.check('#regleds');
  await page.waitForTimeout(200);
  const rows = await page.$$eval('#regs .ledrow', (els) => els.map((e) =>
    [...e.querySelectorAll('.led')].map((l) => (l.classList.contains('on') ? '1' : '0')).join('')));
  if (rows.length !== 12) fail.push(`LED rows: ${rows.length}`);
  if (rows[1] !== '11111111') fail.push(`A as LEDs: ${rows[1]}`);
  if (!rows[0] || rows[0].length !== 16) fail.push(`PC as LEDs: ${rows[0]}`);
  await page.uncheck('#regleds');
  // buses: 16 address lights, 8 data lights; the address bus is MAR
  const bus = await page.$$eval('#buses .ledrow', (els) => els.map((e) => e.querySelectorAll('.led').length));
  if (bus.join(',') !== '16,8') fail.push(`bus lights: ${bus}`);
  const mar = (await page.$$eval('#regs .v', (els) => els.map((e) => e.textContent)))[7];
  if (!(await page.textContent('#buses')).includes('$' + mar)) fail.push(`address bus != MAR ${mar}`);
  // each condition code flag and status line has a tooltip that names it and its state
  const tips = await page.$$eval('#flags .flag, #lines .flag', (els) =>
    els.map((e) => [e.textContent, e.title, e.classList.contains('on')]));
  if (tips.length !== 12) fail.push(`flag tooltips: ${tips.length} flags`);
  for (const [name, title, on] of tips) {
    if (!title.startsWith(name.split(' ')[0])) fail.push(`flag ${name}: tooltip '${title}'`);
    if (!title.endsWith(on ? 'Now: set.' : 'Now: clear.')) fail.push(`flag ${name}: state in tooltip`);
  }
  // stepping back: the PCs of Step and then Step back are the same in reverse
  await page.fill('#src', '        ORG $E000\nSTART   LDAA #0\nLOOP    INCA\n        STAA $8002\n' +
                          '        BRA LOOP\n        ORG $FFFE\n        FDB START\n');
  await page.click('#loadrun');
  await page.waitForTimeout(500);
  await page.click('#run');                                  // pause
  await page.waitForFunction(() => document.getElementById('run').textContent === 'Run');
  const pcNow = () => page.$eval('#regs .v', (e) => e.textContent);
  const fwd = [];
  for (let i = 0; i < 5; i++) { fwd.push(await pcNow()); await page.click('#step'); await page.waitForTimeout(120); }
  const back = [];
  for (let i = 0; i < 5; i++) { await page.click('#stepback'); await page.waitForTimeout(150); back.push(await pcNow()); }
  if (back.join() !== fwd.slice().reverse().join()) fail.push(`step back: ${back} vs ${fwd}`);
  if (!(await page.textContent('#histinfo')).includes('instructions of history')) fail.push('no history text');
  // editing while stopped: a register, a flag, a memory byte; Follow PC moves the dump
  const regText = (n) => page.$eval(`#regs .v[data-reg="${n}"]`, (e) => e.textContent);
  await page.click('#regs .v[data-reg="A"]');
  await page.keyboard.type('5C'); await page.keyboard.press('Enter');
  await page.waitForTimeout(250);
  if ((await regText('A')).toLowerCase() !== '5c') fail.push(`edit A: shows ${await regText('A')}`);
  await page.click('#regs .v[data-reg="X"]');
  await page.keyboard.type('$1234'); await page.keyboard.press('Enter');
  await page.waitForTimeout(250);
  if ((await regText('X')).toLowerCase() !== '1234') fail.push(`edit X: shows ${await regText('X')}`);
  const zOn = () => page.$eval('#flags [data-flagbit="2"]', (e) => e.classList.contains('on'));
  const z0 = await zOn();
  await page.click('#flags [data-flagbit="2"]'); await page.waitForTimeout(250);
  if ((await zOn()) === z0) fail.push('flag Z did not flip');
  await page.fill('#memaddr', '0300'); await page.click('#memgo'); await page.waitForTimeout(250);
  await page.click('#memdump .mb[data-a="768"]');
  await page.keyboard.type('9e'); await page.keyboard.press('Enter');
  await page.waitForTimeout(250);
  if ((await page.textContent('#memdump .mb[data-a="768"]')).toLowerCase() !== '9e') fail.push('poke $0300 not shown');
  if (!(await page.$eval('#memdump .mb[data-a="768"]', (e) => e.classList.contains('changed')))) fail.push('poked byte not marked');
  await page.click('#regs .v[data-reg="PC"]');
  await page.keyboard.type('zz'); await page.keyboard.press('Enter');
  if (!(await page.textContent('#msg')).includes('not a number')) fail.push('bad number not reported');
  const aBefore = await regText('A');
  await page.click('#regs .v[data-reg="A"]');
  await page.keyboard.type('$1FF'); await page.keyboard.press('Enter');
  if (!(await page.textContent('#msg')).includes('does not fit') || (await regText('A')) !== aBefore) fail.push('out-of-range value not refused');
  await page.click('#memdump .mb[data-a="768"]');                 // click one byte, then the next
  await page.click('#memdump .mb[data-a="769"]');
  if ((await page.$$('#memdump input')).length !== 1 || !(await page.$('#memdump .mb[data-a="769"] input'))) fail.push('second byte did not open for editing');
  await page.keyboard.press('Escape');
  await page.selectOption('#memfollow', 'pc'); await page.waitForTimeout(250);
  const pcv = parseInt(await regText('PC'), 16);
  const win = parseInt(await page.inputValue('#memaddr'), 16);
  if (!(win <= pcv && pcv < win + 128)) fail.push(`follow PC: window $${win.toString(16)} vs PC $${pcv.toString(16)}`);
  await page.click('#step'); await page.waitForTimeout(250);
  if (!(await page.$$eval('#memdump .mb', (els) => els.length === 128))) fail.push('memory dump cells');
  await page.click('#run'); await page.waitForTimeout(300);          // running: editing is refused
  await page.click('#regs .v[data-reg="B"]');
  if ((await page.$$('#regs input')).length) fail.push('register editable while running');
  await page.click('#run');
  if (errors.length) fail.push(...errors.map((e) => 'page error: ' + e));
  await browser.close();
  server.close();
  console.log(fail.length ? 'FAIL\n  ' + fail.join('\n  ') : 'PASS: monitor, 16 digit values x 2 digits, register LED view, buses, flag tooltips, step back, editing');
  process.exit(fail.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
