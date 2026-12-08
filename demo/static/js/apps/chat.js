// Chatter — an instant messenger. Conversations with people signed in to the lab are live (see net.js); the
// other contacts are local demo conversations.
import { registerApp } from '../os.js';
import { icon } from '../icons.js';
import { $, $$, esc, avatar, fmtTime } from '../util.js';
import { net, fakeSize, linkify } from '../net.js';

registerApp({
  id: 'chat', name: 'Chatter', icon: 'message-circle', grad: ['#22c55e', '#14b8a6'], size: [0.62, 0.78],
  create(body, os) {
    let state = { contacts: [], active: 0 };
    const live = new Map();     // handle -> {handle, name, messages, unread}
    let liveActive = null;      // handle of the open live conversation, if any
    let typingFrom = null, typingTimer = null, pendingFile = null;
    body.classList.add('ch');
    body.innerHTML = `<aside class="ch-side"><div class="ch-side-head"><b>Chats</b>${icon('pen-line', 16)}</div>
        <div class="ch-search">${icon('search', 14)} Search</div><div class="ch-list"></div></aside>
      <main class="ch-main"><header class="ch-head"></header><div class="ch-msgs"></div>
        <div class="ch-attach" hidden>${icon('paperclip', 15)}<input class="ch-file" placeholder="File name to attach, e.g. holiday_photos.zip" maxlength="120"><button class="ch-file-ok">Attach</button><button class="ch-file-x">${icon('x', 14)}</button></div>
        <footer class="ch-compose">${icon('smile', 19)}<button class="ch-clip" title="Attach a file">${icon('paperclip', 19)}</button><input class="ch-input" placeholder="Type a message"><button class="ch-send">${icon('send', 17)}</button></footer></main>`;
    const list = $('.ch-list', body), msgs = $('.ch-msgs', body), input = $('.ch-input', body);
    const attachBar = $('.ch-attach', body), fileIn = $('.ch-file', body);

    const liveMsg = (m) => ({ me: m.from === net.me?.handle, text: m.text, attachment: m.attachment, time: fmtTime(new Date(m.ts * 1000)), id: m.id });
    function syncLive() {
      for (const u of net.others()) {
        if (!live.has(u.handle)) live.set(u.handle, { handle: u.handle, name: u.name, messages: [], unread: 0 });
        live.get(u.handle).online = u.online;
      }
      for (const m of net.history.filter((x) => x.kind === 'chat')) addLive(m, false);
    }
    function addLive(m, fresh) {
      const other = m.from === net.me?.handle ? m.to : m.from;
      if (!live.has(other)) { const u = net.user(other); live.set(other, { handle: other, name: u?.name || other, messages: [], unread: 0, online: u?.online }); }
      const c = live.get(other);
      if (c.messages.some((x) => x.id === m.id)) return c;
      c.messages.push(liveMsg(m));
      c.last = m.ts;
      if (fresh && m.from !== net.me?.handle && !(liveActive === other && os.focused() === 'chat')) c.unread = (c.unread || 0) + 1;
      return c;
    }
    const liveList = () => [...live.values()].sort((a, b) => (b.last || 0) - (a.last || 0) || a.name.localeCompare(b.name));
    const current = () => (liveActive ? live.get(liveActive) : state.contacts[state.active]) || { name: '', messages: [] };

    function item(k, key, on) {
      const last = k.messages[k.messages.length - 1];
      const prev = k.preview || last?.text || (last?.attachment ? `📎 ${last.attachment.name}` : k.handle ? 'Say hello 👋' : '');
      return `<div class="ch-item ${on ? 'on' : ''}" data-key="${esc(key)}">${avatar(k.name, 42)}${k.handle || k.online != null ? `<i class="ch-dot ${k.online ? 'on' : ''}"></i>` : ''}
        <div class="ch-item-t"><div><b>${esc(k.name)}</b><small>${esc(last?.time || '')}</small></div>
        <div><span>${esc(prev)}</span>${k.unread ? `<i>${k.unread}</i>` : ''}</div></div></div>`;
    }

    function render() {
      const c = current();
      list.innerHTML = liveList().map((k) => item(k, `@${k.handle}`, liveActive === k.handle)).join('') +
        state.contacts.map((k, i) => item(k, String(i), !liveActive && i === state.active)).join('');
      const email = c.email || (c.handle && net.user(c.handle)?.email) || '';
      const status = c.handle && typingFrom === c.handle ? 'typing…' : c.handle || c.email ? (c.online ? `online · ${email}` : `offline · ${email}`) : (c.status || (c.unknown ? 'Not in your contacts' : 'online'));
      $('.ch-head', body).innerHTML = `${avatar(c.name, 38)}<div><b>${esc(c.name)}</b><small class="${typingFrom === c.handle ? 'typing' : ''}">${esc(status)}</small></div>
        <span class="ch-head-r">${icon('phone', 18)}${icon('video', 19)}${icon('ellipsis', 18)}</span>`;
      msgs.innerHTML = (c.unknown ? `<div class="ch-unknown">${icon('info', 14)} This sender is not in your contacts. Report or block?</div>` : '') +
        `<div class="ch-day">Today</div>` +
        c.messages.map((m) => `<div class="ch-msg ${m.me ? 'me' : ''}"><div class="ch-bub">
          ${m.attachment ? `<div class="ch-att" data-file="${esc(m.attachment.name)}" data-size="${esc(m.attachment.size || '')}">${icon('file', 22)}<div><b>${esc(m.attachment.name)}</b><small>${esc(m.attachment.size || '')}</small></div>${icon('download', 16)}</div>` : ''}
          ${m.text ? `<p>${c.handle || c.email ? linkify(m.text, esc).replace(/\n/g, '<br>') : esc(m.text)}</p>` : ''}<small>${esc(m.time || '')} ${m.me ? icon('check-check', 13) : ''}</small></div></div>`).join('');
      msgs.scrollTop = msgs.scrollHeight;
      $$('.ch-item', list).forEach((it) => it.addEventListener('click', () => open(it.dataset.key)));
      $$('.lk', msgs).forEach((a) => a.addEventListener('click', () => os.open('browser').navigate(a.dataset.url)));
      $$('.ch-att', msgs).forEach((a) => a.addEventListener('click', () => os.emit('download', { name: a.dataset.file, size: a.dataset.size, from: `Chatter · ${c.name}`, warn: /\.(exe|scr|msi|bat|cmd|js|vbs|hta|jar|apk|ps1)$/i.test(a.dataset.file) }) || os.open('downloads')));
      os.updateTitle('chat');
      os.emit('change', { type: 'state', app: 'chat' });
    }

    function open(key) {
      if (key.startsWith('@')) { liveActive = key.slice(1); live.get(liveActive).unread = 0; } else { liveActive = null; state.active = +key; state.contacts[state.active].unread = 0; }
      render();
    }

    function send() {
      const text = input.value.trim();
      const attachment = pendingFile ? { name: pendingFile, size: fakeSize(pendingFile) } : null;
      if (!text && !attachment) return;
      if (liveActive) {
        if (!net.chat(liveActive, text, attachment)) return;  // shown when the relay echoes it back
      } else {
        state.contacts[state.active].messages.push({ me: true, text, attachment, time: fmtTime() });
      }
      input.value = '';
      setFile(null);
      render();
    }
    function setFile(name) {
      pendingFile = name;
      attachBar.hidden = true;
      $('.ch-clip', body).classList.toggle('on', !!name);
      input.placeholder = name ? `📎 ${name} — add a message or press Enter` : 'Type a message';
    }
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') send(); else if (liveActive) net.typing(liveActive); });
    $('.ch-send', body).addEventListener('click', send);
    $('.ch-clip', body).addEventListener('click', () => { attachBar.hidden = !attachBar.hidden; if (!attachBar.hidden) fileIn.focus(); });
    $('.ch-file-ok', body).addEventListener('click', () => { if (fileIn.value.trim()) setFile(fileIn.value.trim()); input.focus(); });
    fileIn.addEventListener('keydown', (e) => { if (e.key === 'Enter' && fileIn.value.trim()) { setFile(fileIn.value.trim()); input.focus(); } });
    $('.ch-file-x', body).addEventListener('click', () => setFile(null));

    const offs = [
      net.on('welcome', () => { syncLive(); render(); }),
      net.on('presence', () => { syncLive(); render(); }),
      net.on('chat', (m) => {
        const c = addLive(m, true);
        if (m.from !== net.me?.handle && typingFrom === c.handle) typingFrom = null;
        render();
      }),
      net.on('typing', (from) => {
        typingFrom = from;
        clearTimeout(typingTimer);
        typingTimer = setTimeout(() => { typingFrom = null; render(); }, 3000);
        if (liveActive === from) render();
      }),
    ];
    if (net.me) syncLive();
    render();
    return {
      getState: () => state,
      setState(s) { state = { active: 0, ...s, contacts: s.contacts.map((c) => ({ ...c, messages: [...c.messages] })) }; liveActive = null; render(); },
      title: () => `Chatter — ${current().name || 'Chats'}`,
      select(i) { liveActive = null; state.active = i; state.contacts[i].unread = 0; render(); },
      push(i, m) { state.contacts[i].messages.push(m); render(); },
      openLive(handle) { syncLive(); if (live.has(handle)) open(`@${handle}`); },
      draft(text, file) { input.value = text || ''; setFile(file || null); input.focus(); },
      onShow() { if (liveActive && live.get(liveActive)?.unread) { live.get(liveActive).unread = 0; render(); } },
      destroy() { offs.forEach((f) => f()); },
    };
  },
});
