// "How it works": the six steps of the real-time pipeline (slide part a), lit up with the live values of every
// frame, and "Inside the AI": where ScreenThreatNet's task questions looked on the current screen (slide part b).
// Everything shown comes from the server's per-frame trace and the network's own attention; nothing is scripted.
import { icon } from './icons.js';
import { $, $$, esc, el, sleep } from './util.js';
import { ACT, THREAT, NSFW } from './guard.js';

const pct = (x) => `${Math.round((x || 0) * 100)}%`;
const fmtMs = (x) => (x == null ? '–' : x >= 1000 ? `${(x / 1000).toFixed(1)} s` : x < 1 ? '<1 ms' : `${Math.round(x)} ms`);
const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* blocked */ } } };

const STEPS = [
  { k: 'frame', title: 'Take a picture', mini: 'Snap', tech: 'Screen frame', icon: 'monitor', color: '#94a3b8',
    about: 'Several times a second ScreenGuard takes a picture of the screen, like a screenshot.' },
  { k: 'change', title: 'Anything new?', mini: 'New?', tech: 'Change test · dHash', icon: 'fingerprint', color: '#93a8d0',
    about: 'It compares a tiny 16 × 16 fingerprint of the screen with the last one. If nothing changed, it reuses the last answer and skips the heavy work.' },
  { k: 'ocr', title: 'Read the words', mini: 'Read', tech: 'OCR · Tesseract', icon: 'scan-text', color: '#fb923c',
    about: 'Text recognition (OCR) turns the words in the picture into text the AI can read.' },
  { k: 'net', title: 'AI looks and reads', mini: 'AI', tech: 'ScreenThreatNet', icon: 'brain', color: '#818cf8',
    about: 'The trained neural network looks at the picture and reads the words together, then answers: what is the person doing, and is anything dangerous?' },
  { k: 'rules', title: 'Check the links', mini: 'Links', tech: 'Rules + URLs · noisy-OR', icon: 'link-2', color: '#facc15',
    about: 'Quick checks for look-alike web addresses and pressure words. Either the AI or these checks can raise the risk on their own.' },
  { k: 'alert', title: 'Raise the alarm?', mini: 'Alarm', tech: 'Alert · EMA + hysteresis', icon: 'siren', color: '#f87171',
    about: 'The risk is smoothed over time, and the alarm only rings after two risky looks in a row, so a single odd frame never causes a false alarm.' },
];
const QUESTIONS = {
  activity: { q: 'What is the person doing?', short: 'Activity', icon: 'scan-eye', head: 'Activity head · 9 classes' },
  threat: { q: 'Is anything dangerous?', short: 'Threat', icon: 'shield-alert', head: 'Threat head · 5 classes' },
  nsfw: { q: 'Is it explicit?', short: 'NSFW', icon: 'eye-off', head: 'NSFW head · 3 classes' },
};

function shortReason(s) {
  const t = String(s).replace(/^[^:]*\.[a-z]{2,}[^:]*:\s*/i, '').replace(/^domain '[^']*'\s*/, '');
  return t.length > 30 ? `${t.slice(0, 29)}…` : t;
}
/** The 256 bits of a 16x16 dHash from the hex string the server sends (numpy packbits order). */
function bits(hex) {
  if (!hex) return null;
  const out = new Uint8Array(hex.length * 4);
  for (let i = 0; i < hex.length; i += 2) {
    const b = parseInt(hex.slice(i, i + 2), 16);
    for (let j = 0; j < 8; j++) out[(i / 2) * 8 + j] = (b >> (7 - j)) & 1;
  }
  return out;
}
function drawBits(canvas, now, ref, highlight) {
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, 16, 16);
  if (!now) { ctx.fillStyle = '#111a2e'; ctx.fillRect(0, 0, 16, 16); return; }
  for (let i = 0; i < 256; i++) {
    const diff = highlight && ref && ref[i] !== now[i];
    ctx.fillStyle = diff ? '#fbbf24' : now[i] ? '#cbd5e1' : '#1e293b';
    ctx.fillRect(i % 16, Math.floor(i / 16), 1, 1);
  }
}

