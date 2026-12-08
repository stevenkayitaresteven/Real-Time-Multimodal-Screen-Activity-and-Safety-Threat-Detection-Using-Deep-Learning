// "Aurora" virtual desktop: menubar, dock and a small window manager (one window per app).
import { icon } from './icons.js';
import { $, $$, el, esc, clamp, avatar } from './util.js';

export const APPS = {};

/** Register an application. ``def.create(body, os)`` returns {setState, getState, title, menus?, onShow?, onHide?, destroy?}. */
export function registerApp(def) {
  APPS[def.id] = def;
}

const MENUS = ['File', 'Edit', 'View', 'Window', 'Help'];

export class DesktopOS {
  constructor(root) {
    this.root = root;
    this.wins = new Map();         // appId -> {el, inst, def, min, max, geom}
    this.order = [];               // back-to-front app ids
    this.listeners = {};
    this.root.innerHTML = `
      <div class="wallpaper"></div>
      <div class="menubar">
        <div class="mb-left"><span class="mb-logo">${icon('sparkles', 15)}</span><b class="mb-app">Finder</b>
          ${MENUS.map((m) => `<span class="mb-menu">${m}</span>`).join('')}</div>
        <div class="mb-right"><span class="mb-user" hidden></span><span class="mb-ic">${icon('wifi', 15)}</span><span class="mb-ic">${icon('volume-2', 15)}</span>
          <span class="mb-ic mb-batt">${icon('battery-full', 17)} 86%</span><span class="mb-clock"></span></div>
      </div>
      <div class="desk-icons"></div>
      <div class="workarea"></div>
      <div class="dock"><div class="dock-inner"></div></div>`;
    this.work = $('.workarea', root);
    this.dock = $('.dock-inner', root);
    this.mbApp = $('.mb-app', root);
    this._renderDock();
    this._renderDeskIcons();
    this._tick();
    this._clock = setInterval(() => this._tick(), 15000);
    this.work.addEventListener('pointerdown', (e) => { if (e.target === this.work) this._setFocus(null); });
  }

  on(evt, cb) { (this.listeners[evt] ||= []).push(cb); }
  emit(evt, data) { (this.listeners[evt] || []).forEach((cb) => cb(data)); }

  setClock(text) { this.fixedClock = text; this._tick(); }
  _tick() {
    const d = new Date();
    const t = this.fixedClock || `${d.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' })}  ${d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}`;
    $('.mb-clock', this.root).textContent = t;
  }

  /** Show who is signed in to this desktop (two-person lab). */
  setUser(user) {
    const u = $('.mb-user', this.root);
    u.hidden = !user;
    if (user) u.innerHTML = `${avatar(user.name, 18)}<b>${esc(user.name)}</b>`;
  }

  /** A notification banner in the top-right corner of the desktop. It is part of the screen, so ScreenGuard sees it. */
  notify({ app, title, text = '', onClick, timeout = 6500 }) {
    let stack = $('.notif-stack', this.root);
    if (!stack) { stack = el('<div class="notif-stack"></div>'); this.root.appendChild(stack); }
    const def = APPS[app] || { name: 'Aurora', icon: 'bell', grad: ['#64748b', '#94a3b8'] };
    const n = el(`<div class="notif" role="status"><span class="app-icon notif-ic" style="--g1:${def.grad[0]};--g2:${def.grad[1]}">${icon(def.icon, 17)}</span>
      <div class="notif-t"><div><b>${esc(def.name)}</b><small>now</small></div><strong>${esc(title)}</strong><p>${esc(text)}</p></div></div>`);
    const close = () => { if (!n.isConnected) return; n.classList.add('out'); setTimeout(() => { n.remove(); this.emit('change', { type: 'notify', app }); }, 280); };
    n.addEventListener('click', () => { close(); onClick?.(); });
    stack.prepend(n);
    while (stack.children.length > 3) stack.lastChild.remove();
    setTimeout(close, timeout);
    this.emit('change', { type: 'notify', app });
  }

  setWallpaper(name) {
    this.root.dataset.wallpaper = name;
  }

