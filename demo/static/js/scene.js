// Programmatic control of the virtual desktop: used by the scenario launcher, the guided tour and the
// dataset renderer (demo/tools/render_dataset.py drives `window.SG` through Playwright).
import { APPS } from './os.js';
import { $ } from './util.js';

const nextFrame = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));

export function installSceneAPI(os) {
  const api = {
    apps: Object.keys(APPS),
    os,
    /**
     * Lay out a complete desktop. spec = {wallpaper, clock, apps: [{id, state, geom:{x,y,w,h}, max, minimized}], focus,
     * user: {name} (signed-in person in the menu bar), notify: [{app, title, text}] (notification banners)}.
     * Apps are opened in the given order (back to front); ``focus`` is raised last.
     */
    async scene(spec) {
      os.closeAll();
      os.root.querySelectorAll('.notif-stack').forEach((n) => n.remove());
      os.setUser(spec.user || null);
      if (spec.wallpaper) os.setWallpaper(spec.wallpaper);
      if (spec.clock) os.setClock(spec.clock);
      for (const a of spec.apps || []) {
        os.open(a.id, a.state, { geom: a.geom, maximized: !!a.max, background: a.id !== spec.focus });
        if (a.minimized) os.minimize(a.id);
      }
      if (spec.focus) os.focus(spec.focus);
      for (const n of spec.notify || []) os.notify({ ...n, timeout: 1e9 });
      if (spec.videoT != null) os.get('video')?.freeze?.(spec.videoT);
      if (spec.scroll) for (const [sel, y] of Object.entries(spec.scroll)) { const n = $(sel, os.root); if (n) n.scrollTop = y; }
      await document.fonts.ready;
      await Promise.all([...os.root.querySelectorAll('img')].map((im) => (im.complete ? 0 : new Promise((r) => { im.onload = im.onerror = r; }))));
      await nextFrame();
      return { focus: os.focused(), open: [...os.wins.keys()] };
    },
    /** Accessibility-tree style text of what is on screen (front window first). Used when OCR is unavailable. */
    visibleText() {
      const parts = [os.root.querySelector('.menubar')?.innerText || ''];
      for (const { el } of os.visibleStack()) parts.push(el.innerText);
      return parts.join('\n').replace(/\n{3,}/g, '\n\n').trim();
    },
    focused: () => os.focused(),
  };
  window.SG = api;
  return api;
}