class How {
  constructor(guard) {
    this.g = guard;
    this.open = guard.params.get('how') === '1' || (guard.params.get('how') !== '0' && store.get('sg.how') === 'open');
    this.slow = store.get('sg.how.slow') === '1';
    this.frames = new Map();     // id -> captured frame (data URL), for the "Snap" thumbnail
    this.inputs = new Map();     // id -> the 256x144 picture the network saw, for "Inside the AI"
    this.hist = [];              // smoothed and per-frame risk, for the alarm sparkline
    this.skipRun = 0;
    this.tok = 0;
    this.pending = null;
    this.playing = false;
    this.last = null;
    this.lastAnalyzed = null;
    this._render();
    guard.on('frame', (f) => { this.frames.set(f.id, f.image); if (this.frames.size > 6) this.frames.delete(this.frames.keys().next().value); });
    guard.on('result', (r) => this._onResult(r));
    guard.on('inside', (m) => this.inside?.update(m));
    guard.on('hello', (m) => {
      if (m.params) $('.hw-step[data-k="net"] .hw-tech span', this.root).textContent = `ScreenThreatNet · ${(m.params / 1e6).toFixed(2)} M`;
      if (this.inside) guard._send({ type: 'inside', on: true });
    });
  }

  // ---------------------------------------------------------------- layout
  _render() {
    const stage = document.getElementById('stage');
    const params = this.g.info?.params;
    this.root = el(`<section id="how" aria-label="How ScreenGuard works">
      <header class="hw-head">
        <button class="hw-toggle" aria-expanded="false" title="Show or hide each step of the pipeline">
          <span class="hw-logo">${icon('route', 15)}</span><b>How it works</b><small>every screen, step by step</small>${icon('chevron-down', 15)}
        </button>
        <ol class="hw-mini">${STEPS.map((s, i) => `<li data-i="${i}" style="--c:${s.color}" title="${esc(s.about)}"><i>${i + 1}</i><span>${s.mini}</span><em>–</em></li>`).join('')}</ol>
        <p class="hw-say"><span class="hw-say-n"></span><span class="hw-say-t">Press <b>Start</b> in the ScreenGuard panel and every step lights up as the screen is analysed.</span></p>
        <span class="hw-total" title="Server time for this screen, from picture to verdict">${icon('timer', 13)}<span>This screen</span><b>–</b></span>
        <button class="hw-slow" aria-pressed="false" title="Play each step slowly, with a sentence about what happens">${icon('hourglass', 13)}<span>Slow motion</span></button>
      </header>
      <ol class="hw-steps">${STEPS.map((s, i) => `<li class="hw-step" data-i="${i}" data-k="${s.k}" style="--c:${s.color}" title="${esc(s.about)}">
          <div class="hw-step-h"><span class="hw-num">${i + 1}</span><b>${s.title}</b></div>
          <div class="hw-tech">${icon(s.icon, 12)}<span>${s.k === 'net' && params ? `${s.tech} · ${(params / 1e6).toFixed(2)} M` : s.tech}</span><span class="hw-ms">–</span><span class="hw-reused" title="Nothing changed on screen, so this step was skipped and its last answer reused">${icon('history', 11)}reused</span></div>
          <div class="hw-vis"></div>
          <div class="hw-cap"></div>
        </li>`).join('')}</ol>
    </section>`);
    stage.insertBefore(this.root, document.getElementById('guard'));
    stage.classList.add('has-how');
    this._vis();
    $('.hw-toggle', this.root).addEventListener('click', () => this.setOpen(!this.open));
    $('.hw-mini', this.root).addEventListener('click', () => this.setOpen(true));
    $('.hw-slow', this.root).addEventListener('click', () => this.setSlow(!this.slow));
    this.setOpen(this.open, false);
    this.setSlow(this.slow);
    let raf = 0;
    const refit = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(() => this._fit()); };
    new ResizeObserver(refit).observe(this.root);
    window.addEventListener('resize', refit);
  }

  /** With the strip open, the monitor is shorter. Shrinking the desktop would change its layout and hand the network
   * a screen unlike the ones it was trained on (a wide, low desktop made it miss a phishing message), so the desktop
   * keeps the size it has with the strip closed and is scaled down to fit instead. Captures are unaffected: DOM
   * snapshots render the unscaled layout, and tab capture crops the desktop's on-screen box. */
  _fit() {
    const mon = document.getElementById('monitor'), scr = document.getElementById('screen');
    if (!scr) return;
    const reset = () => { scr.style.width = scr.style.height = scr.style.transform = ''; mon.style.width = mon.style.justifySelf = ''; };
    if (!this.open) { reset(); return; }
    const stage = document.getElementById('stage'), cs = getComputedStyle(stage);
    const pad = 3 * 2;  // the monitor's bezel
    const fullH = stage.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom) - (parseFloat(cs.rowGap) || 0) - $('.hw-head', this.root).offsetHeight - pad;
    const W = this.root.offsetWidth - pad;
    const availH = stage.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom) - (parseFloat(cs.rowGap) || 0) - this.root.offsetHeight - pad;
    if (availH >= fullH - 1 || fullH <= 0) { reset(); return; }
    const s = availH / fullH;
    scr.style.width = `${W}px`;
    scr.style.height = `${fullH}px`;
    scr.style.transform = `scale(${s})`;
    mon.style.width = `${Math.round(W * s + pad)}px`;
    mon.style.justifySelf = 'center';
  }

  _vis() {
    const V = (k) => $(`.hw-step[data-k="${k}"] .hw-vis`, this.root);
    V('frame').innerHTML = '<img alt="" hidden><span class="hw-empty">waiting for a picture</span>';
    V('change').innerHTML = `<figure><canvas width="16" height="16" class="hw-ref"></canvas><figcaption>before</figcaption></figure>
      <span class="hw-vs">vs</span><figure><canvas width="16" height="16" class="hw-now"></canvas><figcaption>now</figcaption></figure>`;
    V('ocr').innerHTML = '<pre class="hw-text"></pre>';
    V('net').innerHTML = `<div class="hw-ans" data-t="activity"><span>Doing</span><b>–</b><em></em></div>
      <div class="hw-ans" data-t="threat"><span>Danger</span><b>–</b><em></em></div>`;
    V('rules').innerHTML = '<div class="hw-flags"></div>';
    V('alert').innerHTML = `<svg class="hw-spark" viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true">
        <defs><linearGradient id="hwRisk" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f87171" stop-opacity=".45"/><stop offset="1" stop-color="#f87171" stop-opacity="0"/></linearGradient></defs>
        <line class="hw-l-on" x1="0" x2="100"/><line class="hw-l-off" x1="0" x2="100"/>
        <path class="hw-area" fill="url(#hwRisk)"/><polyline class="hw-raw"/><polyline class="hw-line"/></svg>
      <span class="hw-state">–</span><span class="hw-lab-on">alarm line</span>`;
    const cap = $('.hw-step[data-k="net"] .hw-cap', this.root);
    cap.innerHTML = `<button class="hw-inside-btn">${icon('scan-search', 13)}See inside the AI</button>`;
    $('button', cap).addEventListener('click', (e) => { e.stopPropagation(); this.openInside(); });
  }

  setOpen(open, remember = true) {
    this.open = open;
    this.root.classList.toggle('open', open);
    $('.hw-toggle', this.root).setAttribute('aria-expanded', String(open));
    if (remember) store.set('sg.how', open ? 'open' : 'closed');
    if (open && this.last) this._paintAll(this.last);
    this._fit();
    window.dispatchEvent(new Event('resize'));
  }

  setSlow(slow) {
    this.slow = slow;
    store.set('sg.how.slow', slow ? '1' : '0');
    const b = $('.hw-slow', this.root);
    b.classList.toggle('on', slow);
    b.setAttribute('aria-pressed', String(slow));
    this.root.classList.toggle('slow', slow);
  }

  // ---------------------------------------------------------------- live updates
  _onResult(r) {
    if (!r.trace) return;
    if (r.analyzed && r.model_input) {
      this.inputs.set(r.id, r.model_input);
      if (this.inputs.size > 6) this.inputs.delete(this.inputs.keys().next().value);
      this.lastAnalyzed = r;
    }
    this.skipRun = r.analyzed ? 0 : this.skipRun + 1;
    const a = r.trace.alert;
    this.hist.push({ risk: a.risk, raw: a.risk_raw ?? a.risk });
    if (this.hist.length > 40) this.hist.shift();
    this.last = r;
    $('.hw-total b', this.root).textContent = fmtMs(r.server_ms);
    if (this.slow && this.playing) { this.pending = r; return; }
    this._play(r);
  }

  async _play(r) {
    const tok = ++this.tok;
    const order = r.analyzed ? [0, 1, 2, 3, 4, 5] : [0, 1, 5];
    const cached = !r.analyzed && this.skipRun >= 2;
    $$('.hw-step', this.root).forEach((s, i) => s.classList.toggle('cached', cached && i >= 2 && i <= 4));
    $$('.hw-mini li', this.root).forEach((s, i) => s.classList.toggle('cached', cached && i >= 2 && i <= 4));
    const dt = this.slow ? 1100 : 70;
    this.playing = true;
    for (const i of order) {
      if (tok !== this.tok) return;
      this._paint(i, r);
      this._hot(i, dt);
      if (this.slow || i === order[order.length - 1]) this._say(i, r);
      await sleep(dt);
    }
    if (this.slow) await sleep(900);
    if (tok !== this.tok) return;
    this.playing = false;
    if (this.pending) { const p = this.pending; this.pending = null; this._play(p); }
  }

  _hot(i, dt) {
    for (const box of [$(`.hw-step[data-i="${i}"]`, this.root), $(`.hw-mini li[data-i="${i}"]`, this.root)]) {
      box.classList.remove('hot');
      void box.offsetWidth;
      box.classList.add('hot');
      clearTimeout(box._t);
      box._t = setTimeout(() => box.classList.remove('hot'), Math.max(420, dt * 1.6));
    }
  }

  _paintAll(r) { for (let i = 0; i < STEPS.length; i++) if (r.analyzed || i < 2 || i === 5) this._paint(i, r); }

  _paint(i, r) {
    const k = STEPS[i].k;
    const step = $(`.hw-step[data-k="${k}"]`, this.root);
    const vis = $('.hw-vis', step), cap = $('.hw-cap', step), msEl = $('.hw-ms', step);
    const mini = $(`.hw-mini li[data-i="${i}"] em`, this.root);
    const L = r.latency_ms || {}, tr = r.trace, mode = r.decision;
    if (k === 'frame') {
      const src = this.frames.get(r.id);
      const img = $('img', vis);
      if (src) { img.src = src; img.hidden = false; $('.hw-empty', vis).hidden = true; }
      const [w, h] = r.frame_size || [];
      cap.textContent = `${w} × ${h} pixels`;
      msEl.textContent = fmtMs(L.decode);
      mini.textContent = `#${r.stats?.frames ?? ''}`;
    } else if (k === 'change') {
      const c = tr.change, now = bits(c.hash), ref = bits(c.ref);
      drawBits($('.hw-ref', vis), ref, null, false);
      drawBits($('.hw-now', vis), now, ref, true);
      const reused = r.stats?.frames ? 1 - r.stats.analyzed / r.stats.frames : 0;
      const why = this._why(r);
      const line = {
        first: 'First look at this screen → analyse it',
        changed: `${c.bits} of 256 squares changed → analyse it`,
        recheck: `${c.max_interval_s} s re-check → analyse again`,
        same: 'Same as before → reuse the last answer',
      }[why];
      cap.innerHTML = `<span class="hw-why ${why === 'same' ? 'same' : 'go'}">${esc(line)}</span><span class="hw-sub">Reused for ${pct(reused)} of all frames</span>`;
      msEl.textContent = fmtMs(L.change);
      mini.textContent = why === 'same' ? 'same' : why === 'changed' ? `yes · ${c.bits}/256` : why === 'first' ? 'first' : 're-check';
    } else if (k === 'ocr') {
      const txt = (r.text_preview || '').trim();
      $('.hw-text', vis).textContent = txt ? txt.split('\n').filter(Boolean).slice(0, 5).join('\n') : '';
      vis.classList.toggle('empty', !txt);
      const dom = r.text_source === 'dom';
      cap.textContent = !txt ? 'No words on this screen' : dom ? `${r.ocr?.chars ?? txt.length} characters (page text, OCR skipped)` : `Read ${r.ocr?.chars ?? txt.length} characters`;
      msEl.textContent = dom ? 'skipped' : fmtMs(L.ocr);
      mini.textContent = txt ? `${r.ocr?.chars ?? txt.length} chars` : 'no text';
    } else if (k === 'net') {
      const net = tr.net || {};
      for (const t of ['activity', 'threat']) {
        const row = $(`.hw-ans[data-t="${t}"]`, vis), p = net[t];
        if (!p) continue;
        const [top, v] = Object.entries(p).sort((a, b) => b[1] - a[1])[0];
        const meta = (t === 'activity' ? ACT : THREAT)[top] || { name: top, color: '#e2e8f0', icon: 'circle-dot' };
        $('b', row).innerHTML = `${icon(meta.icon, 12)}${esc(meta.name)}`;
        $('b', row).style.color = meta.color;
        $('em', row).textContent = pct(v);
      }
      step.classList.toggle('off', mode === 'rules');
      msEl.textContent = fmtMs((L.preprocess || 0) + (L.model || 0));
      const thr = net.threat && Object.entries(net.threat).sort((a, b) => b[1] - a[1])[0];
      mini.textContent = mode === 'rules' ? 'off' : thr ? `${THREAT[thr[0]]?.name || thr[0]} ${pct(thr[1])}` : '–';
    } else if (k === 'rules') {
      const t = r.threat || {};
      const reasons = (t.reasons || []).map(shortReason).filter((s, j, a) => s && a.indexOf(s) === j).slice(0, 3);
      const flags = $('.hw-flags', vis);
      flags.innerHTML = mode === 'model' ? `<span class="hw-off">${icon('ban', 12)}Switched off: the AI decides alone</span>`
        : reasons.length ? reasons.map((s) => `<span class="hw-flag">${icon('flag', 11)}${esc(s)}</span>`).join('')
          : `<span class="hw-ok">${icon('circle-check', 12)}Nothing suspicious</span>`;
      step.classList.toggle('off', mode === 'model');
      const ai = tr.net?.threat ? 1 - tr.net.threat.benign : null;
      const ev = Object.values(t.rule_evidence || {});
      const rule = ev.length ? 1 - ev.reduce((q, v) => q * (1 - v), 1) : 0;
      const fused = tr.alert.risk_raw;
      cap.innerHTML = mode === 'model' ? `Risk ${pct(ai)} from the AI only` : mode === 'rules' ? `Risk ${pct(fused)} from the checks only`
        : `<span title="Noisy-OR: 1 − (1 − AI)(1 − checks). Either one alone can raise the risk.">AI ${pct(ai)} + checks ${pct(rule)} → <b>risk ${pct(fused)}</b></span>`;
      msEl.textContent = fmtMs(L.rules);
      mini.textContent = mode === 'model' ? 'off' : reasons.length ? `${reasons.length} flag${reasons.length > 1 ? 's' : ''}` : 'clean';
    } else if (k === 'alert') {
      this._spark(vis, tr.alert);
      const a = tr.alert, st = $('.hw-state', vis);
      const name = THREAT[a.label]?.name || THREAT[r.threat?.label]?.name || 'Threat';
      if (a.active) { st.className = 'hw-state on'; st.innerHTML = `${icon('siren', 12)}Alarm · ${esc(name)}`; }
      else if (a.above > 0) { st.className = 'hw-state warn'; st.innerHTML = `${icon('hourglass', 12)}Watching · ${a.above} of ${a.min_on}`; }
      else { st.className = 'hw-state ok'; st.innerHTML = `${icon('shield-check', 12)}All clear`; }
      cap.textContent = `Rings after ${a.min_on} risky looks in a row (risk ≥ ${pct(a.on)}); stops after ${a.min_off} safe ones`;
      msEl.textContent = '<1 ms';
      mini.textContent = a.active ? 'ON' : a.above > 0 ? `${a.above}/${a.min_on}` : 'off';
      $(`.hw-mini li[data-i="5"]`, this.root).classList.toggle('alarm', a.active);
      step.classList.toggle('alarm', a.active);
    }
  }

  _why(r) {
    const c = r.trace.change;
    if (!r.analyzed) return 'same';
    if (c.bits < 0 || !c.ref) return 'first';
    if (c.bits >= c.bits_on || c.delta >= c.delta_on) return 'changed';
    return 'recheck';
  }

  _spark(vis, a) {
    const n = this.hist.length;
    const x = (j) => (n <= 1 ? 100 : (j / (n - 1)) * 100);
    const y = (v) => 2 + (1 - Math.max(0, Math.min(1, v))) * 36;
    const pts = (key) => this.hist.map((h, j) => `${x(j).toFixed(1)},${y(h[key]).toFixed(1)}`).join(' ');
    const svg = $('svg', vis);
    $('.hw-line', svg).setAttribute('points', pts('risk'));
    $('.hw-raw', svg).setAttribute('points', pts('raw'));
    $('.hw-area', svg).setAttribute('d', n ? `M0,40 L${pts('risk').replaceAll(' ', ' L')} L100,40 Z` : '');
    for (const [cls, v] of [['.hw-l-on', a.on], ['.hw-l-off', a.off]]) {
      const l = $(cls, svg);
      l.setAttribute('y1', y(v));
      l.setAttribute('y2', y(v));
    }
    $('.hw-lab-on', vis).style.top = `${(y(a.on) / 40) * 100}%`;
  }

  _say(i, r) {
    const s = STEPS[i], tr = r.trace;
    let t = '';
    if (s.k === 'frame') t = `ScreenGuard took a picture of the screen (${(r.frame_size || []).join(' × ')} pixels).`;
    else if (s.k === 'change') {
      const why = this._why(r);
      t = why === 'same' ? 'Nothing changed since the last look, so it reuses the last answer. The AI does not need to run again.'
        : why === 'first' ? 'This is the first look at the screen, so it is analysed in full.'
          : why === 'changed' ? `${tr.change.bits} of the 256 fingerprint squares changed, so the new screen is analysed.`
            : `Little changed, but every ${tr.change.max_interval_s} seconds it takes a fresh look anyway.`;
    } else if (s.k === 'ocr') {
      const n = r.ocr?.chars ?? (r.text_preview || '').length;
      t = n ? `It read ${n} characters of text on the screen.` : 'There are no words on this screen, so the AI will rely on the picture.';
    } else if (s.k === 'net') {
      const top = (t2) => Object.entries(tr.net?.[t2] || {}).sort((a, b) => b[1] - a[1])[0] || ['', 0];
      const [act, pa] = top('activity'), [thr, pt] = top('threat');
      t = r.decision === 'rules' ? 'The AI is switched off in this mode: only the hand-written checks decide.'
        : `The trained network looked at the picture and read the words. Its answer: ${ACT[act]?.name || act} (${pct(pa)} sure), ${thr === 'benign' ? 'nothing dangerous' : THREAT[thr]?.name || thr} (${pct(pt)} sure).`;
    } else if (s.k === 'rules') {
      const reasons = (r.threat?.reasons || []).map(shortReason);
      t = r.decision === 'model' ? 'The extra checks are switched off: the AI decides alone.'
        : reasons.length ? `The link and wording checks also found: ${reasons.slice(0, 3).join('; ')}.` : 'The link and wording checks found nothing suspicious.';
    } else {
      const a = tr.alert, name = THREAT[a.label || r.threat?.label]?.name || 'a threat';
      t = a.active ? `Alarm raised: ${name}. The risk stayed above ${pct(a.on)} on ${a.min_on} looks in a row.`
        : a.above > 0 ? `Risk ${pct(a.risk)}: one risky look so far. It waits for ${a.min_on - a.above} more before raising an alarm.`
          : `Risk ${pct(a.risk)}: all clear.`;
    }
    $('.hw-say-n', this.root).textContent = String(i + 1);
    $('.hw-say-n', this.root).style.setProperty('--c', s.color);
    const box = $('.hw-say-t', this.root);
    box.textContent = t;
    box.classList.remove('in');
    void box.offsetWidth;
    box.classList.add('in');
  }

  openInside() {
    if (!this.inside) this.inside = new Inside(this);
  }
}

