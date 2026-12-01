import './app.css';
import { account, signIn, signOut } from './graph.js';
import { canBuild, pickFiles, platform, saveFile } from './host.js';
import { getSettings, setSettings, spConfigured } from './settings.js';
import { downloadPackage, listRemoteProjects, publishPackage, remoteManifest } from './sp.js';
import { deleteProject, exportPackage, importPackage, listProjects } from './store.js';
import { $, $$, confirmBox, esc, icon, modal, progressBox, toast, when } from './ui.js';

const main = $('#main');
const views = {};
let current = null;

export function go(view, arg) {
  current = { view, arg };
  history.replaceState(null, '', '#' + view + (arg ? '/' + encodeURIComponent(arg) : ''));
  $('#hBack').hidden = view === 'home';
  main.className = view === 'builder' ? 'wide' : '';
  window.scrollTo(0, 0);
  views[view](arg);
}
$('#hBack').onclick = () => go('home');
$('#hSettings').onclick = () => go('settings');

const title = (t, crumb) => { $('#hTitle').innerHTML = crumb ? `<span class="crumb">${esc(crumb)} ›</span> ${esc(t)}` : esc(t); };

export function openViewer(p) {
  location.href = `./viewer.html?p=${encodeURIComponent(p.key)}&n=${encodeURIComponent(p.name)}`;
}

// ---------------- home ----------------
views.home = async () => {
  title('Field Review');
  const s = getSettings();
  const projects = await listProjects();
  const sp = spConfigured(s), acct = account();
  let h = '';
  if (sp && !acct) h += `<div class="note info" style="margin-bottom:14px">Sign in to Microsoft 365 so items and photos sync with the team through SharePoint. <button class="btn sm primary" id="signin" style="margin-left:8px">Sign in</button></div>`;
  if (!s.name) h += `<div class="note" style="margin-bottom:14px">Add your name in <a href="#" id="toSet">Settings</a> – it is shown on the items you log.</div>`;
  h += `<div class="row" style="margin-bottom:6px">
    ${canBuild() ? `<button class="btn primary" id="newP">${icon.plus}New project from files</button>` : ''}
    ${sp && acct ? `<button class="btn" id="fromSp">${icon.cloud}Open from SharePoint</button>` : ''}
    <button class="btn" id="imp">${icon.open}Import package file</button></div>`;
  if (!canBuild()) h += `<p class="empty" style="padding:6px 2px">New projects are built in the Field Review app for Windows. Open them here from SharePoint or from a package file (.frpkg).</p>`;
  h += `<h2>Projects on this device</h2>`;
  if (!projects.length) h += `<div class="card empty">No projects yet. ${canBuild() ? 'Build one from the drawings and specs, or import' : 'Import'} a package file${sp ? ', or open one from SharePoint' : ''}.</div>`;
  else h += `<div class="cards">${projects.map((p) => card(p)).join('')}</div>`;
  main.innerHTML = h;
  $('#signin') && ($('#signin').onclick = () => doSignIn().then(() => go('home')).catch((e) => toast(e.message)));
  $('#toSet') && ($('#toSet').onclick = (e) => { e.preventDefault(); go('settings'); });
  $('#newP') && ($('#newP').onclick = () => go('builder'));
  $('#imp').onclick = async () => {
    const [f] = await pickFiles({ accept: '.frpkg,.zip,application/zip' });
    if (!f) return;
    const pb = progressBox('Importing ' + f.name); pb.set('Reading package…');
    try { const p = await importPackage(f); pb.close(); toast('Imported ' + p.name); go('home'); }
    catch (e) { pb.close(); toast(e.message); }
  };
  $('#fromSp') && ($('#fromSp').onclick = remoteDialog);
  $$('[data-open]').forEach((b) => (b.onclick = () => openViewer(projects.find((p) => p.key === b.dataset.open))));
  $$('[data-more]').forEach((b) => (b.onclick = () => moreMenu(projects.find((p) => p.key === b.dataset.more))));
  // quietly check SharePoint for newer packages
  if (sp && acct) for (const p of projects.filter((x) => x.source && x.source.type === 'sharepoint')) {
    remoteManifest(p.key).then((m) => { if (m && m.made > (p.made || 0)) { const el = $(`[data-upd="${p.key}"]`); if (el) el.innerHTML = '<span class="badge warn">Update on SharePoint</span>'; } }).catch(() => {});
  }
};

