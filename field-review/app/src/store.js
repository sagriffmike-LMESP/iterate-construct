// Project library on this device (IndexedDB): project records + data.json + sheet images.
import { unzipSync, zipSync, strFromU8, strToU8 } from 'fflate';

const DB = 'field-review-library';
let dbp = null;
function db() {
  if (dbp) return dbp;
  dbp = new Promise((res, rej) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => { r.result.createObjectStore('projects', { keyPath: 'key' }); r.result.createObjectStore('files'); };
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
  return dbp;
}
function tx(store, mode, fn) {
  return db().then((d) => new Promise((res, rej) => {
    const t = d.transaction(store, mode); const s = t.objectStore(store); let out;
    Promise.resolve(fn(s)).then((v) => { out = v; });
    t.oncomplete = () => res(out); t.onerror = () => rej(t.error); t.onabort = () => rej(t.error);
  }));
}
const req = (r) => new Promise((res, rej) => { r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });

export const listProjects = () => tx('projects', 'readonly', (s) => req(s.getAll())).then((a) => a.sort((x, y) => (y.opened || y.made || 0) - (x.opened || x.made || 0)));
export const getProject = (key) => tx('projects', 'readonly', (s) => req(s.get(key)));
export const putProject = (p) => tx('projects', 'readwrite', (s) => req(s.put(p)));
export const getFile = (k) => tx('files', 'readonly', (s) => req(s.get(k)));
export async function putFiles(entries) {
  // entries: [[key, value], ...] in batches so one transaction stays small
  for (let i = 0; i < entries.length; i += 20) {
    const part = entries.slice(i, i + 20);
    await tx('files', 'readwrite', (s) => { for (const [k, v] of part) s.put(v, k); });
  }
}
export async function deleteProject(key) {
  await tx('files', 'readwrite', (s) => req(s.delete(IDBKeyRange.bound(key + '/', key + '/￿'))));
  await tx('projects', 'readwrite', (s) => req(s.delete(key)));
}

/** Store a project from its parts. files: {"data.json": object, "sheets/A2.1A.png": Blob, ...} */
export async function saveProject(meta, data, sheetBlobs, extra = {}) {
  const key = data.project.key;
  const old = await getProject(key);
  if (old) await tx('files', 'readwrite', (s) => req(s.delete(IDBKeyRange.bound(key + '/', key + '/￿'))));
  const entries = [[key + '/data.json', data]];
  for (const [path, blob] of Object.entries(sheetBlobs)) entries.push([key + '/' + path, blob]);
  await putFiles(entries);
  const rec = { key, name: data.project.name, made: meta.made || Date.now(), sheets: data.sheets.length,
    rooms: Object.keys(data.rooms || {}).length, doors: (data.doors || []).length, engine: meta.engine || '',
    imported: Date.now(), source: (old && old.source) || null, ...extra };
  await putProject(rec);
  return rec;
}

/** Import a .frpkg (zip) Blob/ArrayBuffer into the library. */
export async function importPackage(file) {
  const u8 = new Uint8Array(file instanceof Blob ? await file.arrayBuffer() : file);
  const z = unzipSync(u8, { filter: (f) => f.name === 'manifest.json' || f.name === 'data.json' || f.name.startsWith('sheets/') });
  if (!z['data.json']) throw new Error('This file is not a Field Review package (no data.json).');
  const data = JSON.parse(strFromU8(z['data.json']));
  const meta = z['manifest.json'] ? JSON.parse(strFromU8(z['manifest.json'])) : {};
  if (!data.project || !data.project.key) throw new Error('The package has no project key.');
  const blobs = {};
  for (const s of data.sheets) {
    const b = z[s.img];
    if (b) blobs[s.img] = new Blob([b], { type: 'image/png' });
  }
  return saveProject(meta, data, blobs);
}

/** Build a .frpkg zip for a stored project. */
export async function exportPackage(key) {
  const data = await getFile(key + '/data.json');
  const p = await getProject(key);
  const files = { 'manifest.json': strToU8(JSON.stringify({ format: 'frpkg', v: 1, key, name: data.project.name, made: p.made, sheets: data.sheets.length })),
    'data.json': strToU8(JSON.stringify(data)) };
  for (const s of data.sheets) {
    const b = await getFile(key + '/' + s.img);
    if (b) files[s.img] = [new Uint8Array(await b.arrayBuffer()), { level: 0 }];
  }
  return new Blob([zipSync(files)], { type: 'application/zip' });
}

/** Data for the viewer, with sheet images as object URLs. */
export async function loadForViewer(key) {
  const data = await getFile(key + '/data.json');
  if (!data) throw new Error('Project not found on this device');
  for (const s of data.sheets) {
    const b = await getFile(key + '/' + s.img);
    if (b) s.img = URL.createObjectURL(b);
  }
  const p = await getProject(key);
  if (p) { p.opened = Date.now(); putProject(p); }
  return { data, project: p };
}