// ------------------------------------------------------------------ Inside the AI
class Inside {
  constructor(how) {
    this.how = how;
    this.g = how.g;
    this.task = store.get('sg.inside.task') || 'threat';
    this.frozen = false;
    this.m = null;
    const params = this.g.info?.params;
    this.el = el(`<div class="g-modal hw-modal" role="dialog" aria-label="Inside the AI"><div class="hw-in">
      <header class="hw-in-h">
        <span class="hw-in-logo">${icon('brain', 20)}</span>
        <div><b>Inside the AI</b><small>ScreenThreatNet · ${params ? `${(params / 1e6).toFixed(2)} million numbers` : 'all numbers'} learned from labelled example screens, not written by hand</small></div>
        <button class="hw-live on" title="Freeze this screen to explain it">${icon('radar', 13)}<span>Live</span></button>
        <button class="g-icbtn hw-x" aria-label="Close">${icon('x', 18)}</button>
      </header>
      <nav class="hw-qs" role="tablist" aria-label="Question">${Object.entries(QUESTIONS).map(([t, q]) => `<button data-t="${t}" role="tab">${icon(q.icon, 14)}<span>${q.q}</span></button>`).join('')}</nav>
      <div class="hw-in-grid">
        <section class="hw-panel hw-see"><h4><i>1</i>It looks<small>Vision encoder · TinyCNN → 40 picture tokens</small></h4>
          <div class="hw-pic"><img alt="What the network sees"><div class="hw-tiles"></div></div>
          <p>The screen is shrunk to 256 × 144 pixels and cut into <b>40 tiles</b>. Bright tiles are where this question looked.</p></section>
        <section class="hw-panel hw-read"><h4><i>2</i>It reads<small>Byte encoder · 8 letters per token → up to 128 text tokens</small></h4>
          <div class="hw-tape"></div>
          <p>The text is cut into <b>pieces of 8 letters</b>. Bright pieces are what this question read most.</p></section>
        <section class="hw-panel hw-mix"><h4><i>3</i>It weighs both<small>Attention fusion · Transformer × 2, 4 heads, one question token per task</small></h4>
          <p class="hw-mix-t"></p>
          <div class="hw-split"><i class="w"></i><i class="p"></i></div>
          <div class="hw-split-l"><span>${icon('scan-text', 12)}words</span><span>${icon('image', 12)}picture</span></div>
          <div class="hw-top"></div></section>
        <section class="hw-panel hw-out"><h4><i>4</i>It answers<small class="hw-head-name"></small></h4><div class="hw-bars"></div></section>
      </div>
      <footer class="hw-in-f">${icon('info', 13)}<span>Brightness is the attention of the question token in the last fusion layer, averaged over its 4 heads. It shows where the network looked; it is not a complete proof of why.</span></footer>
    </div></div>`);
    this.g.overlays.appendChild(this.el);
    this.onKey = (e) => { if (e.key === 'Escape') this.close(); };
    document.addEventListener('keydown', this.onKey);
    $('.hw-x', this.el).addEventListener('click', () => this.close());
    this.el.addEventListener('click', (e) => { if (e.target === this.el) this.close(); });
    $('.hw-live', this.el).addEventListener('click', () => this.setFrozen(!this.frozen));
    $$('.hw-qs button', this.el).forEach((b) => b.addEventListener('click', () => this.setTask(b.dataset.t)));
    this.setTask(this.task);
    if (!this.g._send({ type: 'inside', on: true }) || !this.how.lastAnalyzed) this._placeholder();
  }