function card(p) {
  const src = p.source && p.source.type === 'sharepoint'
    ? `<span class="badge sp">SharePoint${account() ? ' · syncing' : ' · sign in to sync'}</span>`
    : '<span class="badge">This device only</span>';
  return `<div class="card proj"><h3>${esc(p.name)}</h3>
    <div class="meta">${esc(p.key.toUpperCase())} · ${p.sheets} drawings · ${p.rooms} rooms · ${p.doors} doors<br>Package built ${esc(when(p.made))}</div>
    <div style="margin-top:8px">${src} <span data-upd="${esc(p.key)}"></span></div>
    <div class="acts"><button class="btn primary" data-open="${esc(p.key)}">Open</button><button class="btn" data-more="${esc(p.key)}">More…</button></div></div>`;
}

function moreMenu(p) {
  const sp = spConfigured() && account();
  const linked = p.source && p.source.type === 'sharepoint';
  const { el, close } = modal(`<h3>${esc(p.name)}</h3><div style="display:grid;gap:8px">
    ${sp && linked ? `<button class="btn" id="mUpd">${icon.down}Get the latest package from SharePoint</button>` : ''}
    ${sp ? `<button class="btn" id="mPub">${icon.up}${linked ? 'Publish this package to SharePoint again' : 'Publish to SharePoint (turns on team sync)'}</button>` : ''}
    <button class="btn" id="mExp">${icon.file}Save package file (.frpkg)</button>
    <button class="btn danger" id="mDel">Remove from this device</button>
    <button class="btn" data-close>Close</button></div>
    <p class="empty" style="font-size:14px">Items and photos are not in the package file: they sync through SharePoint, or move between devices with Share &amp; offline in the viewer.</p>`);
  $('#mUpd', el) && ($('#mUpd', el).onclick = async () => { close(); await withProgress('Downloading ' + p.name, (cb) => downloadPackage(p.key, cb)); go('home'); });
  $('#mPub', el) && ($('#mPub', el).onclick = async () => { close(); await withProgress('Publishing ' + p.name, (cb) => publishPackage(p.key, cb)); toast('Published to SharePoint'); go('home'); });
  $('#mExp', el).onclick = async () => { close(); const pb = progressBox('Packing ' + p.name); pb.set('Packing drawings…'); try { const b = await exportPackage(p.key); pb.close(); await saveFile(`${p.key.toUpperCase()} Field Review.frpkg`, b); } catch (e) { pb.close(); toast(e.message); } };
  $('#mDel', el).onclick = async () => { close(); if (await confirmBox(`Remove <b>${esc(p.name)}</b> from this device? Items that have not synced or been exported from this device will be lost.`, 'Remove', true)) { await deleteProject(p.key); go('home'); } };
}

async function withProgress(t, fn) {
  const pb = progressBox(t);
  try { return await fn((n, total) => pb.set(`${n} of ${total}`, n, total)); }
  catch (e) { toast(e.message, 6000); throw e; }
  finally { pb.close(); }
}

async function remoteDialog() {
  const { el, close } = modal(`<h3>Projects on SharePoint</h3><div id="rl" class="empty">Loading…</div><div class="row" style="justify-content:flex-end"><button class="btn" data-close>Close</button></div>`);
  try {
    const list = await listRemoteProjects();
    const local = new Map((await listProjects()).map((p) => [p.key, p]));
    $('#rl', el).className = '';
    $('#rl', el).innerHTML = list.length ? list.map((m) => `<div class="card" style="margin-bottom:8px"><b>${esc(m.name)}</b>
      <div class="meta" style="color:var(--mut);font-size:14px">${esc(m.key.toUpperCase())} · ${m.sheets} drawings · published ${esc(when(m.published || m.made))}${m.by ? ' by ' + esc(m.by) : ''}</div>
      <div class="row" style="margin-top:8px"><button class="btn sm primary" data-dl="${esc(m.key)}">${local.has(m.key) ? 'Update on this device' : 'Download to this device'}</button></div></div>`).join('')
      : `<p class="empty">No projects in “${esc(getSettings().root)}” yet. Publish one from the Windows app.</p>`;
    $$('[data-dl]', el).forEach((b) => (b.onclick = async () => { close(); await withProgress('Downloading', (cb) => downloadPackage(b.dataset.dl, cb)); toast('Ready to open'); go('home'); }));
  } catch (e) { $('#rl', el).textContent = e.message; }
}

