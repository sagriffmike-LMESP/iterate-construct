// SharePoint storage for Field Review projects.
//
// <library>/<root>/<KEY>/package/   manifest.json, data.json, sheets/*.png   (published by the Builder)
// <library>/<root>/<KEY>/items/     one JSON file per item                    (synced by the viewer)
// <library>/<root>/<KEY>/photos/    one JSON file per photo record
// <library>/<root>/<KEY>/photo-files/  the photo images
import { account, graph, graphBytes } from './graph.js';
import { saveFile } from './host.js';
import { getSettings } from './settings.js';
import { getFile, getProject, putProject, saveProject } from './store.js';

const encPath = (p) => p.split('/').filter(Boolean).map(encodeURIComponent).join('/');
export const encId = (id) => String(id).replace(/[^A-Za-z0-9_.-]/g, (c) => '~' + c.charCodeAt(0).toString(16).padStart(4, '0'));
export const decId = (n) => n.replace(/~([0-9a-f]{4})/g, (_, h) => String.fromCharCode(parseInt(h, 16)));
const td = new TextDecoder();

let driveCache = null;
export async function driveId() {
  const s = getSettings();
  const ck = s.siteUrl + '|' + s.library;
  if (driveCache && driveCache.k === ck) return driveCache.id;
  const saved = JSON.parse(localStorage.getItem('fr-sp-drive') || 'null');
  if (saved && saved.k === ck) { driveCache = saved; return saved.id; }
  const u = new URL(s.siteUrl.trim());
  const site = await graph(`/sites/${u.hostname}:${u.pathname.replace(/\/$/, '') || '/'}`);
  const drives = await graph(`/sites/${site.id}/drives?$select=id,name,webUrl`);
  const want = (s.library || 'Documents').toLowerCase();
  const d = drives.value.find((x) => x.name.toLowerCase() === want) ||
    drives.value.find((x) => decodeURIComponent(x.webUrl.split('/').pop()).toLowerCase() === want) ||
    (want === 'documents' ? drives.value.find((x) => /shared documents|documents/i.test(x.name)) : null);
  if (!d) throw new Error(`No document library called "${s.library}" on that site. Libraries: ${drives.value.map((x) => x.name).join(', ')}`);
  driveCache = { k: ck, id: d.id, web: d.webUrl };
  localStorage.setItem('fr-sp-drive', JSON.stringify(driveCache));
  return d.id;
}
const rootPath = (...p) => [getSettings().root || 'Field Review', ...p].join('/');
const byPath = async (p) => `/drives/${await driveId()}/root:/${encPath(p)}:`;

export async function putBytes(path, body, { type = 'application/octet-stream', ifMatch } = {}) {
  const size = body.size ?? body.length ?? 0;
  if (size <= 4 * 1024 * 1024) {
    const headers = { 'Content-Type': type };
    if (ifMatch) headers['If-Match'] = ifMatch;
    return graph((await byPath(path)) + '/content', { method: 'PUT', body, headers });
  }
  const sess = await graph((await byPath(path)) + '/createUploadSession', { method: 'POST', body: { item: { '@microsoft.graph.conflictBehavior': 'replace' } } });
  const blob = body instanceof Blob ? body : new Blob([body]);
  const CH = 320 * 1024 * 10;
  let res = null;
  for (let o = 0; o < size; o += CH) {
    const end = Math.min(size, o + CH);
    const r = await fetch(sess.uploadUrl, { method: 'PUT', headers: { 'Content-Range': `bytes ${o}-${end - 1}/${size}` }, body: blob.slice(o, end) });
    if (!r.ok && r.status !== 202) throw new Error('Upload failed (' + r.status + ')');
    if (r.status === 200 || r.status === 201) res = await r.json();
  }
  return res;
}
const putJson = (path, obj, opt = {}) => putBytes(path, new Blob([JSON.stringify(obj)], { type: 'application/json' }), { ...opt, type: 'application/json' });

export async function getJsonByPath(path) {
  try { return JSON.parse(td.decode(await graphBytes((await byPath(path)) + '/content'))); }
  catch (e) { if (e.status === 404) return null; throw e; }
}

