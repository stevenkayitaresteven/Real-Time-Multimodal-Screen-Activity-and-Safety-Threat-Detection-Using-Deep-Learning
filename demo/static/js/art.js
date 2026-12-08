// Procedural artwork (seeded SVG) used for photos, thumbnails and video frames.
// Everything is generated locally: the demo ships no third-party photos.
import { rng } from './util.js';

const PALETTES = [
  { sky: ['#0f172a', '#4338ca', '#f472b6'], sun: '#fde68a', hills: ['#312e81', '#1e1b4b', '#0b0a24'] },   // dusk
  { sky: ['#0ea5e9', '#7dd3fc', '#e0f2fe'], sun: '#fef08a', hills: ['#15803d', '#166534', '#14532d'] },   // summer
  { sky: ['#f97316', '#fb923c', '#fde68a'], sun: '#fff7ed', hills: ['#7c2d12', '#431407', '#1c0a03'] },   // sunset
  { sky: ['#1e3a8a', '#3b82f6', '#bfdbfe'], sun: '#ffffff', hills: ['#475569', '#334155', '#0f172a'] },   // alpine
  { sky: ['#134e4a', '#14b8a6', '#ccfbf1'], sun: '#fef9c3', hills: ['#065f46', '#064e3b', '#022c22'] },   // teal
  { sky: ['#4c1d95', '#c026d3', '#fbcfe8'], sun: '#fff1f2', hills: ['#581c87', '#3b0764', '#1a0331'] },   // violet
];

function ridge(r, w, h, base, amp, n) {
  const pts = [];
  let y = base + r.range(-amp, amp) * 0.4;
  for (let i = 0; i <= n; i++) {
    y += r.range(-amp, amp) * 0.55;
    y = Math.max(base - amp, Math.min(base + amp, y));
    pts.push(`${((i / n) * w).toFixed(1)},${y.toFixed(1)}`);
  }
  return `M0,${h} L${pts.join(' L')} L${w},${h} Z`;
}