  _renderDock() {
    this.dock.innerHTML = Object.values(APPS).map((a) => `
      <button class="dock-item" data-app="${a.id}" title="${esc(a.name)}" aria-label="${esc(a.name)}">
        <span class="app-icon" style="--g1:${a.grad[0]};--g2:${a.grad[1]}">${icon(a.icon, 26)}</span>
        <span class="dock-label">${esc(a.name)}</span><span class="dock-dot"></span></button>`).join('');
    $$('.dock-item', this.dock).forEach((b) => b.addEventListener('click', () => {
      const id = b.dataset.app, w = this.wins.get(id);
      if (w && !w.min && this.focused() === id) this.minimize(id);
      else this.open(id);
    }));
  }

  _renderDeskIcons() {
    const items = [['folder', 'Projects', '#60a5fa'], ['file-text', 'Report.pdf', '#f87171'], ['image', 'Screenshots', '#34d399'], ['trash-2', 'Trash', '#cbd5e1']];
    $('.desk-icons', this.root).innerHTML = items.map(([ic, n, c]) => `<div class="desk-icon"><span style="color:${c}">${icon(ic, 30)}</span><span>${n}</span></div>`).join('');
  }

  /** Open (or focus) an app window, optionally replacing its state. */
  open(appId, state, opts = {}) {
    const def = APPS[appId];
    if (!def) throw new Error(`unknown app ${appId}`);
    let w = this.wins.get(appId);
    if (!w) {
      const winEl = el(`
        <section class="win ${def.dark ? 'win-dark' : ''}" data-app="${appId}" role="dialog" aria-label="${esc(def.name)}">
          <header class="win-titlebar">
            <div class="win-lights"><button class="wl wl-close" title="Close"></button><button class="wl wl-min" title="Minimize"></button><button class="wl wl-max" title="Zoom"></button></div>
            <div class="win-title"></div>
          </header>
          <div class="win-body"></div>
          <div class="win-resize"></div>
        </section>`);
      this.work.appendChild(winEl);
      const body = $('.win-body', winEl);
      const inst = def.create(body, this, $('.win-title', winEl));
      w = { el: winEl, inst, def, min: false, max: false };
      this.wins.set(appId, w);
      this._wire(appId, w);
      const g = opts.geom || this._defaultGeom(def);
      this.setGeom(appId, g);
      winEl.classList.add('win-opening');
      setTimeout(() => winEl.classList.remove('win-opening'), 260);
      this._syncDock();
    }
    if (state !== undefined) w.inst.setState(state);
    if (opts.geom && w.el.isConnected) this.setGeom(appId, opts.geom);
    if (opts.maximized !== undefined) this.maximize(appId, opts.maximized);
    if (w.min) this.restore(appId);
    this.updateTitle(appId);
    if (!opts.background) this._setFocus(appId);
    else this._raise(appId, true);
    this.emit('change', { type: 'open', app: appId });
    return w.inst;
  }

  get(appId) { return this.wins.get(appId)?.inst; }
  isOpen(appId) { return this.wins.has(appId); }

  updateTitle(appId) {
    const w = this.wins.get(appId);
    if (!w) return;
    if (!w.inst.customTitle) $('.win-title', w.el).textContent = w.inst.title ? w.inst.title() : w.def.name;
  }

  _defaultGeom(def) {
    const n = this.wins.size;
    const [fw, fh] = def.size || [0.66, 0.78];
    return { x: 0.06 + (n % 5) * 0.035, y: 0.03 + (n % 5) * 0.03, w: fw, h: fh };
  }

  /** Geometry in fractions of the work area (x, y, w, h in 0..1). */
  setGeom(appId, g) {
    const w = this.wins.get(appId);
    if (!w) return;
    w.geom = { ...g };
    w.max = false;
    w.el.classList.remove('win-max');
    Object.assign(w.el.style, { left: `${g.x * 100}%`, top: `${g.y * 100}%`, width: `${g.w * 100}%`, height: `${g.h * 100}%` });
  }

  maximize(appId, on = true) {
    const w = this.wins.get(appId);
    if (!w) return;
    w.max = on;
    w.el.classList.toggle('win-max', on);
    this.emit('change', { type: 'max', app: appId });
  }

  minimize(appId) {
    const w = this.wins.get(appId);
    if (!w) return;
    w.min = true;
    w.el.classList.add('win-min');
    w.inst.onHide?.();
    if (this.focused() === appId) this._setFocus(this.order.filter((a) => a !== appId && !this.wins.get(a).min).pop() || null);
    this._syncDock();
    this.emit('change', { type: 'min', app: appId });
  }

  restore(appId) {
    const w = this.wins.get(appId);
    if (!w) return;
    w.min = false;
    w.el.classList.remove('win-min');
    w.inst.onShow?.();
    this._syncDock();
  }