  _placeholder() {
    $('.hw-mix-t', this.el).textContent = this.g.connected ? 'Start ScreenGuard and open an app: the network\'s attention appears here for every new screen.'
      : 'Waiting for the ScreenGuard server…';
  }

  setTask(t) {
    this.task = t;
    store.set('sg.inside.task', t);
    $$('.hw-qs button', this.el).forEach((b) => { b.classList.toggle('on', b.dataset.t === t); b.setAttribute('aria-selected', String(b.dataset.t === t)); });
    this.render();
  }

  setFrozen(f) {
    this.frozen = f;
    const b = $('.hw-live', this.el);
    b.classList.toggle('on', !f);
    b.innerHTML = f ? `${icon('pause', 13)}<span>Frozen</span>` : `${icon('radar', 13)}<span>Live</span>`;
    if (!f && this.queued) { this.m = this.queued; this.queued = null; this.render(); }
  }

  update(m) {
    if (this.frozen) { this.queued = m; return; }
    this.m = m;
    this.render();
  }

  render() {
    const m = this.m;
    if (!m) return;
    if (m.error) { $('.hw-mix-t', this.el).textContent = m.error; return; }
    const t = this.task, a = m.tasks?.[t];
    const trained = (m.trained || []).includes(t);
    const pic = this.how.inputs.get(m.id) || this.how.lastAnalyzed?.model_input;
    if (pic) $('.hw-pic img', this.el).src = pic;
    this.el.classList.toggle('untrained', !trained);

    const [rows, cols] = m.grid || [5, 8];
    const tiles = $('.hw-tiles', this.el);
    // TinyCNN has stride 32: the last row of tiles covers only the bottom 16 of the 144 rows.
    tiles.style.gridTemplateColumns = `repeat(${cols}, 1fr)`;
    tiles.style.gridTemplateRows = `repeat(${rows - 1}, 32fr) ${144 - 32 * (rows - 1)}fr`;
    const vis = trained && a ? a.visual : [];
    const order = vis.map((v, j) => [v, j]).sort((p, q) => q[0] - p[0]).slice(0, 3).map((p) => p[1]);
    tiles.innerHTML = Array.from({ length: rows * cols }, (_, j) => {
      const w = vis[j] ?? 1;
      return `<i class="${order.includes(j) ? 'top' : ''}" style="--w:${w.toFixed(3)}"></i>`;
    }).join('');

    const txt = trained && a ? a.text : [];
    $('.hw-tape', this.el).innerHTML = m.pieces?.length
      ? m.pieces.map((p, j) => `<span style="--w:${(txt[j] ?? 0).toFixed(3)}">${esc(p).replace(/↵/g, '<u>↵</u>')}</span>`).join('')
      : '<em>No text on this screen</em>';
    $('.hw-read p', this.el).innerHTML = m.pieces?.length
      ? `The text is cut into <b>${m.pieces.length} pieces of 8 letters</b> (room for ${m.n_text_tokens}). Bright pieces are what this question read most.`
      : 'No text was found, so the text tokens are switched off (masked) and the network uses the picture alone.';

    const mixT = $('.hw-mix-t', this.el);
    if (!trained) {
      const n = this.how.last?.nsfw;
      mixT.innerHTML = `This question's answer layer had no labelled training images, so the demo does not use it. A separate nudity detector (NudeNet) answers instead${n?.available ? `: <b>${esc(NSFW[n.label]?.name || n.label)}</b>` : ''}.`;
      $('.hw-split .w', this.el).style.flexGrow = 0;
      $('.hw-split .p', this.el).style.flexGrow = 0;
      $('.hw-top', this.el).innerHTML = '';
    } else {
      const sw = a.share_text || 0;
      mixT.innerHTML = m.has_text
        ? `To answer <b>“${QUESTIONS[t].q}”</b> it paid <b>${pct(sw)}</b> of its attention to the words and <b>${pct(1 - sw)}</b> to the picture.`
        : `There are no words on this screen, so it answered <b>“${QUESTIONS[t].q}”</b> from the picture alone.`;
      $('.hw-split .w', this.el).style.flexGrow = sw;
      $('.hw-split .p', this.el).style.flexGrow = 1 - sw;
      $('.hw-top', this.el).innerHTML = a.top?.length ? `<span>Read most:</span>${a.top.slice(0, 5).map(([p]) => `<b>${esc(p.trim())}</b>`).join('')}` : '';
    }

    $('.hw-head-name', this.el).textContent = QUESTIONS[t].head;
    const meta = t === 'activity' ? ACT : t === 'threat' ? THREAT : NSFW;
    const probs = Object.entries(a?.probs || {}).sort((p, q) => q[1] - p[1]).slice(0, t === 'activity' ? 4 : 5);
    $('.hw-bars', this.el).innerHTML = !trained
      ? `<p class="hw-untrained">${icon('info', 13)}Not trained · NudeNet decides in this demo</p>`
      : probs.map(([c, v], j) => `<div class="hw-bar ${j === 0 ? 'top' : ''}" style="--c:${meta[c]?.color || '#94a3b8'}"><span>${icon(meta[c]?.icon || 'circle-dot', 13)}${esc(meta[c]?.name || c)}</span><i><s style="width:${(v * 100).toFixed(1)}%"></s></i><b>${pct(v)}</b></div>`).join('');
  }

  close() {
    this.g._send({ type: 'inside', on: false });
    document.removeEventListener('keydown', this.onKey);
    this.el.remove();
    this.how.inside = null;
  }
}

export function attachHow(guard) {
  return new How(guard);
}
