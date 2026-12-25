// 用真实的 headless Chromium 打开实习报告表单页，填好两段正文并提交。
//
// 之所以不手搓 HTTP：提交体里的 formIdValueData 是页面端加密（crypt-*.js），
// 由页面自己算才最稳；顺带连 UA / 指纹 / 审批人解析都和 App 内一致。
//
// 输入（stdin, JSON）: { url, texts: [..], mode: "dry"|"commit", cookies: [..], ua: "..." }
//   texts 按页面里 contenteditable 的顺序填（多的忽略，少的循环复用）
//   dry    —— 点提交但在拦到 user/save 时掐断，只把报文打印出来（服务端不会收到）
//   commit —— 真正提交
// 输出（stdout, JSON）: { ok, submitted, httpStatus, resp, payload }
import { readFileSync } from 'node:fs';
import { spawn } from 'node:child_process';

const job = JSON.parse(readFileSync(0, 'utf8'));
const mode = job.mode || 'dry';
const cookies = (job.cookies || []).map((c) => ({
  name: c.name, value: c.value, domain: c.domain || '.chaoxing.com', path: c.path || '/', secure: true,
}));
if (!cookies.length) {
  console.log(JSON.stringify({ ok: false, error: '没有 cookie：调用方需要把会话 cookie 传进来' }));
  process.exit(0);
}
const UA = job.ua || '';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const port = 9300 + Math.floor(Math.random() * 500);
const profile = `/tmp/cx-cdp-${Date.now()}`;
const chrome = spawn(process.env.CX_CHROME || 'chromium', [
  '--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
  '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage', '--no-first-run',
  '--disable-features=Translate', 'about:blank',
], { stdio: 'ignore' });

function fail(reason, diag = null) {
  console.log(JSON.stringify({ ok: false, error: reason, diag }));
  try { chrome.kill('SIGKILL'); } catch { /* gone */ }
  process.exit(0);
}

let ver = null;
for (let i = 0; i < 100 && !ver; i++) {
  try { ver = await (await fetch(`http://127.0.0.1:${port}/json/version`)).json(); } catch { await sleep(150); }
}
if (!ver) fail('chromium 未启动', { stage: 'chromium-start' });

const ws = new WebSocket(ver.webSocketDebuggerUrl);
let id = 0;
const pending = new Map();
const responses = [];
const docs = [];
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data);
  if (m.id && pending.has(m.id)) {
    const p = pending.get(m.id); pending.delete(m.id);
    m.error ? p.reject(new Error(JSON.stringify(m.error))) : p.resolve(m.result);
  } else if (m.method === 'Network.responseReceived' && m.params.response.url.includes('user/save')) {
    responses.push(m.params.response.status);
  } else if (m.method === 'Network.responseReceived' && m.params.type === 'Document') {
    let path = '';
    try { path = new URL(m.params.response.url).pathname; } catch { /* opaque */ }
    docs.push({ status: m.params.response.status, path });
  }
});
await new Promise((r) => ws.addEventListener('open', r, { once: true }));
const send = (method, params = {}, sid) => {
  const m = { id: ++id, method, params };
  if (sid) m.sessionId = sid;
  ws.send(JSON.stringify(m));
  return new Promise((resolve, reject) => pending.set(m.id, { resolve, reject }));
};

