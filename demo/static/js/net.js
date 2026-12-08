// Two-person lab: sign in with a name, see who else is online, and deliver Chatter messages and Mailbox emails
// between real people through the demo server (/ws/net, see demo/relay.py). Each window runs its own ScreenGuard
// session, so a message is analysed only from what is visible on the receiver's screen.

export const PEOPLE = ['Alex Morgan', 'Sam Lee', 'Jordan Rivera', 'Taylor Kim', 'Riley Chen', 'Casey Brooks'];

class Net {
  constructor() {
    this.me = null;          // {handle, name, email}
    this.users = [];         // [{handle, name, email, online}]
    this.history = [];       // chat and mail items involving me, oldest first
    this.name = null;
    this.ws = null;
    this.ready = false;
    this.listeners = {};
  }

  on(e, cb) { (this.listeners[e] ||= []).push(cb); return () => { this.listeners[e] = this.listeners[e].filter((f) => f !== cb); }; }
  emit(e, d) { (this.listeners[e] || []).forEach((cb) => { try { cb(d); } catch (err) { console.error(err); } }); }

  get signedIn() { return !!this.me; }
  user(handle) { return this.users.find((u) => u.handle === handle) || (this.me?.handle === handle ? this.me : null); }
  others() { return this.users.filter((u) => u.handle !== this.me?.handle); }

  /** Name remembered for this window: ?user=… wins over what this tab used before. */
  static rememberedName() {
    const p = new URLSearchParams(location.search).get('user');
    if (p) return p;
    try { return sessionStorage.getItem('sg.user'); } catch { return null; }
  }

  join(name) {
    name = String(name || '').trim();
    if (!name) return;
    this.name = name;
    try { sessionStorage.setItem('sg.user', name); } catch { /* storage may be blocked; the name lasts this page */ }
    if (this.ws && this.ws.readyState <= 1) this.ws.close();
    this._connect();
  }

  _connect() {
    const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/net`);
    this.ws = ws;
    ws.onopen = () => ws.send(JSON.stringify({ type: 'join', name: this.name }));
    ws.onmessage = (m) => this._onMessage(JSON.parse(m.data));
    ws.onclose = () => {
      if (this.ws !== ws) return;
      this.ready = false;
      this.emit('status', 'offline');
      if (this.name) setTimeout(() => { if (this.ws === ws) this._connect(); }, 1500);
    };
  }

  _onMessage(m) {
    if (m.type === 'welcome') {
      const first = !this.me;
      this.me = m.me;
      this.users = m.users;
      const known = new Set(this.history.map((x) => x.id));
      this.history.push(...m.history.filter((x) => !known.has(x.id)));
      this.ready = true;
      this.emit('welcome', { first });
      this.emit('status', 'online');
    } else if (m.type === 'presence') {
      this.users = m.users;
      this.emit('presence', this.users);
    } else if (m.type === 'chat' || m.type === 'mail') {
      if (!this.history.some((x) => x.id === m.msg.id)) this.history.push(m.msg);
      this.emit(m.type, m.msg);
    } else if (m.type === 'typing') this.emit('typing', m.from);
    else if (m.type === 'error') this.emit('error', m.message);
  }

  _send(o) {
    if (this.ws?.readyState !== 1 || !this.ready) { this.emit('error', 'Not connected to the lab server.'); return false; }
    this.ws.send(JSON.stringify(o));
    return true;
  }

  chat(to, text, attachment) { return this._send({ type: 'chat', to, text, attachment }); }
  mail(to, subject, body, attachment) { return this._send({ type: 'mail', to, subject, body, attachment }); }
  typing(to) {
    const now = Date.now();
    if (now - (this._typedAt || 0) < 2000) return;
    this._typedAt = now;
    this._send({ type: 'typing', to });
  }
}

export const net = new Net();
export const rememberedName = Net.rememberedName;

/** A plausible file size for an attachment name (the lab sends names, never files). */
export function fakeSize(name) {
  let h = 0;
  for (const c of String(name)) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return /\.(mp4|mov|zip|iso|exe|msi)$/i.test(name) ? `${(1 + (h % 90) / 10).toFixed(1)} MB` : `${80 + (h % 900)} KB`;
}

/** Escape text and turn URLs and bare domains into links that open in Orbit. */
export function linkify(text, esc) {
  const re = /\b((?:https?:\/\/)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?(?:\/[^\s<]*)?)/gi;
  let out = '', last = 0;
  for (const m of String(text).matchAll(re)) {
    const url = m[1].replace(/[.,;:!?)]+$/, '');
    if (/\.(exe|scr|zip|pdf|docx?|xlsx?|jpe?g|png|mp4|js|bat|msi)$/i.test(url) && !/[/:]/.test(url)) continue;  // file names, not links
    out += esc(text.slice(last, m.index)) + `<a class="lk" data-url="${esc(url)}">${esc(url)}</a>`;
    last = m.index + url.length;
  }
  return out + esc(text.slice(last));
}
