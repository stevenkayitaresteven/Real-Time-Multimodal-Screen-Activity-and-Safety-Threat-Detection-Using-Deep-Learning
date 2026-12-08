// Boot the Aurora virtual desktop and (unless in dataset-render mode) the ScreenGuard monitor.
import { DesktopOS } from './os.js';
import './apps/browser.js';
import './apps/video.js';
import './apps/chat.js';
import './apps/mail.js';
import './apps/docs.js';
import './apps/code.js';
import './apps/terminal.js';
import './apps/social.js';
import './apps/downloads.js';
import { WEB, MAIL, DOWNLOADS } from './content.js';
import { installSceneAPI } from './scene.js';
import { net } from './net.js';

const params = new URLSearchParams(location.search);
const renderMode = params.has('render');
if (renderMode) document.body.classList.add('render-mode');

const os = new DesktopOS(document.getElementById('desktop'));
os.frozen = renderMode;
os.resolveUrl = (u) => {
  const s = u.trim();
  const cands = [s, `https://${s}`, `http://${s}`, s.replace(/\/$/, ''), `${s}/`, `https://${s}/`, `https://www.${s}`];
  for (const c of cands) if (WEB[c]) return { ...WEB[c] };
  const hit = Object.values(WEB).find((w) => w.url.replace(/^https?:\/\//, '').startsWith(s.replace(/^https?:\/\//, '')) && s.length > 4);
  return hit ? { ...hit } : null;
};

// Downloads started in the browser also show up in the Downloads folder.
const downloads = { ...DOWNLOADS, items: [...DOWNLOADS.items] };
os.on('download', (item) => {
  downloads.items.unshift({ ...item, note: item.warn ? 'Unverified publisher — this file may be dangerous' : undefined });
  os.get('downloads')?.add({ ...item });
});
os.on('change', (e) => { if (e.type === 'open' && e.app === 'downloads' && !os.get('downloads').getState().items.length) os.get('downloads').setState(downloads); });

// Drop an image anywhere on the desktop to view it in the browser (useful to test the NSFW detector).
const desktop = document.getElementById('desktop');
desktop.addEventListener('dragover', (e) => { e.preventDefault(); desktop.classList.add('dropping'); });
desktop.addEventListener('dragleave', () => desktop.classList.remove('dropping'));
desktop.addEventListener('drop', (e) => {
  e.preventDefault();
  desktop.classList.remove('dropping');
  const f = [...(e.dataTransfer?.files || [])].find((x) => x.type.startsWith('image/'));
  if (!f) return;
  const r = new FileReader();
  r.onload = () => {
    const b = os.open('browser');
    b.openTab({ title: f.name, url: `file:///Users/demo/Pictures/${f.name}`, page: { kind: 'image', src: r.result, name: f.name } });
  };
  r.readAsDataURL(f);
});

const api = installSceneAPI(os);

// Two-person lab: messages from other people appear as desktop notifications (the receiver's ScreenGuard sees them).
net.on('welcome', () => os.setUser(net.me));
net.on('chat', (m) => {
  if (m.from === net.me.handle) return;
  const sender = net.user(m.from)?.name || m.from;
  os.notify({ app: 'chat', title: sender, text: m.text || `📎 ${m.attachment?.name || 'Attachment'}`, onClick: () => os.open('chat').openLive(m.from) });
});
net.on('mail', (m) => {
  if (m.from === net.me.handle) return;
  const sender = net.user(m.from)?.name || m.from;
  os.notify({ app: 'mail', title: `${sender}: ${m.subject}`, text: m.body, onClick: () => os.open('mail').openLive(m.id) });
});

if (!renderMode) {
  os.open('mail', MAIL, { geom: { x: 0.16, y: 0.05, w: 0.74, h: 0.84 }, background: true });
  os.open('browser', { tabs: [{ ...WEB['https://news.dailylattice.com/tech/on-device-ai'] }], active: 0 }, { geom: { x: 0.04, y: 0.03, w: 0.72, h: 0.88 } });
  import('./guard.js').then((m) => m.startGuard(os, api)).catch((err) => console.error('ScreenGuard panel failed to start', err));
}
window.__sgReady = true;