async function listChildren(path) {
  const out = [];
  let url = (await byPath(path)) + '/children?$top=999&$select=id,name,eTag,size,lastModifiedDateTime,folder,file';
  try {
    while (url) { const r = await graph(url); out.push(...r.value); url = r['@odata.nextLink']; }
  } catch (e) { if (e.status === 404) return []; throw e; }
  return out;
}

// ---------- packages ----------
export async function publishPackage(key, onProgress = () => {}) {
  const data = await getFile(key + '/data.json');
  const p = await getProject(key);
  if (!data) throw new Error('Project not found on this device');
  const KEY = key.toUpperCase();
  const files = data.sheets.map((s) => s.img);
  let n = 0;
  const total = files.length + 2;
  const queue = [...files];
  const worker = async () => {
    while (queue.length) {
      const img = queue.shift();
      const b = await getFile(key + '/' + img);
      if (b) await putBytes(rootPath(KEY, 'package', img), b, { type: 'image/png' });
      onProgress(++n, total);
    }
  };
  await Promise.all([worker(), worker(), worker(), worker()]);
  await putJson(rootPath(KEY, 'package', 'data.json'), data); onProgress(++n, total);
  const manifest = { format: 'frpkg', v: 1, key, name: data.project.name, made: p.made || Date.now(), sheets: data.sheets.length, published: Date.now(), by: account()?.name || '' };
  await putJson(rootPath(KEY, 'package', 'manifest.json'), manifest); onProgress(++n, total);
  p.source = { type: 'sharepoint', site: getSettings().siteUrl, library: getSettings().library, root: getSettings().root, made: manifest.made, at: Date.now() };
  await putProject(p);
  return manifest;
}

export async function listRemoteProjects() {
  const folders = (await listChildren(rootPath())).filter((f) => f.folder);
  const out = await Promise.all(folders.map(async (f) => {
    const m = await getJsonByPath(rootPath(f.name, 'package', 'manifest.json')).catch(() => null);
    return m ? { ...m, folder: f.name } : null;
  }));
  return out.filter(Boolean).sort((a, b) => a.name.localeCompare(b.name));
}

export async function downloadPackage(key, onProgress = () => {}) {
  const KEY = key.toUpperCase();
  const manifest = await getJsonByPath(rootPath(KEY, 'package', 'manifest.json'));
  const data = await getJsonByPath(rootPath(KEY, 'package', 'data.json'));
  if (!data) throw new Error('No package for ' + KEY + ' on SharePoint');
  const kids = await listChildren(rootPath(KEY, 'package', 'sheets'));
  const byName = new Map(kids.map((k) => [k.name, k]));
  const d = await driveId();
  const blobs = {};
  let n = 0;
  const queue = [...data.sheets];
  const worker = async () => {
    while (queue.length) {
      const s = queue.shift();
      const it = byName.get(s.img.split('/').pop());
      if (it) blobs[s.img] = new Blob([await graphBytes(`/drives/${d}/items/${it.id}/content`)], { type: 'image/png' });
      onProgress(++n, data.sheets.length);
    }
  };
  await Promise.all([worker(), worker(), worker(), worker()]);
  return saveProject(manifest || {}, data, blobs, { source: { type: 'sharepoint', site: getSettings().siteUrl,
    library: getSettings().library, root: getSettings().root, made: manifest?.made, at: Date.now() } });
}

export const remoteManifest = (key) => getJsonByPath(rootPath(key.toUpperCase(), 'package', 'manifest.json'));

