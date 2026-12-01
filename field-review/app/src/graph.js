// Microsoft 365 sign-in (OAuth device code flow) and Microsoft Graph requests.
// Device code works the same in the Windows and Android apps: the person opens
// microsoft.com/devicelogin on any device and enters the code shown.
import { nativeGetBytes, nativeRequest } from './host.js';
import { getSettings } from './settings.js';

const SCOPES = 'offline_access openid profile User.Read Sites.ReadWrite.All Files.ReadWrite.All';
const TOK = 'fr-ms-token';
const GRAPH = 'https://graph.microsoft.com/v1.0';

const authority = () => `https://login.microsoftonline.com/${encodeURIComponent(getSettings().tenant || 'organizations')}/oauth2/v2.0`;
export const account = () => { try { return JSON.parse(localStorage.getItem(TOK) || 'null'); } catch { return null; } };
const saveTok = (t) => localStorage.setItem(TOK, JSON.stringify(t));
export const signOut = () => localStorage.removeItem(TOK);

function claims(idToken) {
  try { return JSON.parse(decodeURIComponent(escape(atob(idToken.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))))); } catch { return {}; }
}

function store(r, prev = {}) {
  const c = r.id_token ? claims(r.id_token) : {};
  const t = { access: r.access_token, refresh: r.refresh_token || prev.refresh, exp: Date.now() + (r.expires_in - 120) * 1000,
    name: c.name || prev.name || '', user: c.preferred_username || prev.user || '', oid: c.oid || prev.oid || '', tid: c.tid || prev.tid || '' };
  saveTok(t);
  return t;
}

/** Start sign-in. onCode({user_code, verification_uri, message}) is called with the code to show. */
export async function signIn(onCode, isCancelled = () => false) {
  const { clientId } = getSettings();
  if (!clientId) throw new Error('Add the app (client) ID in Settings first.');
  const d = await nativeRequest(authority() + '/devicecode', { method: 'POST', form: { client_id: clientId, scope: SCOPES } });
  if (d.status !== 200) throw new Error((d.data && (d.data.error_description || d.data.error)) || 'Sign-in could not start');
  onCode(d.data);
  let wait = (d.data.interval || 5) * 1000;
  const until = Date.now() + d.data.expires_in * 1000;
  while (Date.now() < until) {
    await new Promise((r) => setTimeout(r, wait));
    if (isCancelled()) throw new Error('Sign-in cancelled');
    const r = await nativeRequest(authority() + '/token', { method: 'POST', form: {
      grant_type: 'urn:ietf:params:oauth:grant-type:device_code', client_id: clientId, device_code: d.data.device_code } });
    if (r.status === 200) return store(r.data);
    const e = r.data && r.data.error;
    if (e === 'authorization_pending') continue;
    if (e === 'slow_down') { wait += 5000; continue; }
    throw new Error((r.data && (r.data.error_description || e)) || 'Sign-in failed');
  }
  throw new Error('The sign-in code expired. Try again.');
}

let refreshing = null;
export async function token() {
  const t = account();
  if (!t) throw Object.assign(new Error('Not signed in to Microsoft 365'), { code: 'signin' });
  if (Date.now() < t.exp) return t.access;
  if (!refreshing) refreshing = (async () => {
    const r = await nativeRequest(authority() + '/token', { method: 'POST', form: {
      grant_type: 'refresh_token', client_id: getSettings().clientId, refresh_token: t.refresh, scope: SCOPES } });
    if (r.status !== 200) {
      if (r.status === 400 || r.status === 401) signOut();
      throw Object.assign(new Error('Microsoft 365 sign-in expired. Sign in again.'), { code: 'signin' });
    }
    return store(r.data, t).access;
  })().finally(() => { refreshing = null; });
  return refreshing;
}

/** Graph request. path may be relative to /v1.0 or absolute. Returns parsed JSON (or null). */
export async function graph(path, { method = 'GET', body, headers = {}, raw = false } = {}) {
  const url = path.startsWith('http') ? path : GRAPH + path;
  for (let attempt = 0; attempt < 4; attempt++) {
    const h = { Authorization: 'Bearer ' + (await token()), ...headers };
    if (body && !(body instanceof Blob) && !(body instanceof Uint8Array) && typeof body !== 'string') {
      body = JSON.stringify(body); h['Content-Type'] = 'application/json';
    }
    let r;
    try { r = await fetch(url, { method, headers: h, body }); }
    catch (e) { if (attempt < 2) { await new Promise((x) => setTimeout(x, 1000 * (attempt + 1))); continue; } throw Object.assign(new Error('No connection'), { code: 'offline' }); }
    if (r.status === 429 || r.status === 503) { await new Promise((x) => setTimeout(x, 1000 * (+r.headers.get('Retry-After') || 2 ** attempt))); continue; }
    if (raw) return r;
    if (r.status === 204) return null;
    const txt = await r.text();
    const j = txt ? (() => { try { return JSON.parse(txt); } catch { return txt; } })() : null;
    if (!r.ok) throw Object.assign(new Error((j && j.error && j.error.message) || 'HTTP ' + r.status), { status: r.status, code: j && j.error && j.error.code });
    return j;
  }
  throw new Error('Microsoft 365 is busy. Try again in a minute.');
}

export async function graphBytes(path) {
  const url = path.startsWith('http') ? path : GRAPH + path;
  return nativeGetBytes(url, { Authorization: 'Bearer ' + (await token()) });
}
