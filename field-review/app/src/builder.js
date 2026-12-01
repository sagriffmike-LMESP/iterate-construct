// Builder (Windows): upload files -> engine reads them -> check & fix in grids -> build the package.
import { api, engineUrl } from './engine.js';
import { grid } from './grid.js';
import { pickFiles, pickFolder, saveFile } from './host.js';
import { getSettings, setSettings, spConfigured } from './settings.js';
import { account } from './graph.js';
import { publishPackage } from './sp.js';
import { importPackage } from './store.js';
import { $, $$, confirmBox, esc, modal, progressBox, toast, when } from './ui.js';

const SLOT_INFO = {
  drawings: { t: 'Architectural drawings', p: 'Issued for Coordination / IFC set – one PDF, one page per sheet. Required.', accept: '.pdf', req: true },
  rfs: { t: 'Room Finish Schedule', p: 'Spec 09 06 00 – the latest revision (R1, R2…). PDF or Excel.', accept: '.pdf,.xlsx,.xlsm,.csv' },
  doors: { t: 'Door Schedule', p: 'Spec 08 06 10, or the door schedule sheets from the drawings.', accept: '.pdf,.xlsx,.xlsm,.csv' },
  hw: { t: 'Hardware Groups', p: 'Spec 08 71 00 / 08 71 02 hardware sets.', accept: '.pdf,.xlsx,.docx' },
  seq: { t: 'Sequence / ILST tracker', p: 'Optional. Doors with a normal sequence of operation show green.', accept: '.pdf,.xlsx,.xlsm,.csv' },
  fsr: { t: 'Latest door hardware FSR', p: 'Optional. Each FSR item becomes an open item on its door or room.', accept: '.pdf,.docx' },
  review: { t: 'Review notes', p: 'Optional. Marked-up schedule or notes – matched to the FSR items.', accept: '.pdf,.xlsx,.xlsm,.csv,.docx' },
};
const SERIES = ['Life safety', 'Crawlspace, key & roof plans', 'Floor plans', 'Reflected ceiling plans', 'Elevations, sections & window types',
  'Wall sections & plan details', 'Stairs & elevators', 'Enlarged floor plans', 'Interior elevations', 'Millwork, finishes & furniture', 'Other'];
const KINDS = [['def', 'Deficiency'], ['mis', 'Missing hardware'], ['inc', 'Incomplete work'], ['dmg', 'Damage'], ['act', 'Action item'], ['note', 'Note'], ['cond', 'Condition record']];
const WARN_LABEL = {
  roomsWithoutTag: 'Scheduled rooms with no room tag on any drawing', doorsNotOnPlans: 'Doors not found on the floor plans',
  doorsOnRoomTag: 'Doors placed on their room tag (no door tag found)', hardwareMismatch: 'Door schedule group differs from the hardware sets',
  doorInSeveralGroups: 'Doors listed in more than one hardware group', doorMissingFromHardware: 'Doors missing from the hardware sets',
  doorMissingFromSchedule: 'Doors in the hardware sets but not the door schedule', itemsWithoutLocation: 'Report items with no door or room (left out)',
  duplicateTags: 'Room numbers tagged many times (check for door tags picked up as rooms)',
};

export async function builder(main, jobId, nav) {
  let job = null;
  try {
    if (jobId) job = await api(`/api/jobs/${jobId}`);
  } catch (e) { toast(e.message); }
  if (!job) return start(main, nav);
  route(main, job, nav);
}

function route(main, job, nav) {
  nav.title(job.project.name || 'New project', 'Field Review');
  history.replaceState(null, '', '#builder/' + job.id);
  if (job.state === 'analyzing' || job.state === 'building') return progress(main, job, nav);
  if (job.state === 'review') return review(main, job, nav);
  if (job.state === 'done') return done(main, job, nav);
  return files(main, job, nav);
}

const stepsBar = (n) => `<div class="steps">${['1 Files', '2 Read', '3 Check', '4 Package'].map((t, i) => `<span class="step ${i === n ? 'on' : i < n ? 'done' : ''}">${t}</span>`).join('')}</div>`;