  close(appId) {
    const w = this.wins.get(appId);
    if (!w) return;
    w.inst.destroy?.();
    w.el.remove();
    this.wins.delete(appId);
    this.order = this.order.filter((a) => a !== appId);
    if (this._focus === appId) this._setFocus(this.order.filter((a) => !this.wins.get(a).min).pop() || null);
    this._syncDock();
    this.emit('change', { type: 'close', app: appId });
  }

  closeAll() { [...this.wins.keys()].forEach((a) => this.close(a)); }

  focus(appId) { if (this.wins.has(appId)) { this.restore(appId); this._setFocus(appId); } }

  focused() { return this._focus || null; }

  /** Visible windows from front to back (used for the accessibility-text fallback). */
  visibleStack() {
    return [...this.order].reverse().filter((a) => !this.wins.get(a).min).map((a) => ({ app: a, el: this.wins.get(a).el }));
  }

  _raise(appId, behind = false) {
    this.order = this.order.filter((a) => a !== appId);
    if (behind) this.order.unshift(appId); else this.order.push(appId);
    this.order.forEach((a, i) => { this.wins.get(a).el.style.zIndex = 10 + i; });
  }

  _setFocus(appId) {
    if (this._focus === appId && appId) return;
    this._focus = appId;
    if (appId) this._raise(appId);
    this.wins.forEach((w, a) => w.el.classList.toggle('win-focused', a === appId));
    this.mbApp.textContent = appId ? APPS[appId].name : 'Finder';
    this._syncDock();
    this.emit('change', { type: 'focus', app: appId });
  }

  _syncDock() {
    $$('.dock-item', this.dock).forEach((b) => {
      const w = this.wins.get(b.dataset.app);
      b.classList.toggle('running', !!w);
      b.classList.toggle('active', this._focus === b.dataset.app);
    });
  }

  _wire(appId, w) {
    const winEl = w.el;
    winEl.addEventListener('pointerdown', () => this._setFocus(appId), true);
    $('.wl-close', winEl).addEventListener('click', (e) => { e.stopPropagation(); this.close(appId); });
    $('.wl-min', winEl).addEventListener('click', (e) => { e.stopPropagation(); this.minimize(appId); });
    $('.wl-max', winEl).addEventListener('click', (e) => { e.stopPropagation(); this.maximize(appId, !w.max); });
    const bar = $('.win-titlebar', winEl);
    bar.addEventListener('dblclick', (e) => { if (!e.target.closest('button,input,.tab')) this.maximize(appId, !w.max); });
    const drag = (e, mode) => {
      if (e.button !== 0 || w.max) return;
      if (mode === 'move' && e.target.closest('button,input,.tab,.no-drag')) return;
      e.preventDefault();
      const wr = { width: this.work.offsetWidth, height: this.work.offsetHeight };
      const k = this.work.getBoundingClientRect().width / (wr.width || 1) || 1;  // on-screen px per layout px (the desktop can be scaled)
      const start = { x: e.clientX, y: e.clientY, l: winEl.offsetLeft, t: winEl.offsetTop, w: winEl.offsetWidth, h: winEl.offsetHeight };
      winEl.classList.add('win-dragging');
      const moveH = (ev) => {
        const dx = (ev.clientX - start.x) / k, dy = (ev.clientY - start.y) / k;
        let g;
        if (mode === 'move') {
          const l = clamp(start.l + dx, -start.w + 80, wr.width - 80), t = clamp(start.t + dy, 0, wr.height - 40);
          g = { x: l / wr.width, y: t / wr.height, w: start.w / wr.width, h: start.h / wr.height };
        } else {
          g = { x: start.l / wr.width, y: start.t / wr.height, w: clamp(start.w + dx, 360, wr.width) / wr.width, h: clamp(start.h + dy, 240, wr.height) / wr.height };
        }
        this.setGeom(appId, g);
      };
      const up = () => {
        window.removeEventListener('pointermove', moveH);
        window.removeEventListener('pointerup', up);
        winEl.classList.remove('win-dragging');
        this.emit('change', { type: 'geom', app: appId });
      };
      window.addEventListener('pointermove', moveH);
      window.addEventListener('pointerup', up);
    };
    bar.addEventListener('pointerdown', (e) => drag(e, 'move'));
    $('.win-resize', winEl).addEventListener('pointerdown', (e) => drag(e, 'resize'));
  }
}
