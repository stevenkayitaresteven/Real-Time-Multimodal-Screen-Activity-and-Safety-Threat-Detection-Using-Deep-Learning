// Chatter — an instant messenger.
import { registerApp } from '../os.js';
import { icon } from '../icons.js';
import { $, $$, esc, avatar, fmtTime } from '../util.js';

registerApp({
  id: 'chat', name: 'Chatter', icon: 'message-circle', grad: ['#22c55e', '#14b8a6'], size: [0.62, 0.78],
  create(body, os) {
    let state = { contacts: [], active: 0 };
    body.classList.add('ch');
    body.innerHTML = `<aside class="ch-side"><div class="ch-side-head"><b>Chats</b>${icon('pen-line', 16)}</div>
        <div class="ch-search">${icon('search', 14)} Search</div><div class="ch-list"></div></aside>
      <main class="ch-main"><header class="ch-head"></header><div class="ch-msgs"></div>
        <footer class="ch-compose">${icon('smile', 19)}${icon('paperclip', 19)}<input class="ch-input" placeholder="Type a message"><button class="ch-send">${icon('send', 17)}</button></footer></main>`;
    const list = $('.ch-list', body), msgs = $('.ch-msgs', body), input = $('.ch-input', body);

    function render() {
      const c = state.contacts[state.active] || { name: '', messages: [] };
      list.innerHTML = state.contacts.map((k, i) => {
        const last = k.messages[k.messages.length - 1];
        return `<div class="ch-item ${i === state.active ? 'on' : ''}" data-i="${i}">${avatar(k.name, 42)}
          <div class="ch-item-t"><div><b>${esc(k.name)}</b><small>${esc(last?.time || '')}</small></div>
          <div><span>${esc(k.preview || last?.text || (last?.attachment ? `📎 ${last.attachment.name}` : ''))}</span>${k.unread ? `<i>${k.unread}</i>` : ''}</div></div></div>`;
      }).join('');
      $('.ch-head', body).innerHTML = `${avatar(c.name, 38)}<div><b>${esc(c.name)}</b><small>${esc(c.status || (c.unknown ? 'Not in your contacts' : 'online'))}</small></div>
        <span class="ch-head-r">${icon('phone', 18)}${icon('video', 19)}${icon('ellipsis', 18)}</span>`;
      msgs.innerHTML = (c.unknown ? `<div class="ch-unknown">${icon('info', 14)} This sender is not in your contacts. Report or block?</div>` : '') +
        `<div class="ch-day">Today</div>` +
        c.messages.map((m) => `<div class="ch-msg ${m.me ? 'me' : ''}"><div class="ch-bub">
          ${m.attachment ? `<div class="ch-att">${icon('file', 22)}<div><b>${esc(m.attachment.name)}</b><small>${esc(m.attachment.size || '')}</small></div>${icon('download', 16)}</div>` : ''}
          ${m.text ? `<p>${esc(m.text)}</p>` : ''}<small>${esc(m.time || '')} ${m.me ? icon('check-check', 13) : ''}</small></div></div>`).join('');
      msgs.scrollTop = msgs.scrollHeight;
      $$('.ch-item', list).forEach((it) => it.addEventListener('click', () => { state.active = +it.dataset.i; state.contacts[state.active].unread = 0; render(); }));
      os.updateTitle('chat');
      os.emit('change', { type: 'state', app: 'chat' });
    }

    function send() {
      const text = input.value.trim();
      if (!text) return;
      state.contacts[state.active].messages.push({ me: true, text, time: fmtTime() });
      input.value = '';
      render();
    }
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') send(); });
    $('.ch-send', body).addEventListener('click', send);

    render();
    return {
      getState: () => state,
      setState(s) { state = { active: 0, ...s, contacts: s.contacts.map((c) => ({ ...c, messages: [...c.messages] })) }; render(); },
      title: () => `Chatter — ${state.contacts[state.active]?.name || 'Chats'}`,
      select(i) { state.active = i; state.contacts[i].unread = 0; render(); },
      push(i, m) { state.contacts[i].messages.push(m); render(); },
    };
  },
});