async function start(main, nav) {
  main.innerHTML = `<p class="empty">Starting the generator engine…</p>`;
  let jobs = [];
  try { jobs = await api('/api/jobs'); }
  catch (e) { main.innerHTML = `<div class="note err">${esc(e.message)}</div>`; return; }
  const recent = jobs.filter((j) => j.project && j.project.name);
  if (!recent.length) return newJob(main, nav);
  main.innerHTML = `${stepsBar(0)}<div class="row"><button class="btn primary" id="nj">Start a new project</button></div>
    <h2>Recent builds on this computer</h2><div class="cards">${recent.map((j) => `<div class="card proj"><h3>${esc(j.project.name)}</h3>
      <div class="meta">${esc((j.project.key || '').toUpperCase())} · ${esc(j.stage || j.state)} · ${esc(when(j.created))}</div>
      <div class="acts"><button class="btn primary" data-j="${j.id}">Continue</button><button class="btn danger" data-d="${j.id}">Delete</button></div></div>`).join('')}</div>`;
  $('#nj').onclick = () => newJob(main, nav);
  $$('[data-j]').forEach((b) => (b.onclick = async () => route(main, await api('/api/jobs/' + b.dataset.j), nav)));
  $$('[data-d]').forEach((b) => (b.onclick = async () => { if (await confirmBox('Delete this build and its working files?', 'Delete', true)) { await api('/api/jobs/' + b.dataset.d, { method: 'DELETE' }); start(main, nav); } }));
}

async function newJob(main, nav) {
  const job = await api('/api/jobs', { method: 'POST', body: { project: {} } });
  route(main, job, nav);
}

// ---------- step 1: files ----------
function files(main, job, nav) {
  const p = job.project || {};
  const ready = () => (job.files.drawings || []).length && $('#pName').value.trim();
  main.innerHTML = `${stepsBar(0)}
    <div class="card" style="margin-bottom:14px"><div class="form2">
      <label class="f"><span>Project name *</span><input class="in" id="pName" value="${esc(p.name || '')}" placeholder="Boundary Health Centre"></label>
      <label class="f"><span>Short name (page title)</span><input class="in" id="pShort" value="${esc(p.short || '')}" placeholder="Boundary"></label>
      <label class="f"><span>Project key</span><input class="in" id="pKey" value="${esc(p.key || '')}" placeholder="bhc" maxlength="8"><small>Short and lowercase. Keeps each project's data separate – never change it after go-live.</small></label>
      <label class="f"><span>Job number</span><input class="in" id="pJob" value="${esc(p.job || '')}" placeholder="2130A"><small>Used in file names.</small></label>
    </div></div>
    <div class="slots">${Object.entries(SLOT_INFO).map(([k, s]) => `<div class="slot${s.req ? ' req' : ''}" data-slot="${k}">
      <h4>${esc(s.t)}</h4><p>${esc(s.p)}</p><ul>${(job.files[k] || []).map((f) => `<li><span title="${esc(f.name)}">${esc(f.name)}</span><small>${(f.size / 1048576).toFixed(1)} MB</small><button data-rm="${esc(f.name)}" aria-label="Remove">✕</button></li>`).join('')}</ul>
      <button class="btn sm" data-add="${k}">Choose file${k === 'drawings' ? '' : 's'}…</button> <small style="color:var(--mut)">or drop here</small></div>`).join('')}</div>
    ${getSettings().apiKey ? '' : `<div class="note" style="margin-top:14px">Add a Claude API key in Settings to read the spec documents. Without it only the drawings are processed.</div>`}
    <div class="row" style="margin-top:16px"><span class="grow"></span><button class="btn primary" id="go" disabled>Read the files</button></div>`;
  const saveProj = () => api(`/api/jobs/${job.id}`, { method: 'PUT', body: { project: proj() } }).then((j) => (job = j)).catch(() => {});
  const proj = () => ({ name: $('#pName').value.trim(), short: $('#pShort').value.trim(), key: $('#pKey').value.trim().toLowerCase(), job: $('#pJob').value.trim() });
  const upd = () => { $('#go').disabled = !ready(); };
  ['#pName', '#pShort', '#pKey', '#pJob'].forEach((s) => ($(s).onchange = () => { saveProj(); upd(); }));
  $('#pName').oninput = upd;
  upd();
  async function upload(slot, list) {
    if (slot === 'drawings') list = list.slice(0, 1);
    const pb = progressBox('Adding files');
    try {
      for (const [n, f] of list.entries()) {
        pb.set(`${f.name} (${n + 1} of ${list.length})`, n, list.length);
        job = await api(`/api/jobs/${job.id}/files/${slot}?name=${encodeURIComponent(f.name)}`, { method: 'PUT', body: f });
      }
    } catch (e) { toast(e.message, 6000); }
    pb.close();
    await saveProj();
    files(main, job, nav);
  }
  $$('[data-add]').forEach((b) => (b.onclick = async () => { const s = b.dataset.add; const l = await pickFiles({ accept: SLOT_INFO[s].accept, multiple: s !== 'drawings' }); if (l.length) upload(s, l); }));
  $$('[data-rm]').forEach((b) => (b.onclick = async () => { const s = b.closest('[data-slot]').dataset.slot; job = await api(`/api/jobs/${job.id}/files/${s}/${encodeURIComponent(b.dataset.rm)}`, { method: 'DELETE' }); files(main, job, nav); }));
  $$('[data-slot]').forEach((el) => {
    el.ondragover = (e) => { e.preventDefault(); el.classList.add('drag'); };
    el.ondragleave = () => el.classList.remove('drag');
    el.ondrop = (e) => { e.preventDefault(); el.classList.remove('drag'); const l = [...e.dataTransfer.files]; if (l.length) upload(el.dataset.slot, l); };
  });
  $('#go').onclick = async () => {
    await saveProj();
    const s = getSettings();
    try {
      job = await api(`/api/jobs/${job.id}/analyze`, { method: 'POST', body: { project: proj(), apiKey: s.apiKey, model: s.model } });
      progress(main, job, nav);
    } catch (e) { toast(e.message, 6000); }
  };
}

