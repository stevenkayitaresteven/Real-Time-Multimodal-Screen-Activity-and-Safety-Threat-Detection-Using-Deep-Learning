// Streamly — a video streaming site with an animated (procedurally rendered) player.
import { registerApp } from '../os.js';
import { icon } from '../icons.js';
import { $, esc, avatar } from '../util.js';
import { drawVideoFrame, landscape, qr } from '../art.js';

const DEFAULT = {
  title: 'Patterns of the Highlands — A 4K Nature Documentary', channel: 'Wild Frames', subs: '1.2M subscribers',
  views: '842K views', age: '3 days ago', likes: '24K', seed: 4, t: 12, live: false, scam: null,
  description: 'A slow journey across mountain valleys at golden hour. Filmed over 40 days with a two-person crew.',
  comments: [], upnext: [], chat: [],
};

registerApp({
  id: 'video', name: 'Streamly', icon: 'play', grad: ['#ef4444', '#f97316'], size: [0.76, 0.86],
  create(body, os) {
    let state = { ...DEFAULT };
    let raf = 0, running = true, t0 = performance.now();
    body.classList.add('vd');
    body.innerHTML = `
      <div class="vd-top"><span class="vd-logo">${icon('circle-play', 22)} Streamly</span>
        <div class="vd-search"><span>Search</span>${icon('search', 15)}</div>
        <span class="vd-top-r">${icon('upload', 18)}${icon('bell', 18)}${avatar('Demo User', 28)}</span></div>
      <div class="vd-main"><div class="vd-left">
        <div class="vd-player"><canvas></canvas><div class="vd-ovl"></div>
          <div class="vd-ctrl"><div class="vd-prog"><i></i></div><div class="vd-ctrl-row">${icon('pause', 18)}${icon('volume-2', 18)}<span class="vd-time"></span><span class="vd-sp"></span>${icon('settings', 17)}${icon('maximize-2', 17)}</div></div></div>
        <div class="vd-info"></div></div>
        <aside class="vd-side"></aside></div>`;
    const canvas = $('canvas', body), cx = canvas.getContext('2d');

    function size() {
      const r = canvas.getBoundingClientRect(), dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.max(2, Math.round(r.width * dpr)), h = Math.max(2, Math.round(r.height * dpr));
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    }
    function frame(t) {
      size();
      drawVideoFrame(cx, canvas.width, canvas.height, state.seed, t);
    }
    function loop() {
      if (!running) return;
      const t = state.t + (performance.now() - t0) / 1000;
      frame(t);
      const p = ((t % 600) / 600) * 100;
      $('.vd-prog i', body).style.width = `${state.live ? 100 : p}%`;
      $('.vd-time', body).textContent = state.live ? '● LIVE' : `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')} / 10:00`;
      raf = setTimeout(() => requestAnimationFrame(loop), 1000 / 24);
    }

    function render() {
      const s = state;
      $('.vd-ovl', body).innerHTML = s.scam ? `<div class="vd-scam"><div class="vd-live">● LIVE</div>
          <div class="vd-scam-box"><h2>${esc(s.scam.headline || 'SEND 0.1 BTC → GET 0.2 BTC BACK')}</h2>
          ${(s.scam.lines || []).map((l) => `<p>${esc(l)}</p>`).join('')}
          <div class="vd-scam-row"><div class="vd-qr">${qr(s.seed, 96)}</div><div class="vd-wallet">${esc(s.scam.wallet || '')}</div></div></div></div>`
        : s.live ? '<div class="vd-live">● LIVE</div>' : '';
      $('.vd-info', body).innerHTML = `<h1>${esc(s.title)}</h1>
        <div class="vd-chan">${avatar(s.channel, 40)}<div><b>${esc(s.channel)} ${s.verified !== false ? icon('badge-check', 14) : ''}</b><small>${esc(s.subs)}</small></div>
          <button class="vd-subbtn">Subscribe</button><span class="vd-sp"></span>
          <span class="vd-pill">${icon('thumbs-up', 16)} ${esc(s.likes)} <i></i> ${icon('thumbs-down', 16)}</span><span class="vd-pill">${icon('share-2', 16)} Share</span><span class="vd-pill">${icon('bookmark', 16)} Save</span></div>
        <div class="vd-desc"><b>${esc(s.views)} · ${esc(s.age)}</b><p>${esc(s.description)}</p></div>
        <h3>${s.comments.length ? `${s.comments.length * 37 + 12} Comments` : 'Comments'}</h3>
        ${s.comments.map((c) => `<div class="vd-cmt">${avatar(c.user, 32)}<div><b>@${esc(c.user)}</b><p>${esc(c.text)}</p></div></div>`).join('')}`;
      $('.vd-side', body).innerHTML = s.chat.length
        ? `<div class="vd-chat"><h4>Live chat</h4>${s.chat.map((c) => `<div class="vd-chat-m">${avatar(c.user, 22)}<span><b>${esc(c.user)}</b> ${esc(c.text)}</span></div>`).join('')}<div class="vd-chat-in">Say something…</div></div>`
        : `<h4>Up next</h4>${s.upnext.map((u, i) => `<div class="vd-next"><div class="vd-thumb">${landscape(s.seed * 13 + i + 1, 168, 94)}<span>${esc(u.len || '12:04')}</span></div>
            <div><b>${esc(u.title)}</b><small>${esc(u.channel)}</small><small>${esc(u.views)}</small></div></div>`).join('')}`;
      t0 = performance.now();
      frame(state.t);
      os.updateTitle('video');
      os.emit('change', { type: 'state', app: 'video' });
    }

    const inst = {
      getState: () => state,
      setState(s) { state = { ...DEFAULT, ...s }; render(); },
      title: () => `${state.title} — Streamly`,
      onHide() { running = false; clearTimeout(raf); },
      onShow() { if (!running && !os.frozen) { running = true; loop(); } },
      freeze(t) { running = false; clearTimeout(raf); state.t = t ?? state.t; frame(state.t); },
      destroy() { running = false; clearTimeout(raf); },
    };
    render();
    requestAnimationFrame(() => { if (!os.frozen) loop(); else frame(state.t); });
    new ResizeObserver(() => frame(state.t + (running ? (performance.now() - t0) / 1000 : 0))).observe(canvas);
    return inst;
  },
});