async function doSignIn() {
  let cancelled = false;
  const { el, close } = modal(`<h3>Sign in to Microsoft 365</h3><p id="si">Starting…</p><div class="row" style="justify-content:flex-end"><button class="btn" data-close>Cancel</button></div>`, { onClose: () => { cancelled = true; } });
  try {
    const t = await signIn((d) => {
      $('#si', el).innerHTML = `On this or any device, open <a href="${esc(d.verification_uri)}" target="_blank" rel="noopener"><b>${esc(d.verification_uri)}</b></a> and enter this code:<div class="code">${esc(d.user_code)}</div><span style="color:var(--mut)">Waiting for you to finish signing in…</span>`;
    }, () => cancelled);
    close();
    if (!getSettings().name && t.name) setSettings({ name: t.name });
    toast('Signed in as ' + (t.name || t.user));
    return t;
  } catch (e) { if (!cancelled) { close(); } throw e; }
}

// ---------------- settings ----------------
views.settings = () => {
  title('Settings', 'Field Review');
  const s = getSettings(), a = account();
  main.innerHTML = `
  <h2>You</h2><div class="card"><label class="f"><span>Your name</span><input class="in" data-k="name" value="${esc(s.name)}" autocomplete="name"><small>Shown on the items you log.</small></label></div>
  <h2>Microsoft 365 and SharePoint (team sync)</h2><div class="card">
    <div class="form2">
      <label class="f"><span>SharePoint site</span><input class="in" data-k="siteUrl" value="${esc(s.siteUrl)}" placeholder="https://yourfirm.sharepoint.com/sites/Projects"></label>
      <label class="f"><span>Document library</span><input class="in" data-k="library" value="${esc(s.library)}" placeholder="Documents"></label>
      <label class="f"><span>Folder for Field Review projects</span><input class="in" data-k="root" value="${esc(s.root)}"></label>
      <label class="f"><span>App (client) ID</span><input class="in" data-k="clientId" value="${esc(s.clientId)}" placeholder="from your IT's app registration"><small>See README → “Microsoft 365 setup”.</small></label>
      <label class="f"><span>Tenant</span><input class="in" data-k="tenant" value="${esc(s.tenant)}" placeholder="organizations or yourfirm.onmicrosoft.com"></label>
    </div>
    <div class="row">${a ? `<span>Signed in as <b>${esc(a.name || a.user)}</b></span><button class="btn sm" id="so">Sign out</button><button class="btn sm" id="test">Test connection</button>` : `<button class="btn primary" id="si" ${spConfigured(s) ? '' : 'disabled'}>Sign in</button>`}</div>
    <p id="testOut" class="empty" style="padding:8px 0 0"></p></div>
  ${platform() === 'windows' || canBuild() ? `<h2>Builder (Windows)</h2><div class="card">
    <label class="f"><span>Claude API key</span><input class="in" type="password" data-k="apiKey" value="${esc(s.apiKey)}" placeholder="sk-ant-…" autocomplete="off"><small>Used only to read the spec documents (finish schedule, door schedule, hardware groups, FSR). Kept on this computer. Get one at console.anthropic.com.</small></label>
    <label class="f"><span>Claude model</span><input class="in" data-k="model" value="${esc(s.model)}"></label>
    <label class="f"><span>Default save folder</span><input class="in" data-k="saveFolder" value="${esc(s.saveFolder)}" placeholder="L:\\2026"><small>Where “Save to project folder” starts.</small></label></div>` : ''}
  <h2>About</h2><div class="card meta" style="color:var(--mut)">Field Review ${esc(import.meta.env.VITE_APP_VERSION || '0.1.0')} · ${esc(platform())}</div>`;
  $$('[data-k]').forEach((i) => (i.onchange = () => { setSettings({ [i.dataset.k]: i.value.trim() }); if (['siteUrl', 'library', 'clientId', 'tenant'].includes(i.dataset.k)) localStorage.removeItem('fr-sp-drive'); toast('Saved'); if (i.dataset.k === 'clientId' || i.dataset.k === 'siteUrl') views.settings(); }));
  $('#si') && ($('#si').onclick = () => doSignIn().then(() => views.settings()).catch((e) => toast(e.message, 6000)));
  $('#so') && ($('#so').onclick = () => { signOut(); views.settings(); });
  $('#test') && ($('#test').onclick = async () => {
    $('#testOut').textContent = 'Checking…';
    try { const l = await listRemoteProjects(); $('#testOut').textContent = `Connected. ${l.length} project${l.length === 1 ? '' : 's'} in “${getSettings().root}”.`; }
    catch (e) { $('#testOut').textContent = 'Could not connect: ' + e.message; }
  });
};

// ---------------- builder (Windows) ----------------
views.builder = async (jobId) => {
  title('New project', 'Field Review');
  const { builder } = await import('./builder.js');
  builder(main, jobId, { go, title, openViewer });
};

const [v, arg] = (location.hash.slice(1) || 'home').split('/');
go(views[v] ? v : 'home', arg ? decodeURIComponent(arg) : undefined);