// ---------- step 2/4: progress ----------
function progress(main, job, nav) {
  const building = job.state === 'building';
  main.innerHTML = `${stepsBar(building ? 3 : 1)}<div class="card"><h3 id="st" style="margin:0 0 10px">${esc(job.stage || 'Working…')}</h3>
    <div class="bar"><i id="pb"></i></div><p style="color:var(--mut);font-size:14px">${building ? 'Placing room tags and doors, linking drawings and writing the package.' : 'Reading the drawing set and the specs. Large sets take several minutes – you can leave this screen and come back.'}</p>
    <div class="log" id="log"></div></div>`;
  let stop = false;
  const tick = async () => {
    if (stop || !document.body.contains($('#log'))) return;
    try { job = await api('/api/jobs/' + job.id); } catch { setTimeout(tick, 2000); return; }
    $('#st').textContent = job.stage || job.state;
    $('#pb').style.width = (job.pct || 0) + '%';
    const lg = $('#log');
    lg.textContent = job.log.map(([t, m]) => new Date(t).toLocaleTimeString() + '  ' + m).join('\n');
    lg.scrollTop = lg.scrollHeight;
    if (job.state === 'error') {
      stop = true;
      $('#st').insertAdjacentHTML('afterend', `<div class="note err" style="margin-bottom:10px">${esc(job.error)}</div><div class="row" style="margin-bottom:10px"><button class="btn" id="back">Back to files</button>${job.outputs && 0 ? '' : ''}</div>`);
      $('#back').onclick = () => files(main, job, nav);
      return;
    }
    if (job.state === 'review' || job.state === 'done') { stop = true; return route(main, job, nav); }
    setTimeout(tick, 1000);
  };
  tick();
}

