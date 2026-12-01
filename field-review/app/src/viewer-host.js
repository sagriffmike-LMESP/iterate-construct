// Runs inside viewer.html in the app: feeds the Neepawa viewer its project from the device library and,
// when the project is linked to SharePoint and the person is signed in, a live sync backend.
import { account } from './graph.js';
import { saveFile } from './host.js';
import { getSettings, spConfigured } from './settings.js';
import { fetchAsset, makeClaudeShim } from './sp.js';
import { loadForViewer } from './store.js';

const H = window.__FR_HOST;
const key = new URLSearchParams(location.search).get('p');

function backButton() {
  const hdr = document.querySelector('header');
  if (!hdr || document.getElementById('frBack')) return;
  const b = document.createElement('button');
  b.id = 'frBack'; b.className = 'btn'; b.type = 'button';
  b.setAttribute('aria-label', 'All projects');
  b.innerHTML = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M15 18l-6-6 6-6"/></svg><span class="bl">Projects</span>';
  b.onclick = () => { location.href = './index.html'; };
  hdr.insertBefore(b, hdr.firstChild);
}

async function template() {
  // A clean copy of this page for the viewer's "Download offline copy": no app scripts.
  let t = await (await fetch('./viewer.html')).text();
  t = t.replace(/<script type="module"[^>]*><\/script>\s*/g, '').replace(/<link rel="modulepreload"[^>]*>\s*/g, '');
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const name = document.querySelector('meta[name="project-name"]').content;
  t = t.replace(/<meta name="project-key" content="[^"]*">/, `<meta name="project-key" content="${esc(key)}">`)
    .replace(/<meta name="project-name" content="[^"]*">/, `<meta name="project-name" content="${esc(name)}">`)
    .replace(/<title>[^<]*<\/title>/, `<title>${esc(name)} Field Review</title>`);
  return t;
}

if (H && key) {
  backButton();
  try {
    const { data, project } = await loadForViewer(key);
    const s = getSettings();
    const live = project && project.source && project.source.type === 'sharepoint' && spConfigured(s) && account();
    if (live) {
      window.claude = makeClaudeShim(key);
      H.fetchAsset = (id) => fetchAsset(key, id);
    }
    if (s.name && localStorage.getItem(key + '-name') == null) localStorage.setItem(key + '-name', JSON.stringify(s.name));
    H.save = saveFile;
    H.template = template;
    H.live = !!live;
    H._resolve({ data });
  } catch (e) {
    const el = document.getElementById('loading');
    if (el) el.innerHTML = `Could not open this project: ${String(e.message || e)}<br><br><a href="./index.html" style="color:inherit">Back to projects</a>`;
  }
}