const { targetId } = await send('Target.createTarget', { url: 'about:blank' });
const { sessionId } = await send('Target.attachToTarget', { targetId, flatten: true });
const s = (m, p) => send(m, p, sessionId);
const ev = async (expr) => {
  const r = await s('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) return { __err: (r.exceptionDetails.exception && r.exceptionDetails.exception.description) || r.exceptionDetails.text };
  return r.result.value;
};

await s('Page.enable', {});
await s('Runtime.enable', {});
await s('Network.enable', {});
await s('Network.setUserAgentOverride', { userAgent: UA || undefined, acceptLanguage: 'zh-CN,zh;q=0.9' });
await s('Network.setCookies', { cookies });
await s('Page.navigate', { url: job.url });

async function waitForm(rounds) {
  let last = null;
  for (let i = 0; i < rounds; i++) {
    await sleep(500);
    last = await ev(`(() => {
      const eds = document.querySelectorAll('[contenteditable="true"]').length;
      return { eds, text: (document.body.innerText || '').slice(0, 500) };
    })()`);
    if (last && last.eds >= 1 && /审批/.test(String(last.text || ''))) return last;
  }
  return last;
}

// 公开日志只打骨架：数字/布尔，不进页面原文（原文只在邮件里）。
async function pageDiag(stage, state) {
  const text = String((state && state.text) || '');
  let path = '';
  try { path = String(await ev('String(location.href)')).split('?')[0]; } catch { /* gone */ }
  return {
    stage,
    eds: Number(state && state.eds) || 0,
    text_len: text.length,
    login: /登录|密码|/.test(text),
    verify: /验证|滑块|安全/.test(text),
    error: /错误|异常|失败|繁忙|维护|超时/.test(text),
    approval: /审批/.test(text),
    path,
    docs: docs.slice(-4),
  };
}

// 表单是脚本二次渲染的，CI 上偶尔要等很久；超时后整页重载一次再等一轮。
let ready = await waitForm(120);
if (!ready || ready.eds < 1) {
  await s('Page.reload', {});
  ready = await waitForm(120);
}
if (!ready || ready.eds < 1) fail(`表单没加载出来: ${JSON.stringify(ready)}`, await pageDiag('form-load', ready));

const htmlTexts = job.texts.map((t) => {
  const paras = String(t).split(/\n{2,}/).map((x) => x.trim()).filter(Boolean);
  return (paras.length ? paras : [String(t)])
    .map((x) => '<p>' + x.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;') + '</p>')
    .join('');
});

const fillExpr = `(() => {
  const eds = [...document.querySelectorAll('[contenteditable="true"]')];
  const texts = ${JSON.stringify(htmlTexts)};
  eds.forEach((el, i) => {
    const t = texts[i % texts.length];
    if (!t) return;
    el.focus();
    el.innerHTML = t;
    el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: el.innerText }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
    el.dispatchEvent(new Event('blur', { bubbles: true }));
  });
  return eds.map((e) => e.innerHTML.slice(0, 40));
})()`;
const filled = await ev(fillExpr);
await sleep(1200);

let captured = null;
if (mode === 'dry') {
  await ev(`(() => {
    window.__cxBlocked = [];
    const hit = (u) => String(u || '').includes('user/save');
    const of = window.fetch;
    window.fetch = function (input, init) {
      const u = String((input && input.url) || input);
      if (hit(u)) { window.__cxBlocked.push({ t: 'fetch', url: u, body: init && init.body ? String(init.body) : null }); return new Promise(() => {}); }
      return of.apply(this, arguments);
    };
    const oo = XMLHttpRequest.prototype.open, os = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function (m, u) { this.__u = u; this.__m = m; return oo.apply(this, arguments); };
    XMLHttpRequest.prototype.send = function (body) {
      if (hit(this.__u)) { window.__cxBlocked.push({ t: 'xhr', url: String(this.__u), body: body ? String(body) : null }); return; }
      return os.apply(this, arguments);
    };
    return 'ok';
  })()`);
}

const clicked = await ev(`(() => {
  const cands = [...document.querySelectorAll('span,div,button')]
    .filter((el) => (el.innerText || '').trim() === '提交' && el.children.length === 0 && el.offsetParent !== null);
  if (!cands.length) return false;
  cands[cands.length - 1].click();
  return true;
})()`);
if (!clicked) fail('找不到提交按钮', await pageDiag('submit-button', ready));

if (mode === 'dry') {
  for (let i = 0; i < 60 && !captured; i++) {
    await sleep(300);
    const b = await ev(`window.__cxBlocked || []`);
    if (b && b.length) captured = b[0];
  }
} else {
  for (let i = 0; i < 60 && !responses.length; i++) await sleep(500);
  await sleep(2000);
}

const toast = await ev(`(() => { const t = document.querySelector('.van-toast, .van-dialog'); return t ? t.innerText.slice(0, 200) : null; })()`);
console.log(JSON.stringify({
  ok: mode === 'dry' ? !!captured : true,
  mode,
  filled,
  clicked,
  submitted: mode === 'commit',
  httpStatus: responses[0] || null,
  toast,
  payload: captured ? { url: captured.url, body: String(captured.body || '').slice(0, 6000) } : null,
}));
try { await send('Target.closeTarget', { targetId }); } catch { /* ignore */ }
chrome.kill('SIGKILL');
process.exit(0);
