// Client for the generator engine (frgen). In the Windows app the engine ships as a sidecar program and is
// started on demand; in development set localStorage 'fr-dev-engine' = 'http://127.0.0.1:8765|<token>'.
import { isTauri } from './host.js';

let conn = null;

async function startSidecar() {
  const { Command } = await import('@tauri-apps/plugin-shell');
  const cmd = Command.sidecar('binaries/frgen', ['serve', '--port', '0', '--exit-on-stdin-eof']);
  return new Promise((resolve, reject) => {
    let buf = '';
    const timer = setTimeout(() => reject(new Error('The generator engine did not start (timeout).')), 90000);
    cmd.stdout.on('data', (chunk) => {
      buf += chunk;
      for (const line of buf.split(/\r?\n/)) {
        try {
          const j = JSON.parse(line);
          if (j.frgen === 'ready') { clearTimeout(timer); resolve({ url: `http://127.0.0.1:${j.port}`, token: j.token, version: j.version }); }
        } catch {}
      }
      buf = buf.slice(buf.lastIndexOf('\n') + 1);
    });
    cmd.stderr.on('data', (l) => console.warn('[frgen]', l));
    cmd.on('close', (e) => { conn = null; clearTimeout(timer); reject(new Error('The generator engine stopped (' + (e && e.code) + ').')); });
    cmd.on('error', (e) => { clearTimeout(timer); reject(new Error(String(e))); });
    cmd.spawn().then((child) => { window.__frgenChild = child; }).catch(reject);
  });
}

export function engine() {
  if (conn) return conn;
  const dev = localStorage.getItem('fr-dev-engine');
  if (dev) { const [url, token] = dev.split('|'); conn = Promise.resolve({ url, token }); return conn; }
  if (!isTauri()) return Promise.reject(new Error('The Builder runs in the Windows app.'));
  conn = startSidecar().catch((e) => { conn = null; throw e; });
  return conn;
}

export async function api(path, { method = 'GET', body, raw = false, headers = {} } = {}) {
  const e = await engine();
  const h = { 'X-FR-Token': e.token, ...headers };
  if (body && !(body instanceof Blob) && !(body instanceof ArrayBuffer) && !(body instanceof Uint8Array)) { body = JSON.stringify(body); h['Content-Type'] = 'application/json'; }
  const r = await fetch(e.url + path, { method, headers: h, body });
  if (raw) return r;
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || 'Engine error ' + r.status);
  return j;
}

export async function engineUrl(path) {
  const e = await engine();
  return `${e.url}${path}${path.includes('?') ? '&' : '?'}t=${encodeURIComponent(e.token)}`;
}
