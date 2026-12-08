// Mailbox — a three-pane email client.
import { registerApp } from '../os.js';
import { icon } from '../icons.js';
import { $, $$, esc, avatar } from '../util.js';

const FOLDERS = [['inbox', 'Inbox'], ['star', 'Starred'], ['send', 'Sent'], ['file', 'Drafts'], ['ban', 'Spam'], ['trash-2', 'Trash']];

registerApp({
  id: 'mail', name: 'Mailbox', icon: 'mail', grad: ['#0ea5e9', '#6366f1'], size: [0.8, 0.84],
  create(body, os) {
    let state = { emails: [], selected: 0, account: 'you@studentmail.edu' };
    body.classList.add('ml');
    body.innerHTML = `<aside class="ml-side"><button class="ml-compose">${icon('pen-line', 16)} Compose</button><div class="ml-folders"></div>
        <div class="ml-labels"><small>LABELS</small><div><i style="background:#22c55e"></i>Course</div><div><i style="background:#f59e0b"></i>Lab</div><div><i style="background:#ec4899"></i>Personal</div></div></aside>
      <section class="ml-list"><div class="ml-list-head"><div class="ml-search">${icon('search', 14)} Search mail</div></div><div class="ml-items"></div></section>
      <article class="ml-read"></article>`;
    const items = $('.ml-items', body), read = $('.ml-read', body);

    function render() {
      const unread = state.emails.filter((e) => e.unread).length;
      $('.ml-folders', body).innerHTML = FOLDERS.map(([ic, n], i) => `<div class="ml-folder ${i === 0 ? 'on' : ''}">${icon(ic, 16)}<span>${n}</span>${i === 0 && unread ? `<b>${unread}</b>` : ''}</div>`).join('');
      items.innerHTML = state.emails.map((m, i) => `<div class="ml-item ${i === state.selected ? 'on' : ''} ${m.unread ? 'unread' : ''}" data-i="${i}">
        ${avatar(m.from, 34)}<div class="ml-item-t"><div><b>${esc(m.from)}</b><small>${esc(m.time)}</small></div>
        <div class="ml-subj">${esc(m.subject)}</div><div class="ml-prev">${m.attachment ? icon('paperclip', 12) : ''}${esc(m.preview || (m.body || [])[1] || '')}</div></div></div>`).join('');
      const m = state.emails[state.selected];
      read.innerHTML = m ? `<div class="ml-read-tools">${icon('archive', 17)}${icon('trash-2', 17)}${icon('flag', 17)}<span></span>${icon('reply', 17)}${icon('forward', 17)}</div>
        <h1>${esc(m.subject)}</h1>
        <div class="ml-from">${avatar(m.from, 42)}<div><b>${esc(m.from)}</b> <span>&lt;${esc(m.addr)}&gt;</span><small>to ${esc(m.to || 'me')} · ${esc(m.time)}</small></div></div>
        <div class="ml-body">${(m.body || []).map((p) => `<p>${esc(p)}</p>`).join('')}
        ${m.button ? `<a class="ml-cta" style="--c:${m.button.color || '#2563eb'}">${esc(m.button.label)}</a>${m.button.url ? `<p class="ml-link">${esc(m.button.url)}</p>` : ''}` : ''}
        ${m.footer ? `<p class="ml-foot">${esc(m.footer)}</p>` : ''}</div>
        ${m.attachment ? `<div class="ml-att">${icon(/\.(exe|scr|hta|lnk|iso|js)$/i.test(m.attachment.name) ? 'package' : 'file-text', 26)}<div><b>${esc(m.attachment.name)}</b><small>${esc(m.attachment.size || '214 KB')}</small></div>${icon('download', 17)}</div>` : ''}
        <div class="ml-reply">${icon('reply', 15)} Reply &nbsp; ${icon('forward', 15)} Forward</div>` : '<div class="ml-empty">No message selected</div>';
      $$('.ml-item', items).forEach((it) => it.addEventListener('click', () => inst.select(+it.dataset.i)));
      os.updateTitle('mail');
      os.emit('change', { type: 'state', app: 'mail' });
    }

    const inst = {
      getState: () => state,
      setState(s) { state = { selected: 0, ...s, emails: s.emails.map((e) => ({ ...e })) }; render(); },
      title: () => `Mailbox — Inbox · ${state.account}`,
      select(i) { state.selected = i; if (state.emails[i]) state.emails[i].unread = false; render(); },
    };
    render();
    return inst;
  },
});
