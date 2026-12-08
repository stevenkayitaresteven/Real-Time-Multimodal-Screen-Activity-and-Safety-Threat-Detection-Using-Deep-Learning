// Small DOM and randomness helpers shared by the virtual desktop and the ScreenGuard panel.

export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

export function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

/** Create an element from an HTML string (single root). */
export function el(html) {
  const t = document.createElement('template');
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}

/** Deterministic PRNG (mulberry32) so artwork and dataset renders are reproducible. */
export function rng(seed = 1) {
  let a = (typeof seed === 'string' ? hash(seed) : seed) >>> 0;
  const next = () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  next.int = (lo, hi) => lo + Math.floor(next() * (hi - lo + 1));
  next.pick = (arr) => arr[Math.floor(next() * arr.length)];
  next.range = (lo, hi) => lo + next() * (hi - lo);
  return next;
}

export function hash(s) {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

export function initials(name) {
  const parts = String(name).replace(/[^\p{L}\p{N} ]/gu, ' ').trim().split(/\s+/);
  return ((parts[0]?.[0] || '?') + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase();
}

export const AVATAR_GRADS = [
  ['#6366f1', '#a855f7'], ['#0ea5e9', '#22d3ee'], ['#f97316', '#facc15'], ['#10b981', '#84cc16'],
  ['#ec4899', '#f43f5e'], ['#8b5cf6', '#ec4899'], ['#14b8a6', '#3b82f6'], ['#f59e0b', '#ef4444'],
  ['#64748b', '#94a3b8'], ['#2563eb', '#7c3aed'],
];

export function avatar(name, size = 36, cls = '') {
  const [a, b] = AVATAR_GRADS[hash(String(name)) % AVATAR_GRADS.length];
  return `<span class="avatar ${cls}" style="width:${size}px;height:${size}px;font-size:${Math.round(size * 0.38)}px;background:linear-gradient(135deg,${a},${b})">${esc(initials(name))}</span>`;
}

export function fmtTime(d = new Date()) {
  return d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
}

export function domainOf(url) {
  try { return new URL(url.includes('://') ? url : `https://${url}`).hostname; } catch { return url; }
}