// ---------- step 3: review ----------
async function review(main, job, nav) {
  main.innerHTML = '<p class="empty">Loading…</p>';
  const R = await api(`/api/jobs/${job.id}/review`);
  // rows for the grids
  const roomRows = R.order.map((k) => ({ num: k, ...R.rooms[k], c: [...(R.rooms[k].c || Array(13).fill(''))] }));
  for (const k of Object.keys(R.rooms)) if (!R.order.includes(k)) roomRows.push({ num: k, ...R.rooms[k] });
  const groupRows = Object.entries(R.groups).map(([k, g]) => ({ group: k, ...g }));
  let dirty = false, tab = 'sheets';
  const mark = () => { dirty = true; $('#save').disabled = false; };
  const counts = () => ({ sheets: R.sheets.filter((s) => s.include).length, rooms: roomRows.length, doors: R.doors.length, hw: groupRows.length, items: R.seeds.length });

  function collect() {
    const rooms = {}, order = [];
    for (const r of roomRows) { const k = String(r.num || '').trim().toUpperCase(); if (!k || rooms[k]) continue; rooms[k] = { n: r.n || '', h: r.h || '', p: r.p || 0, c: r.c }; order.push(k); }
    const groups = {};
    for (const g of groupRows) { const k = String(g.group || '').trim(); if (k) groups[k] = { p: g.p || '', i: g.i || [], n: g.n || [], d: g.d || [] }; }
    const listing = {};
    for (const [k, g] of Object.entries(groups)) for (const d of g.d) (listing[d] ||= []).push(k);
    for (const d of R.doors) { d.id = String(d.id || '').trim().toUpperCase(); d.hs = listing[d.id] || []; }
    return { ...R, rooms, order, groups, doors: R.doors.filter((d) => d.id) };
  }
  async function save() {
    await api(`/api/jobs/${job.id}/review`, { method: 'PUT', body: collect() });
    dirty = false; $('#save').disabled = true; toast('Saved');
  }

  main.innerHTML = `${stepsBar(2)}<div class="row" style="margin-bottom:12px"><div class="tabsbar grow" id="tabs"></div>
    <button class="btn" id="back2">Back to files</button><button class="btn" id="save" disabled>Save changes</button><button class="btn primary" id="build">Build package</button></div>
    <div id="pane"></div>`;
  const TABS = [['sheets', 'Drawings'], ['rooms', 'Rooms & finishes'], ['doors', 'Doors'], ['hw', 'Hardware groups'], ['items', 'FSR items'], ['labels', 'Labels']];
  const drawTabs = () => { const c = counts(); $('#tabs').innerHTML = TABS.map(([k, l]) => `<button class="${k === tab ? 'on' : ''}" data-t="${k}">${l}${c[k] != null ? `<small>${c[k]}</small>` : ''}</button>`).join(''); $$('[data-t]').forEach((b) => (b.onclick = () => { tab = b.dataset.t; drawTabs(); pane(); })); };
  const sheetUrl = {};
  async function pane() {
    const el = $('#pane');
    if (tab === 'sheets') {
      grid(el, { rows: R.sheets, onChange: (r, c) => { mark(); if (c && c.key === 'include') drawTabs(); }, rowClass: (r) => (r.include ? '' : 'off'),
        note: 'The main floor plans (and crawlspace/roof) need a <b>Floor</b> name – they become the quick tabs, in level order. Untick drawings to leave them out. Never change sheet order or floors after the page is in use.',
        columns: [
          { key: 'include', label: 'Use', type: 'check' },
          { key: 'i', label: 'Page', type: 'ro', get: (r) => r.i + 1 },
          { key: 'num', label: 'Sheet', w: 90 }, { key: 'title', label: 'Title', w: 340 },
          { key: 'ser', label: 'Series', type: 'select', options: SERIES, w: 230 },
          { key: 'floor', label: 'Floor (quick tab)', w: 140 }, { key: 'part', label: 'Part', w: 60 },
          { key: 'ceil', label: 'Ceiling plan', type: 'check' },
          { key: 'pv', label: '', type: 'ro', html: (r) => `<button class="btn sm" data-pv="${r.i}">View</button>` },
        ] });
      el.onclick = async (e) => { const b = e.target.closest('[data-pv]'); if (!b) return; const i = b.dataset.pv; sheetUrl[i] ||= await engineUrl(`/api/jobs/${job.id}/sheet/${i}.png`); modal(`<h3>Page ${+i + 1}</h3><img class="thumb" src="${sheetUrl[i]}" alt=""><div class="row" style="justify-content:flex-end;margin-top:10px"><button class="btn" data-close>Close</button></div>`, { big: true }); };
    } else if (tab === 'rooms') {
      $('#pane').onclick = null;
      const ci = (n) => ({ get: (r) => r.c[n], set: (r, v) => { r.c[n] = v; } });
      const L = ['Floor', 'Floor 2', 'Base', 'Base 2', 'N', 'N 2', 'E', 'E 2', 'S', 'S 2', 'W', 'W 2', 'Remarks'];
      grid(el, { rows: roomRows, onChange: mark, canDelete: true, addRow: () => ({ num: '', n: '', h: '', p: 0, c: Array(13).fill('') }),
        note: 'Room numbers here are the valid set used to find room tags on the drawings.',
        columns: [{ key: 'num', label: 'Room', w: 90 }, { key: 'n', label: 'Name', w: 200 }, ...L.map((l, n) => ({ key: 'c' + n, label: l, w: n === 12 ? 160 : 70, ...ci(n) })), { key: 'h', label: 'Heading / note', w: 260 }] });
    } else if (tab === 'doors') {
      const si = (n) => ({ get: (r) => r.sched[n], set: (r, v) => { r.sched[n] = v; } });
      const L = ['Width', 'Height', 'Thk', 'Door type', 'Door fin.', 'Door style', 'Door prot.', 'Frame type', 'Frame fin.', 'Frame style', 'Frame prot.', 'Fire rating'];
      grid(el, { rows: R.doors, onChange: mark, canDelete: true, addRow: () => ({ id: '', room: '', sched: Array(12).fill(''), shw: '', hs: [], rm: '', adoSched: false, soo: '' }),
        note: 'Hardware group = the group in the door schedule. The groups that list each door come from the Hardware groups tab.',
        columns: [{ key: 'id', label: 'Door', w: 90 }, { key: 'room', label: 'Room name', w: 170 }, ...L.map((l, n) => ({ key: 's' + n, label: l, w: 72, ...si(n) })),
          { key: 'shw', label: 'HW group', w: 80 }, { key: 'hs', label: 'Listed in', type: 'ro', get: (r) => (r.hs || []).join(', ') },
          { key: 'adoSched', label: 'ADO', type: 'check' }, { key: 'rm', label: 'Remarks', w: 140 }, { key: 'soo', label: 'Sequence of operation', type: 'area', w: 320 }] });
    } else if (tab === 'hw') {
      grid(el, { rows: groupRows, onChange: mark, canDelete: true, pageSize: 40, addRow: () => ({ group: '', p: 'Provide each SGL door(s) with the following:', i: [], n: [], d: [] }),
        note: 'Items: one per line as <code>qty | unit | description | catalogue no. | finish | manufacturer | E</code> (E = electrified).',
        columns: [{ key: 'group', label: 'Group', w: 70 }, { key: 'p', label: '“Provide each…” line', type: 'area', w: 220 },
          { key: 'items', label: 'Items', type: 'area', w: 560, get: (g) => g.i.map((it) => [it[0], it[1], it[2], it[3], it[4], it[5], it[6] ? 'E' : ''].join(' | ')).join('\n'),
            set: (g, v) => { g.i = v.split('\n').filter((l) => l.trim()).map((l) => { const a = l.split('|').map((x) => x.trim()); return [a[0] || '', a[1] || '', a[2] || '', a[3] || '', a[4] || '', a[5] || '', /^e/i.test(a[6] || '') ? 1 : 0]; }); } },
          { key: 'ops', label: 'Operation notes', type: 'area', w: 260, get: (g) => g.n.join('\n'), set: (g, v) => { g.n = v.split('\n').filter((l) => l.trim()); } },
          { key: 'doors', label: 'Doors', type: 'area', w: 200, get: (g) => g.d.join(', '), set: (g, v) => { g.d = v.split(/[,\s]+/).map((x) => x.trim().toUpperCase()).filter(Boolean); } }] });
    } else if (tab === 'items') {
      grid(el, { rows: R.seeds, onChange: mark, canDelete: true, addRow: () => ({ id: 'm' + Date.now().toString(36), door: '', room: '', hw: '', kind: 'def', text: '', act: '', status: 'open', src: R.project.fsrShort || 'FSR', at: Date.now(), by: '', rv: [] }),
        note: 'One item per FSR observation. Door items sit on the door; room items on the room.',
        columns: [{ key: 'src', label: 'Source', w: 170 }, { key: 'door', label: 'Door', w: 90 }, { key: 'room', label: 'Room', w: 90 },
          { key: 'kind', label: 'Kind', type: 'select', options: KINDS, w: 160 }, { key: 'text', label: 'Observation', type: 'area', w: 380 },
          { key: 'act', label: 'Action required', type: 'area', w: 280 }, { key: 'status', label: 'Status', type: 'select', options: ['open', 'closed'], w: 90 },
          { key: 'rv', label: 'Review notes', type: 'ro', get: (r) => (r.rv || []).length || '' }] });
    } else {
      const P = R.project, S = R.src;
      const f = (obj, k, l, hint = '') => `<label class="f"><span>${l}</span><input class="in" data-o="${obj}" data-k="${k}" value="${esc((obj === 'p' ? P : S)[k] || '')}">${hint ? `<small>${hint}</small>` : ''}</label>`;
      el.innerHTML = `<div class="card"><div class="form2">${f('p', 'name', 'Project name')}${f('p', 'key', 'Project key', 'Lowercase, never change after go-live')}
        ${f('p', 'fsrShort', 'FSR short label', 'e.g. FSR No. 94 – used for the FSR filter')}${f('p', 'seqName', 'Sequence name', 'e.g. ILST')}
        ${f('p', 'seqSource', 'Sequence source')}${f('p', 'rfsLabel', 'Finish schedule label')}${f('p', 'doorSchedLabel', 'Door schedule label')}</div>
        <h2>Sources (shown in the viewer)</h2><div class="form2">${f('s', 'drawings', 'Drawings')}${f('s', 'rfs', 'Room finish schedule')}${f('s', 'fsr', 'FSR')}${f('s', 'review', 'Other sources')}</div></div>`;
      $$('[data-o]', el).forEach((i) => (i.oninput = () => { (i.dataset.o === 'p' ? P : S)[i.dataset.k] = i.value; mark(); }));
    }
  }
  drawTabs(); pane();
  $('#save').onclick = () => save().catch((e) => toast(e.message));
  $('#back2').onclick = async () => { if (dirty) await save(); files(main, { ...job, state: 'new' }, nav); };
  $('#build').onclick = async () => {
    try {
      await save();
      job = await api(`/api/jobs/${job.id}/build`, { method: 'POST', body: { short: job.project.short || '' } });
      progress(main, job, nav);
    } catch (e) { toast(e.message, 6000); }
  };
}