// ---------- live sync shim (same interface the viewer uses on claude.ai) ----------
function collection(key, name) {
  const folder = rootPath(key.toUpperCase(), name);
  const ck = `fr-sp-${key}-${name}`;
  let files = {};
  try { files = JSON.parse(localStorage.getItem(ck) || '{}'); } catch {}
  const listeners = new Set();
  let timer = null, polling = null;
  const persist = () => { try { localStorage.setItem(ck, JSON.stringify(files)); } catch {} };
  const snap = (fromCache) => ({ metadata: { fromCache }, docs: Object.entries(files).map(([id, f]) => ({ id, exists: true, data: () => ({ ...f.data }) })) });
  const emit = (fromCache = false) => { const s = snap(fromCache); for (const l of listeners) { try { l.cb(s); } catch (e) { console.error(e); } } };

  async function poll() {
    if (polling) return polling;
    polling = (async () => {
      const kids = (await listChildren(folder)).filter((k) => k.file && k.name.endsWith('.json'));
      const d = await driveId();
      const next = {};
      const need = [];
      for (const k of kids) {
        const id = decId(k.name.slice(0, -5));
        const old = files[id];
        if (old && old.eTag === k.eTag) next[id] = old; else need.push([id, k]);
      }
      let i = 0;
      const worker = async () => {
        while (i < need.length) {
          const [id, k] = need[i++];
          try { next[id] = { eTag: k.eTag, itemId: k.id, data: JSON.parse(td.decode(await graphBytes(`/drives/${d}/items/${k.id}/content`))) }; }
          catch (e) { if (files[id]) next[id] = files[id]; }
        }
      };
      await Promise.all([worker(), worker(), worker(), worker(), worker(), worker()]);
      files = next; persist(); emit(false);
    })().catch((e) => { for (const l of listeners) l.err && l.err(e); throw e; }).finally(() => { polling = null; });
    return polling;
  }
  const schedule = () => {
    clearTimeout(timer);
    timer = setTimeout(async () => { if (document.visibilityState !== 'hidden' && navigator.onLine !== false) { try { await poll(); } catch {} } schedule(); }, 15000);
  };
  addEventListener('online', () => poll().catch(() => {}));
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') poll().catch(() => {}); });

  const pathOf = (id) => `${folder}/${encId(id)}.json`;
  return {
    doc(id) {
      return {
        async set(body) {
          const r = await putJson(pathOf(id), body);
          files[id] = { eTag: r && r.eTag, itemId: r && r.id, data: body }; persist(); emit(false);
        },
        async update(body) {
          for (let attempt = 0; attempt < 3; attempt++) {
            let cur;
            try { const r = await graph((await byPath(pathOf(id))) + '?$select=id,eTag'); cur = { eTag: r.eTag, data: JSON.parse(td.decode(await graphBytes(`/drives/${await driveId()}/items/${r.id}/content`))) }; }
            catch (e) { if (e.status === 404) throw Object.assign(new Error('not found'), { code: 'invalid_argument' }); throw e; }
            const merged = { ...cur.data, ...body };
            try {
              const r = await putJson(pathOf(id), merged, { ifMatch: cur.eTag });
              files[id] = { eTag: r && r.eTag, itemId: r && r.id, data: merged }; persist(); emit(false);
              return;
            } catch (e) { if (e.status !== 412) throw e; }
          }
          throw new Error('Item changed by someone else - try again');
        },
        async delete() {
          try { await graph(await byPath(pathOf(id)), { method: 'DELETE' }); } catch (e) { if (e.status !== 404) throw e; }
          delete files[id]; persist(); emit(false);
        },
      };
    },
    onSnapshot(cb, err) {
      const l = { cb, err };
      listeners.add(l);
      setTimeout(() => { cb(snap(true)); poll().catch(() => {}); schedule(); }, 0);
      return () => listeners.delete(l);
    },
  };
}

/** window.claude-compatible object for the viewer. */
export function makeClaudeShim(key) {
  const cols = {};
  const me = () => 'n:' + (getSettings().name || account()?.name || 'Field Review user');
  const api = {
    db: { collection: (name) => (cols[name] ||= collection(key, name)) },
    assets: {
      async upload(blob, { type } = {}) {
        const ext = /png/.test(type) ? 'png' : /webp/.test(type) ? 'webp' : 'jpg';
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 8) + '.' + ext;
        await putBytes(rootPath(key.toUpperCase(), 'photo-files', id), blob, { type: type || 'image/jpeg' });
        return { id };
      },
    },
    user: { id: async () => me(), canEdit: async () => true, can: async () => true, profiles: async () => ({}) },
    downloads: { save: async ({ filename, data }) => { if (!(await saveFile(filename, data))) throw Object.assign(new Error('cancelled'), { code: 'declined' }); } },
  };
  return { use: async (name) => { if (!api[name]) throw new Error('unsupported'); return api[name]; } };
}

export async function fetchAsset(key, id) {
  const b = await graphBytes((await byPath(rootPath(key.toUpperCase(), 'photo-files', id))) + '/content');
  return new Blob([b], { type: id.endsWith('.png') ? 'image/png' : id.endsWith('.webp') ? 'image/webp' : 'image/jpeg' });
}
