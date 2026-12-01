// Small editable grid: search, paging, text/area/check/select cells, add/delete rows.
import { $, $$, esc } from './ui.js';

export function grid(el, { columns, rows, onChange = () => {}, pageSize = 100, addRow, canDelete = false, rowClass = () => '', note = '' }) {
  let q = '', page = 0;
  const val = (c, r) => (c.get ? c.get(r) : r[c.key]);
  const put = (c, r, v) => { if (c.set) c.set(r, v); else r[c.key] = v; };
  const text = (r) => columns.map((c) => { const v = val(c, r); return Array.isArray(v) ? v.join(' ') : String(v ?? ''); }).join(' ').toLowerCase();

  function filtered() {
    if (!q) return rows.map((r, i) => i);
    const t = q.toLowerCase();
    return rows.map((r, i) => i).filter((i) => text(rows[i]).includes(t));
  }

  function cell(c, r, i) {
    const v = val(c, r);
    const w = c.w ? ` style="min-width:${c.w}px;width:${c.w}px"` : '';
    if (c.type === 'ro') return `<td class="ro"${w}>${c.html ? c.html(r, i) : esc(v)}</td>`;
    if (c.type === 'check') return `<td${w}><input type="checkbox" data-r="${i}" data-c="${c.key}" ${v ? 'checked' : ''} aria-label="${esc(c.label)}"></td>`;
    if (c.type === 'select') return `<td${w}><select data-r="${i}" data-c="${c.key}" aria-label="${esc(c.label)}">${c.options.map((o) => { const [k, l] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(k)}" ${String(k) === String(v ?? '') ? 'selected' : ''}>${esc(l)}</option>`; }).join('')}</select></td>`;
    if (c.type === 'area') return `<td${w}><textarea data-r="${i}" data-c="${c.key}" rows="${Math.min(8, Math.max(1, String(v ?? '').split('\n').length))}" aria-label="${esc(c.label)}">${esc(v)}</textarea></td>`;
    return `<td${w}><input type="text" data-r="${i}" data-c="${c.key}" value="${esc(v)}" aria-label="${esc(c.label)}"></td>`;
  }

  function render() {
    const idx = filtered();
    const pages = Math.max(1, Math.ceil(idx.length / pageSize));
    page = Math.min(page, pages - 1);
    const show = idx.slice(page * pageSize, page * pageSize + pageSize);
    el.innerHTML = `<div class="gridtools"><input class="in" type="search" placeholder="Search" value="${esc(q)}" id="gq">
      <span style="color:var(--mut);font-size:14px">${idx.length} of ${rows.length}</span><span class="grow"></span>
      ${addRow ? '<button class="btn sm" id="gAdd">+ Add row</button>' : ''}</div>
      ${note ? `<p class="empty" style="padding:0 2px 10px;font-size:14px">${note}</p>` : ''}
      <div class="gridwrap"><table class="grid"><thead><tr>${columns.map((c) => `<th>${esc(c.label)}</th>`).join('')}${canDelete ? '<th></th>' : ''}</tr></thead>
      <tbody>${show.map((i) => `<tr class="${rowClass(rows[i])}">${columns.map((c) => cell(c, rows[i], i)).join('')}${canDelete ? `<td><button class="btn sm danger" data-del="${i}" aria-label="Delete row" style="margin:3px">✕</button></td>` : ''}</tr>`).join('')}</tbody></table></div>
      ${pages > 1 ? `<div class="pager"><button class="btn sm" id="gPrev" ${page ? '' : 'disabled'}>‹ Prev</button> Page ${page + 1} of ${pages} <button class="btn sm" id="gNext" ${page < pages - 1 ? '' : 'disabled'}>Next ›</button></div>` : ''}`;
    const gq = $('#gq', el);
    gq.oninput = () => { q = gq.value; page = 0; const pos = gq.selectionStart; render(); const n = $('#gq', el); n.focus(); n.setSelectionRange(pos, pos); };
    $('#gPrev', el) && ($('#gPrev', el).onclick = () => { page--; render(); });
    $('#gNext', el) && ($('#gNext', el).onclick = () => { page++; render(); });
    $('#gAdd', el) && ($('#gAdd', el).onclick = () => { rows.unshift(addRow()); q = ''; page = 0; onChange(); render(); });
    $$('[data-del]', el).forEach((b) => (b.onclick = () => { rows.splice(+b.dataset.del, 1); onChange(); render(); }));
    $$('[data-c]', el).forEach((inp) => {
      const ev = inp.type === 'checkbox' || inp.tagName === 'SELECT' ? 'change' : 'input';
      inp.addEventListener(ev, () => {
        const c = columns.find((x) => x.key === inp.dataset.c);
        const r = rows[+inp.dataset.r];
        put(c, r, inp.type === 'checkbox' ? inp.checked : inp.value);
        inp.closest('tr').classList.add('changed');
        onChange(r, c);
        if (c.rerender) render();
      });
    });
  }
  render();
  return { render };
}
