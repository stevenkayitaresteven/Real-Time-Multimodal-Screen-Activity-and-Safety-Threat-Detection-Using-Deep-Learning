// Mailbox — a three-pane email client. Emails between people signed in to the lab are delivered live (see
// net.js): Compose and Reply send real messages, incoming ones land at the top of the Inbox, and Sent lists yours.
import { registerApp } from '../os.js';
import { icon } from '../icons.js';
import { $, $$, esc, avatar, fmtTime } from '../util.js';
import { net, fakeSize, linkify } from '../net.js';

const FOLDERS = [['inbox', 'inbox', 'Inbox'], ['star', 'starred', 'Starred'], ['send', 'sent', 'Sent'], ['file', 'drafts', 'Drafts'], ['ban', 'spam', 'Spam'], ['trash-2', 'trash', 'Trash']];
const RISKY = /\.(exe|scr|hta|lnk|iso|js|msi|bat|cmd|vbs|jar|ps1)$/i;

registerApp({
  id: 'mail', name: 'Mailbox', icon: 'mail', grad: ['#0ea5e9', '#6366f1'], size: [0.8, 0.84],
  create(body, os) {
    let state = { emails: [], selected: 0, account: 'you@studentmail.edu' };
    let folder = 'inbox';
    let liveSel = null;           // id of the selected live email
    let awaiting = false;         // a sent email not yet echoed back by the relay
    const inbox = [], sent = [];  // live emails, newest first
    body.classList.add('ml');
    body.innerHTML = `<aside class="ml-side"><button class="ml-compose">${icon('pen-line', 16)} Compose</button><div class="ml-folders"></div>
        <div class="ml-labels"><small>LABELS</small><div><i style="background:#22c55e"></i>Course</div><div><i style="background:#f59e0b"></i>Lab</div><div><i style="background:#ec4899"></i>Personal</div></div></aside>
      <section class="ml-list"><div class="ml-list-head"><div class="ml-search">${icon('search', 14)} Search mail</div></div><div class="ml-items"></div></section>
      <article class="ml-read"></article>
      <form class="ml-cmp" hidden autocomplete="off"><header><b>New message</b><button type="button" class="ml-cmp-x">${icon('x', 16)}</button></header>
        <label><span>To</span><input name="to" list="ml-people" placeholder="name@aurora.mail"></label><datalist id="ml-people"></datalist>
        <label><span>Subject</span><input name="subject" maxlength="200"></label>
        <textarea name="body" placeholder="Write your message" maxlength="4000"></textarea>
        <label class="ml-cmp-att"><span>${icon('paperclip', 15)}</span><input name="file" placeholder="Attach a file by name (optional), e.g. invoice.pdf" maxlength="120"></label>
        <footer><button class="ml-cmp-send" type="submit">${icon('send', 15)} Send</button><span class="ml-cmp-msg"></span></footer></form>`;
    const items = $('.ml-items', body), read = $('.ml-read', body), cmp = $('.ml-cmp', body);

    const toEmail = (m) => {
      const from = net.user(m.from) || { name: m.from, email: `${m.from}@aurora.mail` };
      const to = net.user(m.to) || { name: m.to, email: `${m.to}@aurora.mail` };
      return { id: m.id, live: true, from: from.name, addr: from.email, toName: to.name, to: to.email, subject: m.subject, time: fmtTime(new Date(m.ts * 1000)),
        unread: m.from !== net.me?.handle, body: String(m.body || '').split(/\n/), attachment: m.attachment, outgoing: m.from === net.me?.handle };
    };
    function addLive(m, fresh) {
      const list = m.from === net.me?.handle ? sent : inbox;
      if (list.some((e) => e.id === m.id)) return null;
      const e = toEmail(m);
      if (!fresh) e.unread = false;
      list.unshift(e);
      list.sort((a, b) => b.id - a.id);
      if (m.to === net.me?.handle && m.from === net.me?.handle) inbox.unshift({ ...e, unread: fresh });  // note to self
      return e;
    }
    const shown = () => (folder === 'sent' ? sent : folder === 'inbox' ? [...inbox, ...state.emails] : []);
    const selected = () => (liveSel != null ? [...inbox, ...sent].find((e) => e.id === liveSel) : folder === 'inbox' ? state.emails[state.selected] : null);

    function render() {
      const unread = inbox.filter((e) => e.unread).length + state.emails.filter((e) => e.unread).length;
      $('.ml-folders', body).innerHTML = FOLDERS.map(([ic, k, n]) => `<div class="ml-folder ${k === folder ? 'on' : ''}" data-f="${k}">${icon(ic, 16)}<span>${n}</span>${k === 'inbox' && unread ? `<b>${unread}</b>` : k === 'sent' && sent.length ? `<small>${sent.length}</small>` : ''}</div>`).join('');
      const cur = selected();
      const list = shown();
      items.innerHTML = list.length ? list.map((m, i) => {
        const on = m === cur;
        const who = folder === 'sent' ? `To: ${m.toName || m.to}` : m.from;
        return `<div class="ml-item ${on ? 'on' : ''} ${m.unread ? 'unread' : ''}" data-i="${i}">
          ${avatar(folder === 'sent' ? m.toName || m.to : m.from, 34)}<div class="ml-item-t"><div><b>${esc(who)}</b><small>${esc(m.time)}</small></div>
          <div class="ml-subj">${m.live && folder === 'inbox' ? '<i class="ml-live"></i>' : ''}${esc(m.subject)}</div><div class="ml-prev">${m.attachment ? icon('paperclip', 12) : ''}${esc(m.preview || (m.live ? m.body.join(' ') : (m.body || [])[1]) || '')}</div></div></div>`;
      }).join('') : `<div class="ml-none">${folder === 'sent' ? 'Nothing sent yet. Press Compose to email someone in the lab.' : 'Nothing here'}</div>`;
      const m = cur;
      const para = (p) => `<p>${m.live ? linkify(p, esc) : esc(p)}</p>`;
      read.innerHTML = m ? `<div class="ml-read-tools">${icon('archive', 17)}${icon('trash-2', 17)}${icon('flag', 17)}<span></span>${icon('reply', 17)}${icon('forward', 17)}</div>
        <h1>${esc(m.subject)}</h1>
        <div class="ml-from">${avatar(m.from, 42)}<div><b>${esc(m.from)}</b> <span>&lt;${esc(m.addr)}&gt;</span><small>to ${esc(m.live ? (m.outgoing ? m.to : 'me') : m.to || 'me')} · ${esc(m.time)}</small></div></div>
        <div class="ml-body">${(m.body || []).filter((p, i, a) => p.trim() || (i && a[i - 1].trim())).map(para).join('')}
        ${m.button ? `<a class="ml-cta" style="--c:${m.button.color || '#2563eb'}">${esc(m.button.label)}</a>${m.button.url ? `<p class="ml-link">${esc(m.button.url)}</p>` : ''}` : ''}
        ${m.footer ? `<p class="ml-foot">${esc(m.footer)}</p>` : ''}</div>
        ${m.attachment ? `<div class="ml-att" data-file="${esc(m.attachment.name)}" data-size="${esc(m.attachment.size || '214 KB')}">${icon(RISKY.test(m.attachment.name) ? 'package' : 'file-text', 26)}<div><b>${esc(m.attachment.name)}</b><small>${esc(m.attachment.size || '214 KB')}</small></div>${icon('download', 17)}</div>` : ''}
        <div class="ml-reply">${icon('reply', 15)} Reply &nbsp; ${icon('forward', 15)} Forward</div>` : '<div class="ml-empty">No message selected</div>';
      $$('.ml-item', items).forEach((it) => it.addEventListener('click', () => {
        const e = list[+it.dataset.i];
        if (e.live) { liveSel = e.id; e.unread = false; render(); } else inst.select(state.emails.indexOf(e));
      }));
      $$('.ml-folder', body).forEach((f) => f.addEventListener('click', () => { folder = f.dataset.f; liveSel = folder === 'sent' ? sent[0]?.id ?? null : null; render(); }));
      $$('.lk', read).forEach((a) => a.addEventListener('click', () => os.open('browser').navigate(a.dataset.url)));
      const att = $('.ml-att', read);
      if (att) att.addEventListener('click', () => { os.emit('download', { name: att.dataset.file, size: att.dataset.size, from: `Mailbox · ${m.addr}`, warn: RISKY.test(att.dataset.file) }); os.open('downloads'); });
      const rep = $('.ml-reply', read);
      if (rep && m) rep.addEventListener('click', () => compose({ to: m.outgoing ? m.to : m.addr, subject: /^re:/i.test(m.subject) ? m.subject : `Re: ${m.subject}` }));
      os.updateTitle('mail');
      os.emit('change', { type: 'state', app: 'mail' });
    }

    function compose({ to = '', subject = '', body: text = '' } = {}) {
      cmp.hidden = false;
      cmp.to.value = to;
      cmp.subject.value = subject;
      cmp.body.value = text;
      cmp.file.value = '';
      $('.ml-cmp-msg', cmp).textContent = net.signedIn ? '' : 'Sign in from the ScreenGuard panel to email people in the lab.';
      $('#ml-people', cmp).innerHTML = net.others().map((u) => `<option value="${esc(u.email)}">${esc(u.name)}</option>`).join('');
      (to ? cmp.body : cmp.to).focus();
      os.emit('change', { type: 'state', app: 'mail' });
    }
    function closeCompose() { cmp.hidden = true; os.emit('change', { type: 'state', app: 'mail' }); }
    $('.ml-compose', body).addEventListener('click', () => compose());
    $('.ml-cmp-x', cmp).addEventListener('click', closeCompose);
    cmp.addEventListener('submit', (e) => {
      e.preventDefault();
      const to = cmp.to.value.trim();
      const file = cmp.file.value.trim();
      if (!to) { $('.ml-cmp-msg', cmp).textContent = 'Who is it for?'; return; }
      awaiting = true;
      if (net.mail(to, cmp.subject.value, cmp.body.value, file ? { name: file, size: fakeSize(file) } : null)) $('.ml-cmp-msg', cmp).textContent = 'Sending…';
    });

    const offs = [
      net.on('welcome', () => {
        state.account = net.me.email;
        for (const m of net.history.filter((x) => x.kind === 'mail')) addLive(m, false);
        render();
      }),
      net.on('mail', (m) => {
        const e = addLive(m, true);
        if (e?.outgoing && awaiting) { awaiting = false; closeCompose(); folder = 'sent'; liveSel = e.id; }
        render();
      }),
      net.on('error', (msg) => { if (!cmp.hidden && awaiting) { awaiting = false; $('.ml-cmp-msg', cmp).textContent = msg; } }),
    ];
    if (net.me) { state.account = net.me.email; net.history.filter((x) => x.kind === 'mail').forEach((m) => addLive(m, false)); }

    const inst = {
      getState: () => state,
      setState(s) { state = { selected: 0, ...s, emails: s.emails.map((e) => ({ ...e })), account: net.me?.email || s.account }; folder = 'inbox'; liveSel = null; cmp.hidden = true; render(); },
      title: () => `Mailbox — ${FOLDERS.find((f) => f[1] === folder)[2]} · ${state.account}`,
      select(i) { folder = 'inbox'; liveSel = null; state.selected = i; if (state.emails[i]) state.emails[i].unread = false; render(); },
      openLive(id) { folder = 'inbox'; liveSel = id; const e = inbox.find((x) => x.id === id); if (e) e.unread = false; render(); },
      compose,
      destroy() { offs.forEach((f) => f()); },
    };
    render();
    return inst;
  },
});
