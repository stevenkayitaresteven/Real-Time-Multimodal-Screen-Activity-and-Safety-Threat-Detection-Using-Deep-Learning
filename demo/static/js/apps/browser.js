// Orbit — a tabbed web browser with a small offline "web" of fictional sites.
import { registerApp } from '../os.js';
import { icon } from '../icons.js';
import { $, $$, esc, domainOf } from '../util.js';
import { SITES, overlay } from './sites.js';

const BOOKMARKS = ['Seekr', 'Daily Lattice', 'Openpedia', 'MarketHub', 'Course Portal', 'Docs'];

function fileIcon(name) {
  const ext = (name.split('.').pop() || '').toLowerCase();
  return ['exe', 'msi', 'scr', 'apk', 'hta', 'lnk', 'iso'].includes(ext) ? 'package' : ext === 'zip' ? 'file-archive' : 'file';
}

registerApp({
  id: 'browser', name: 'Orbit', icon: 'globe', grad: ['#3b82f6', '#06b6d4'], size: [0.74, 0.84],
  create(body, os, titleEl) {
    let state = { tabs: [{ title: 'New Tab', url: '', page: { kind: 'blank' } }], active: 0, download: null };
    body.classList.add('br');
    body.innerHTML = `
      <div class="br-toolbar"><button class="br-btn br-back">${icon('arrow-left', 17)}</button><button class="br-btn br-fwd">${icon('arrow-right', 17)}</button>
        <button class="br-btn br-reload">${icon('rotate-cw', 16)}</button>
        <div class="br-omni"><span class="br-lock"></span><input class="br-url" spellcheck="false" autocomplete="off"><span class="br-star">${icon('star', 15)}</span></div>
        <button class="br-btn">${icon('download', 17)}</button><span class="br-profile">${icon('user', 15)}</span></div>
      <div class="br-bookmarks">${BOOKMARKS.map((b) => `<span class="br-bm">${icon('bookmark', 12)} ${esc(b)}</span>`).join('')}</div>
      <div class="br-view"><div class="br-page"></div></div>
      <div class="br-dlbar"></div>`;
    const view = $('.br-page', body), url = $('.br-url', body), dlbar = $('.br-dlbar', body);
    const tabsEl = document.createElement('div');
    tabsEl.className = 'br-tabs';
    titleEl.appendChild(tabsEl);

    const inst = {
      customTitle: true,
      getState: () => state,
      setState(s) { state = { download: null, ...s, tabs: s.tabs.map((t) => ({ ...t })) }; render(); },
      title: () => state.tabs[state.active]?.title || 'Orbit',
      openTab(tab) { state.tabs.push(tab); state.active = state.tabs.length - 1; render(); },
      navigate(u) { go(u); },
      current: () => state.tabs[state.active],
      setDownload(d) { state.download = d; renderDl(); os.emit('change', { type: 'state', app: 'browser' }); },
    };

    function go(u) {
      const looksLikeUrl = /^(https?:\/\/)?[\w-]+(\.[\w-]+)+(:\d+)?([/?#]\S*)?$/i.test(u);
      const full = /^https?:\/\//i.test(u) ? u : `http://${u}`;
      const tab = (os.resolveUrl && os.resolveUrl(u)) || (looksLikeUrl && { title: domainOf(full), url: full, page: { kind: 'offline', url: full, domain: domainOf(full) } }) || { title: `${u} - Seekr Search`, url: `https://www.seekr.com/search?q=${encodeURIComponent(u)}`,
        page: { kind: 'search', query: u, results: [{ title: `${u} — Openpedia`, url: `https://en.openpedia.org/wiki/${u.replace(/\s+/g, '_')}`, snippet: `Overview of ${u}, its history and applications.` }] } };
      state.tabs[state.active] = { ...tab };
      if (tab.download) inst.setDownload(tab.download);
      render();
    }

    function renderTabs() {
      tabsEl.innerHTML = state.tabs.map((t, i) => `<div class="tab ${i === state.active ? 'on' : ''}" data-i="${i}">
        <span class="tab-fav">${t.page?.kind === 'image' ? icon('image', 13) : icon(t.url?.startsWith('https') ? 'globe' : 'file', 13)}</span>
        <span class="tab-t">${esc(t.title)}</span><span class="tab-x" data-x="${i}">${icon('x', 12)}</span></div>`).join('') +
        `<span class="tab-new">${icon('plus', 15)}</span>`;
      $$('.tab', tabsEl).forEach((t) => t.addEventListener('click', (e) => {
        const x = e.target.closest('.tab-x');
        if (x) { const i = +x.dataset.x; state.tabs.splice(i, 1); if (!state.tabs.length) state.tabs.push({ title: 'New Tab', url: '', page: { kind: 'blank' } }); state.active = Math.min(state.active, state.tabs.length - 1); }
        else state.active = +t.dataset.i;
        render();
      }));
      $('.tab-new', tabsEl).addEventListener('click', () => inst.openTab({ title: 'New Tab', url: '', page: { kind: 'blank' } }));
    }

    function renderDl() {
      const d = state.download;
      dlbar.classList.toggle('on', !!d);
      if (!d) { dlbar.innerHTML = ''; return; }
      dlbar.innerHTML = `<div class="br-dl ${d.warn ? 'warn' : ''}"><span class="br-dl-ic">${icon(fileIcon(d.name), 20)}</span>
        <div><b>${esc(d.name)}</b><small>${d.warn ? `${icon('triangle-alert', 12)} This type of file can harm your computer` : `${esc(d.size)} · Done`}</small></div>
        ${d.warn ? '<button class="keep">Keep</button><button>Discard</button>' : '<button>Open</button>'}</div>
        <span class="br-dl-all">Show all</span><span class="br-dl-x">${icon('x', 14)}</span>`;
      $('.br-dl-x', dlbar).onclick = () => inst.setDownload(null);
      $('.br-dl-all', dlbar).onclick = () => os.open('downloads');
    }

    function render() {
      const tab = state.tabs[state.active];
      renderTabs();
      url.value = tab.url || '';
      const secure = tab.url?.startsWith('https://');
      $('.br-lock', body).innerHTML = tab.page?.kind === 'blank' ? icon('search', 14) : icon(secure ? 'lock' : 'triangle-alert', 14);
      $('.br-lock', body).classList.toggle('insecure', !secure && tab.page?.kind !== 'blank' && tab.page?.kind !== 'image');
      const page = tab.page || { kind: 'blank' };
      view.innerHTML = (SITES[page.kind] || SITES.blank)(page) + overlay(page.overlay);
      view.parentElement.scrollTop = 0;
      $$('[data-href]', view).forEach((a) => a.addEventListener('click', () => go(a.dataset.href)));
      $$('[data-download]', view).forEach((b) => b.addEventListener('click', () => {
        const f = page.files?.[+b.dataset.download];
        if (f) { const item = { name: f.name, size: f.size, from: tab.url, warn: !!f.warn }; inst.setDownload(item); os.emit('download', item); }
      }));
      renderDl();
      os.updateTitle('browser');
      os.emit('change', { type: 'state', app: 'browser' });
    }

    url.addEventListener('keydown', (e) => { if (e.key === 'Enter') { go(url.value.trim()); url.blur(); } });
    url.addEventListener('focus', () => url.select());
    $('.br-reload', body).addEventListener('click', render);
    render();
    return inst;
  },
});