/** Layered mountain landscape. ``t`` shifts clouds/parallax for animated frames. */
export function landscape(seed, w = 640, h = 360, t = 0) {
  const r = rng(seed);
  const p = PALETTES[Math.floor(r() * PALETTES.length)];
  const id = `g${Math.floor(r() * 1e9)}`;
  const sunX = r.range(0.2, 0.8) * w, sunY = r.range(0.2, 0.45) * h, sunR = r.range(0.05, 0.1) * h;
  let clouds = '';
  for (let i = 0; i < 5; i++) {
    const cx = ((r() * w * 1.4 + t * (8 + i * 4)) % (w * 1.4)) - w * 0.2;
    const cy = r.range(0.08, 0.4) * h, s = r.range(0.6, 1.4);
    clouds += `<g opacity="${r.range(0.35, 0.7).toFixed(2)}" fill="#fff"><ellipse cx="${cx}" cy="${cy}" rx="${40 * s}" ry="${11 * s}"/><ellipse cx="${cx + 22 * s}" cy="${cy - 7 * s}" rx="${26 * s}" ry="${12 * s}"/></g>`;
  }
  const layers = p.hills.map((c, i) => {
    const base = h * (0.55 + i * 0.13);
    const rr = rng(seed * 7 + i);
    const shift = (t * (i + 1) * 3) % 40;
    return `<path transform="translate(${-shift},0)" d="${ridge(rr, w + 40, h, base, h * (0.12 - i * 0.025), 14 + i * 6)}" fill="${c}"/>`;
  }).join('');
  let birds = '';
  for (let i = 0; i < 4; i++) {
    const bx = (r() * w + t * 18) % w, by = r.range(0.15, 0.35) * h + Math.sin(t + i) * 4;
    birds += `<path d="M${bx},${by} q5,-5 10,0 q5,-5 10,0" stroke="#1f2937" stroke-width="1.6" fill="none" opacity=".55"/>`;
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" preserveAspectRatio="xMidYMid slice" width="100%" height="100%">
  <defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${p.sky[0]}"/><stop offset=".6" stop-color="${p.sky[1]}"/><stop offset="1" stop-color="${p.sky[2]}"/></linearGradient>
  <radialGradient id="${id}s"><stop offset="0" stop-color="${p.sun}"/><stop offset="1" stop-color="${p.sun}" stop-opacity="0"/></radialGradient></defs>
  <rect width="${w}" height="${h}" fill="url(#${id})"/><circle cx="${sunX}" cy="${sunY}" r="${sunR * 3}" fill="url(#${id}s)" opacity=".55"/>
  <circle cx="${sunX}" cy="${sunY}" r="${sunR}" fill="${p.sun}"/>${clouds}${birds}${layers}</svg>`;
}

/** Soft abstract "photo" (blurred blobs): food, city lights, bokeh. */
export function abstract(seed, w = 640, h = 400) {
  const r = rng(seed);
  const hues = [r.int(0, 360), r.int(0, 360), r.int(0, 360)];
  const id = `a${Math.floor(r() * 1e9)}`;
  let blobs = '';
  for (let i = 0; i < 9; i++) {
    const hue = hues[i % 3] + r.int(-20, 20);
    blobs += `<circle cx="${r() * w}" cy="${r() * h}" r="${r.range(0.12, 0.35) * w}" fill="hsl(${hue} 85% ${r.int(45, 70)}%)" opacity="${r.range(0.45, 0.9).toFixed(2)}"/>`;
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" preserveAspectRatio="xMidYMid slice" width="100%" height="100%">
  <defs><filter id="${id}" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="${w * 0.06}"/></filter></defs>
  <rect width="${w}" height="${h}" fill="hsl(${hues[0]} 40% 18%)"/><g filter="url(#${id})">${blobs}</g></svg>`;
}

/** City skyline at night. */
export function skyline(seed, w = 640, h = 400) {
  const r = rng(seed);
  let b = '', x = 0;
  while (x < w) {
    const bw = r.int(26, 70), bh = r.range(0.25, 0.75) * h;
    b += `<rect x="${x}" y="${h - bh}" width="${bw}" height="${bh}" fill="#0b1020"/>`;
    for (let wy = h - bh + 8; wy < h - 8; wy += 12) for (let wx = x + 5; wx < x + bw - 6; wx += 10)
      if (r() < 0.35) b += `<rect x="${wx}" y="${wy}" width="4" height="6" fill="#fcd34d" opacity="${r.range(0.4, 1).toFixed(2)}"/>`;
    x += bw + r.int(2, 8);
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" preserveAspectRatio="xMidYMid slice" width="100%" height="100%">
  <defs><linearGradient id="sk${seed}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#020617"/><stop offset="1" stop-color="#4c1d95"/></linearGradient></defs>
  <rect width="${w}" height="${h}" fill="url(#sk${seed})"/><circle cx="${w * 0.8}" cy="${h * 0.2}" r="${h * 0.07}" fill="#f8fafc" opacity=".9"/>${b}</svg>`;
}

export function photo(seed, w, h) {
  const k = Math.abs(seed) % 3;
  return k === 0 ? landscape(seed, w, h) : k === 1 ? abstract(seed, w, h) : skyline(seed, w, h);
}

/** QR-code-like pattern (not a decodable code). */
export function qr(seed, size = 120) {
  const r = rng(seed), n = 25, c = size / n;
  let cells = '';
  const finder = (x, y) => `<rect x="${x * c}" y="${y * c}" width="${7 * c}" height="${7 * c}" fill="#000"/><rect x="${(x + 1) * c}" y="${(y + 1) * c}" width="${5 * c}" height="${5 * c}" fill="#fff"/><rect x="${(x + 2) * c}" y="${(y + 2) * c}" width="${3 * c}" height="${3 * c}" fill="#000"/>`;
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const inF = (x < 8 && y < 8) || (x > n - 9 && y < 8) || (x < 8 && y > n - 9);
    if (!inF && r() < 0.48) cells += `<rect x="${x * c}" y="${y * c}" width="${c}" height="${c}"/>`;
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}"><rect width="${size}" height="${size}" fill="#fff"/><g fill="#000">${cells}</g>${finder(0, 0)}${finder(n - 7, 0)}${finder(0, n - 7)}</svg>`;
}

/** Draw an animated documentary frame onto a canvas (used by the video player). */
export function drawVideoFrame(ctx, w, h, seed, t) {
  const r = rng(seed);
  const p = PALETTES[Math.floor(r() * PALETTES.length)];
  const g = ctx.createLinearGradient(0, 0, 0, h);
  g.addColorStop(0, p.sky[0]); g.addColorStop(0.6, p.sky[1]); g.addColorStop(1, p.sky[2]);
  ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
  const sx = (0.25 + 0.5 * r()) * w, sy = (0.22 + 0.15 * Math.sin(t * 0.05)) * h;
  const sg = ctx.createRadialGradient(sx, sy, 0, sx, sy, h * 0.35);
  sg.addColorStop(0, p.sun); sg.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = sg; ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = p.sun; ctx.beginPath(); ctx.arc(sx, sy, h * 0.07, 0, Math.PI * 2); ctx.fill();
  for (let i = 0; i < 5; i++) { // clouds
    const cx = ((r() * w * 1.5 + t * (10 + i * 5)) % (w * 1.5)) - w * 0.25, cy = (0.08 + 0.3 * r()) * h, s = 0.6 + r() * 0.9;
    ctx.fillStyle = `rgba(255,255,255,${0.3 + 0.35 * r()})`;
    ctx.beginPath(); ctx.ellipse(cx, cy, 55 * s * w / 640, 14 * s * w / 640, 0, 0, Math.PI * 2); ctx.fill();
  }
  p.hills.forEach((c, i) => { // parallax ridges
    const rr = rng(seed * 7 + i), base = h * (0.55 + i * 0.13), amp = h * (0.12 - i * 0.025), n = 14 + i * 6;
    const shift = (t * (i + 1) * 4) % (w / n);
    ctx.fillStyle = c; ctx.beginPath(); ctx.moveTo(0, h);
    let y = base;
    for (let k = 0; k <= n + 1; k++) { y += (rr() * 2 - 1) * amp * 0.55; y = Math.max(base - amp, Math.min(base + amp, y)); ctx.lineTo((k / n) * w - shift, y); }
    ctx.lineTo(w, h); ctx.closePath(); ctx.fill();
  });
  ctx.strokeStyle = 'rgba(15,23,42,.6)'; ctx.lineWidth = Math.max(1.2, w / 500);
  for (let i = 0; i < 5; i++) { // birds
    const bx = (r() * w + t * 22) % w, by = (0.15 + 0.2 * r()) * h + Math.sin(t * 0.8 + i) * 6, s = w / 640 * 6;
    const flap = Math.sin(t * 3 + i) * s * 0.6;
    ctx.beginPath(); ctx.moveTo(bx - s, by - flap); ctx.quadraticCurveTo(bx - s / 2, by - s, bx, by); ctx.quadraticCurveTo(bx + s / 2, by - s, bx + s, by - flap); ctx.stroke();
  }
}
