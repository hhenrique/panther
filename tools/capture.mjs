// Used by render_views.py: node capture.mjs <page url> <out.png>
// Opens the page in headless Chromium and saves the PNG it writes into #out.
// Set CHROMIUM to use a browser binary other than "chromium". Needs Node 22+.
import {spawn} from 'node:child_process';
import {writeFileSync, mkdtempSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

const [,, page, out] = process.argv;
const profile = mkdtempSync(join(tmpdir(), 'panther-render-'));
const browser = spawn(process.env.CHROMIUM || 'chromium', ['--headless=new', '--user-data-dir=' + profile,
  '--remote-debugging-port=0', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', 'about:blank'],
  {stdio: ['ignore', 'ignore', 'pipe']});
const exited = new Promise(r => { browser.on('exit', r); browser.on('error', r); });
const sleep = ms => new Promise(r => setTimeout(r, ms));
let code = 1;
try {
  const port = await new Promise((ok, fail) => {
    let log = '';
    browser.on('error', fail);
    browser.stderr.on('data', d => { log += d; const m = log.match(/127\.0\.0\.1:(\d+)/); if (m) ok(m[1]); });
    setTimeout(() => fail(new Error('Chromium did not start')), 20000).unref();
  });
  const tabs = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
  const ws = new WebSocket(tabs.find(t => t.type === 'page').webSocketDebuggerUrl);
  await new Promise(r => ws.onopen = r);
  let id = 0;
  const waiting = {};
  ws.onmessage = e => {
    const m = JSON.parse(e.data);
    if (m.id) waiting[m.id](m.result);
    else if (m.method === 'Runtime.exceptionThrown') console.error('page error:', m.params.exceptionDetails.text);
  };
  const send = (method, params = {}) => new Promise(r => { waiting[++id] = r; ws.send(JSON.stringify({id, method, params})); });
  await send('Runtime.enable');
  await send('Page.enable');
  await send('Page.navigate', {url: page});
  for (let i = 0; i < 180 && code; i++) {
    await sleep(500);
    const r = await send('Runtime.evaluate', {expression: "document.getElementById('out')?.textContent", returnByValue: true});
    const data = r?.result?.value;
    if (data) { writeFileSync(out, Buffer.from(data.split(',')[1], 'base64')); code = 0; }
  }
  if (code) console.error('timed out waiting for the render');
} catch (e) {
  console.error(e.message);
} finally {
  browser.kill();
  await exited;
  rmSync(profile, {recursive: true, force: true, maxRetries: 5});
}
process.exit(code);
