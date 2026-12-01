// Platform layer: Windows (Tauri), Android (Capacitor) or a plain browser (development).
export const isTauri = () => !!window.__TAURI_INTERNALS__;
export const isCapacitor = () => !!(window.Capacitor && window.Capacitor.isNativePlatform && window.Capacitor.isNativePlatform());
export const platform = () => (isTauri() ? 'windows' : isCapacitor() ? 'android' : 'web');
export const canBuild = () => isTauri() || !!localStorage.getItem('fr-dev-engine');

/** HTTP for sign-in endpoints that do not allow browser CORS. Returns {status, data(json|text)} */
export async function nativeRequest(url, { method = 'GET', headers = {}, form, json } = {}) {
  let body;
  if (form) { body = new URLSearchParams(form).toString(); headers = { 'Content-Type': 'application/x-www-form-urlencoded', ...headers }; }
  else if (json) { body = JSON.stringify(json); headers = { 'Content-Type': 'application/json', ...headers }; }
  if (isTauri()) {
    const { fetch: tfetch } = await import('@tauri-apps/plugin-http');
    const r = await tfetch(url, { method, headers, body });
    const txt = await r.text();
    let data; try { data = JSON.parse(txt); } catch { data = txt; }
    return { status: r.status, data };
  }
  if (isCapacitor()) {
    const { CapacitorHttp } = await import('@capacitor/core');
    const r = await CapacitorHttp.request({ url, method, headers, data: body });
    let data = r.data; if (typeof data === 'string') { try { data = JSON.parse(data); } catch {} }
    return { status: r.status, data };
  }
  const r = await fetch(url, { method, headers, body });
  const txt = await r.text();
  let data; try { data = JSON.parse(txt); } catch { data = txt; }
  return { status: r.status, data };
}

/** GET binary content (follows redirects to SharePoint download URLs without CORS trouble). */
export async function nativeGetBytes(url, headers = {}) {
  if (isTauri()) {
    const { fetch: tfetch } = await import('@tauri-apps/plugin-http');
    const r = await tfetch(url, { headers });
    if (!r.ok) throw Object.assign(new Error('HTTP ' + r.status), { status: r.status });
    return new Uint8Array(await r.arrayBuffer());
  }
  if (isCapacitor()) {
    const { CapacitorHttp } = await import('@capacitor/core');
    const r = await CapacitorHttp.request({ url, method: 'GET', headers, responseType: 'blob' });
    if (r.status >= 400) throw Object.assign(new Error('HTTP ' + r.status), { status: r.status });
    const bin = atob(typeof r.data === 'string' ? r.data : '');
    const u8 = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
    return u8;
  }
  const r = await fetch(url, { headers });
  if (!r.ok) throw Object.assign(new Error('HTTP ' + r.status), { status: r.status });
  return new Uint8Array(await r.arrayBuffer());
}

const toBytes = async (data) => {
  if (data instanceof Uint8Array) return data;
  if (data instanceof Blob) return new Uint8Array(await data.arrayBuffer());
  return new TextEncoder().encode(String(data));
};

function b64(bytes) {
  let s = ''; const CH = 0x8000;
  for (let i = 0; i < bytes.length; i += CH) s += String.fromCharCode.apply(null, bytes.subarray(i, i + CH));
  return btoa(s);
}

/** Save a file the user can find again. Returns true when saved. */
export async function saveFile(name, data) {
  const bytes = await toBytes(data);
  if (isTauri()) {
    const { save } = await import('@tauri-apps/plugin-dialog');
    const { writeFile } = await import('@tauri-apps/plugin-fs');
    const ext = name.includes('.') ? name.split('.').pop() : '';
    const path = await save({ defaultPath: name, filters: ext ? [{ name: ext.toUpperCase(), extensions: [ext] }] : [] });
    if (!path) return false;
    await writeFile(path, bytes);
    return true;
  }
  if (isCapacitor()) {
    const { Filesystem, Directory } = await import('@capacitor/filesystem');
    const { Share } = await import('@capacitor/share');
    const r = await Filesystem.writeFile({ path: name, data: b64(bytes), directory: Directory.Cache });
    try { await Share.share({ title: name, url: r.uri, dialogTitle: 'Save or send ' + name }); }
    catch (e) { if (!/cancel/i.test(String(e && e.message))) throw e; return false; }
    return true;
  }
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([bytes]));
  a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  return true;
}

/** Windows only: choose a folder (e.g. the project's CA field review folder). */
export async function pickFolder(title = 'Choose a folder') {
  if (!isTauri()) return null;
  const { open } = await import('@tauri-apps/plugin-dialog');
  return await open({ directory: true, multiple: false, title });
}

/** Pick files through a hidden <input type=file>. Works on every platform. */
export function pickFiles({ accept = '', multiple = false } = {}) {
  return new Promise((res) => {
    const i = document.createElement('input');
    // Android's file chooser filters by MIME type and does not know .frpkg, so show every file there.
    i.type = 'file'; i.accept = isCapacitor() ? '' : accept; i.multiple = multiple; i.style.display = 'none';
    i.onchange = () => { res([...i.files]); i.remove(); };
    document.body.appendChild(i); i.click();
  });
}
