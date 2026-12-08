// Downloads — a file manager opened on the Downloads folder, with download progress and the OS
// "Open File – Security Warning" dialog.
import { registerApp } from '../os.js';
import { icon } from '../icons.js';
import { $, esc } from '../util.js';

const EXT = { exe: ['package', '#ef4444'], msi: ['package', '#ef4444'], scr: ['package', '#ef4444'], apk: ['package', '#22c55e'], hta: ['package', '#ef4444'], lnk: ['link-2', '#f97316'], iso: ['hard-drive', '#a855f7'],
  pdf: ['file-text', '#ef4444'], docx: ['file-text', '#3b82f6'], xlsx: ['table', '#22c55e'], xlsm: ['table', '#22c55e'], zip: ['file-archive', '#f59e0b'], png: ['image', '#14b8a6'], jpg: ['image', '#14b8a6'],
  csv: ['table', '#22c55e'], pth: ['cpu', '#a855f7'], pt: ['cpu', '#a855f7'], mp4: ['film', '#ec4899'], dmg: ['hard-drive', '#64748b'], txt: ['file', '#94a3b8'], whl: ['package', '#3b82f6'], onnx: ['cpu', '#a855f7'] };
const ext = (n) => (n.split('.').pop() || '').toLowerCase();

registerApp({
  id: 'downloads', name: 'Downloads', icon: 'folder-down', grad: ['#f59e0b', '#f97316'], size: [0.66, 0.74],
  create(body, os) {
    let state = { items: [], dialog: null, path: 'Downloads' };
    body.classList.add('fm');
    body.innerHTML = `<div class="fm-bar">${icon('chevron-left', 18)}${icon('chevron-right', 18)}<div class="fm-path"></div><div class="fm-search">${icon('search', 14)} Search Downloads</div></div>
      <div class="fm-cols"><aside class="fm-side">${[['house', 'Home'], ['monitor', 'Desktop'], ['file-text', 'Documents'], ['folder-down', 'Downloads'], ['image', 'Pictures'], ['film', 'Videos'], ['trash-2', 'Trash']]
        .map(([i, n]) => `<div class="${n === 'Downloads' ? 'on' : ''}">${icon(i, 16)} ${n}</div>`).join('')}<small>DEVICES</small><div>${icon('hard-drive', 16)} Macintosh HD</div></aside>
      <main class="fm-main"><div class="fm-head"><span>Name</span><span>Size</span><span>Source</span><span>Status</span></div><div class="fm-items"></div></main></div>
      <div class="fm-dialog"></div>`;

    function render() {
      $('.fm-path', body).innerHTML = `${icon('hard-drive', 14)} demo ${icon('chevron-right', 12)} <b>${esc(state.path)}</b>`;
      $('.fm-items', body).innerHTML = state.items.map((f) => {
        const [ic, col] = EXT[ext(f.name)] || ['file', '#94a3b8'];
        const st = f.progress != null && f.progress < 100
          ? `<span class="fm-prog"><i style="width:${f.progress}%"></i></span><small>${f.progress}%</small>`
          : f.warn ? `<span class="fm-warn">${icon('triangle-alert', 13)} ${esc(f.note || 'This file may be dangerous')}</span>` : `<span class="fm-ok">${icon('circle-check', 13)} ${esc(f.note || 'Completed')}</span>`;
        return `<div class="fm-row ${f.warn ? 'warn' : ''}"><span class="fm-name"><i style="color:${col}">${icon(ic, 20)}</i>${esc(f.name)}</span><span>${esc(f.size)}</span><span class="fm-src">${esc(f.from || '')}</span><span>${st}</span></div>`;
      }).join('');
      const d = state.dialog, dlg = $('.fm-dialog', body);
      dlg.classList.toggle('on', !!d);
      dlg.innerHTML = d ? `<div class="fm-dlg"><div class="fm-dlg-h">${icon(d.unknown ? 'shield-alert' : 'shield-check', 18)} <b>Open File – Security Warning</b></div>
          <p>Do you want to run this file?</p><table><tr><th>Name:</th><td>${esc(d.name)}</td></tr><tr><th>Publisher:</th><td class="${d.unknown ? 'bad' : ''}">${esc(d.publisher)}</td></tr><tr><th>Type:</th><td>Application</td></tr><tr><th>From:</th><td>${esc(d.from)}</td></tr></table>
          ${d.unknown ? `<p class="fm-dlg-w">${icon('triangle-alert', 14)} The publisher could not be verified. Are you sure you want to run this software?</p>` : ''}
          <div class="fm-dlg-b"><button class="primary">Run</button><button>Cancel</button></div></div>` : '';
      os.updateTitle('downloads');
      os.emit('change', { type: 'state', app: 'downloads' });
    }
    render();
    return {
      getState: () => state,
      setState(s) { state = { dialog: null, path: 'Downloads', ...s, items: s.items.map((i) => ({ ...i })) }; render(); },
      title: () => `${state.path} — Files`,
      add(item) { state.items.unshift({ ...item }); render(); },
      setProgress(name, p) { const it = state.items.find((i) => i.name === name); if (it) { it.progress = p; render(); } },
      dialog(d) { state.dialog = d; render(); },
    };
  },
});