// ---------- step 4: done ----------
async function done(main, job, nav) {
  const w = await (await api(`/api/jobs/${job.id}/warnings`, { raw: true })).json().catch(() => ({}));
  const o = job.outputs || {};
  const key = (job.project.key || '').toUpperCase();
  const stamp = new Date().toISOString().slice(0, 10);
  const sp = spConfigured() && account();
  main.innerHTML = `${stepsBar(4)}<div class="card"><h3 style="margin:0 0 6px">Package ready – ${esc(job.project.name)}</h3>
    <p style="color:var(--mut);margin:0 0 14px">${o.manifest ? `${o.manifest.sheets} drawings · ${o.manifest.rooms} rooms · ${o.manifest.doors} doors` : ''}</p>
    <div class="row">
      <button class="btn primary" id="open">Open in Field Review</button>
      ${sp ? '<button class="btn" id="pub">Publish to SharePoint</button>' : ''}
      <button class="btn" id="folder">Save to project folder…</button>
      <button class="btn" id="off">Save offline copy (.html)</button>
      <button class="btn" id="pkg">Save package file (.frpkg)</button>
      <button class="btn" id="edit">Back to checking</button></div>
    ${sp ? '' : '<p class="empty" style="font-size:14px">Set up SharePoint in Settings to share the project with the team and sync items between devices.</p>'}</div>
    <h2>Check these</h2><div class="warnlist">${Object.entries(w).filter(([, v]) => v.length).map(([k, v]) => `<details><summary>${esc(WARN_LABEL[k] || k)} <span class="badge warn">${v.length}</span></summary><div class="ids">${v.map(esc).join(', ')}</div></details>`).join('') || '<p class="empty">Nothing to check – every scheduled room has a tag and every door was placed.</p>'}</div>`;
  const pkgBlob = async () => (await api(`/api/jobs/${job.id}/out/package.frpkg`, { raw: true })).blob();
  const toLibrary = async () => { const pb = progressBox('Adding to Field Review'); pb.set('Copying drawings…'); try { return await importPackage(await pkgBlob()); } finally { pb.close(); } };
  $('#open').onclick = async () => { try { const p = await toLibrary(); nav.openViewer(p); } catch (e) { toast(e.message); } };
  $('#pub') && ($('#pub').onclick = async () => {
    try {
      const p = await toLibrary();
      const pb = progressBox('Publishing to SharePoint');
      try { await publishPackage(p.key, (n, t) => pb.set(`Uploading ${n} of ${t}`, n, t)); } finally { pb.close(); }
      toast('Published. The team can open it from SharePoint.');
    } catch (e) { toast(e.message, 6000); }
  });
  $('#folder').onclick = async () => {
    const f = await pickFolder('Choose the project CA field review folder');
    if (!f) return;
    setSettings({ saveFolder: f });
    try { const r = await api(`/api/jobs/${job.id}/save-to`, { method: 'POST', body: { folder: f, stamp } }); toast('Saved to ' + f); console.log(r); }
    catch (e) { toast(e.message, 6000); }
  };
  $('#off').onclick = async () => { const b = await (await api(`/api/jobs/${job.id}/out/offline.html`, { raw: true })).blob(); await saveFile(`${job.project.job || key} - ${key} - Field Review - Offline Copy (${stamp}).html`, b); };
  $('#pkg').onclick = async () => saveFile(`${job.project.job || key} - ${key} - Field Review (${stamp}).frpkg`, await pkgBlob());
  $('#edit').onclick = () => review(main, job, nav);
}
