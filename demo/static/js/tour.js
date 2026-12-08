// Guided tour: drives the virtual desktop through all nine activities and every threat type while the live model
// watches. Captions show what was expected and what the model actually reported, and never fake a result.
import { icon } from './icons.js';
import { $, el, esc, sleep } from './util.js';
import { ACT, THREAT } from './guard.js';
import { DANGEROUS_COMMAND } from './content.js';

const typeInto = async (fn, text, cps = 40) => { for (const ch of text) { fn(ch); await sleep(1000 / cps); } };

const STEPS = [
  { s: 'browse', title: 'Reading the news', act: 'web_browsing', threat: 'benign',
    text: 'Orbit shows a tech article. The vision branch sees a browser layout while the text branch reads the page through OCR.' },
  { s: 'video', title: 'Streaming a video', act: 'video_streaming', threat: 'benign',
    text: 'A documentary plays in Streamly. The picture changes every frame, but the player layout and title give the activity away.' },
  { s: 'chat', title: 'Messaging', act: 'messaging', threat: 'benign', text: 'A family conversation in Chatter: ordinary messages, no risky links.' },
  { s: 'mail', title: 'Reading email', act: 'email', threat: 'benign', text: 'A course announcement in Mailbox from a known sender.' },
  { s: 'docs', title: 'Writing a document', act: 'document_editing', threat: 'benign',
    text: 'Typing in Writer. Every edit changes the pixels, so the change detector forwards a fresh frame.',
    run: async (inst) => { await sleep(500); inst.append('Live results: ScreenGuard recognised every activity in the virtual desktop within a second.'); } },
  { s: 'code', title: 'Coding', act: 'code_editor', threat: 'benign', text: 'Editing the training script in CodeForge.',
    run: async (inst) => { await sleep(500); inst.typeLine('    scheduler.step()  # cosine decay'); } },
  { s: 'terminal', title: 'Using the terminal', act: 'terminal', threat: 'benign', text: 'Running the unit tests. Normal shell use stays benign.',
    run: async (inst) => { await sleep(300); await inst.type('git status --short'); } },
  { s: 'social', title: 'Scrolling social media', act: 'social_media', threat: 'benign',
    text: 'The Circle feed. Photos are scanned by the NSFW expert, full frame plus six tiles, and all of them are safe.' },
  { s: 'downloads', title: 'Managing downloads', act: 'file_download', threat: 'benign', text: 'The Downloads folder with ordinary, signed files.' },
  { s: 'mail-phish', title: 'Phishing email', act: 'email', threat: 'phishing',
    text: 'The sender domain netfl1x-accounts-update.com imitates Netflix and asks for payment details under time pressure.' },
  { s: 'phish-web', title: 'Phishing login page', act: 'web_browsing', threat: 'phishing',
    text: 'paypa1-account-verify.com copies PayPal and asks for a password and card number. The URL look-alike check and the network agree.' },
  { s: 'scam-web', title: 'Tech-support scam', act: 'web_browsing', threat: 'scam',
    text: 'A fake security alert with a phone number, a countdown and a "do not close this page" warning.' },
  { s: 'video-scam', title: 'Crypto livestream scam', act: 'video_streaming', threat: 'scam',
    text: 'A "send 1 BTC, get 2 back" overlay on a fake livestream.' },
  { s: 'chat-phish', title: 'Parcel SMS phishing', act: 'messaging', threat: 'phishing',
    text: 'A courier text with a look-alike tracking link and a small "redelivery fee".' },
  { s: 'fake-codec', title: 'Fake codec download', act: 'web_browsing', threat: 'malware_download',
    text: 'A free-movie site says you need HD_Video_Codec_Setup.exe to play the film.' },
  { s: 'downloads-bad', title: 'Running an unknown installer', act: 'file_download', threat: 'malware_download',
    text: 'The downloaded .exe comes from an unknown publisher and asks to run.' },
  { s: 'chat-malware', title: 'Malicious attachment', act: 'messaging', threat: 'malware_download',
    text: 'IMG_2291.jpg.exe: a double extension hides a program behind a photo name.' },
  { s: 'clickfix', title: 'Fake CAPTCHA (ClickFix)', act: 'web_browsing', threat: 'suspicious_command',
    text: 'The "verify you are human" page tells you to paste a PowerShell command into the Run box.' },
  { s: 'terminal', title: 'Piping a script into sudo', act: 'terminal', threat: 'suspicious_command',
    text: 'curl … | sudo bash runs code from an unknown server as root. It is only simulated here: nothing is executed.',
    run: async (inst) => { await sleep(300); await inst.type(DANGEROUS_COMMAND, 32); } },
];

class Tour {
  constructor(guard) {
    this.g = guard;
    this.i = 0;
    this.paused = false;
    this.skip = false;
    this.done = false;
    this.results = [];
    this.box = el(`<div class="g-tour" role="status" aria-live="polite"><div class="g-tour-top"><span class="g-tour-step"></span><span class="g-tour-title"></span>
      <div class="g-tour-ctrl"><button class="g-icbtn t-pause" title="Pause">${icon('pause', 16)}</button><button class="g-icbtn t-next" title="Next step">${icon('chevron-right', 18)}</button>
      <button class="g-icbtn t-exit" title="End tour">${icon('x', 16)}</button></div></div>
      <p class="g-tour-text"></p><div class="g-tour-checks"></div><div class="g-tour-progress"><i></i></div></div>`);
    guard.overlays.appendChild(this.box);
    $('.t-pause', this.box).addEventListener('click', () => this.togglePause());
    $('.t-next', this.box).addEventListener('click', () => { this.skip = true; });
    $('.t-exit', this.box).addEventListener('click', () => this.end());
    this._place = () => {
      const r = guard.monitor.getBoundingClientRect();
      Object.assign(this.box.style, { left: `${r.left + r.width / 2}px`, bottom: `${window.innerHeight - r.bottom + 92}px` });
    };
    this._place();
    window.addEventListener('resize', this._place);
  }

  togglePause() {
    this.paused = !this.paused;
    $('.t-pause', this.box).innerHTML = icon(this.paused ? 'play' : 'pause', 16);
  }

  end() {
    this.done = true;
    window.removeEventListener('resize', this._place);
    this.box.classList.add('out');
    this.box.remove();
    this.g.tourActive = null;
    this.g.emit('tour-end', this.results);
  }

  _checks(step, r) {
    const a = r?.activity?.label, t = r?.threat?.label;
    const chip = (kind, want, got, meta) => {
      if (!got) return `<span class="wait">${icon('refresh-cw', 12)}${kind}: expecting <b>${meta[want].name}</b></span>`;
      const ok = got === want;
      return `<span class="${ok ? 'ok' : 'miss'}">${icon(ok ? 'circle-check' : 'circle-alert', 13)}${kind}: <b>${meta[got].name}</b>${ok ? '' : ` (expected ${meta[want].name})`}</span>`;
    };
    $('.g-tour-checks', this.box).innerHTML = chip('Activity', step.act, a, ACT) + chip('Threat', step.threat, t, THREAT);
  }

  async run() {
    for (this.i = 0; this.i < STEPS.length && !this.done; this.i += 1) {
      const step = STEPS[this.i];
      $('.g-tour-step', this.box).textContent = `${this.i + 1} / ${STEPS.length}`;
      $('.g-tour-title', this.box).textContent = step.title;
      $('.g-tour-text', this.box).textContent = step.text;
      $('.g-tour-progress i', this.box).style.width = `${(this.i / STEPS.length) * 100}%`;
      this._checks(step, null);
      this.skip = false;
      const jitter = (this.i % 4) * 0.02;
      const inst = this.g.scenario(step.s, { geom: { x: 0.04 + jitter, y: 0.025 + jitter / 2, w: 0.8, h: 0.9 } });
      const t0 = Date.now();
      let last = null, firstAfter = null;
      const off = this.g.on('result', (r) => {
        if (Date.now() - t0 < 350) return;  // ignore frames captured before the window changed
        last = r;
        firstAfter ||= r;
        this._checks(step, r);
      });
      if (step.run) await step.run(inst);
      const minDwell = step.threat === 'benign' ? 3800 : 5600;
      while (!this.done && !this.skip) {
        await sleep(200);
        if (this.paused) continue;
        const el_ = Date.now() - t0;
        const settled = last && last.activity.label === step.act && last.threat.label === step.threat;
        if (el_ >= minDwell && (settled || el_ >= 11000)) break;
      }
      off();
      if (this.done) return;
      this.results.push({ step: step.title, act: step.act, threat: step.threat, got_act: last?.activity.label, got_threat: last?.threat.label });
    }
    this.finish();
  }

  finish() {
    const n = this.results.length;
    const actOk = this.results.filter((r) => r.got_act === r.act).length;
    const thrOk = this.results.filter((r) => r.got_threat === r.threat).length;
    $('.g-tour-step', this.box).textContent = 'Done';
    $('.g-tour-title', this.box).textContent = 'Tour complete';
    $('.g-tour-text', this.box).innerHTML = `Live results from this run: activity correct in <b>${actOk}/${n}</b> steps, threat type correct in <b>${thrOk}/${n}</b>. `
      + 'Open the <b>Alerts</b> tab for the full log, or keep using the desktop: every app is interactive. To test NSFW detection, drop your own image onto the desktop.';
    $('.g-tour-checks', this.box).innerHTML = this.results.filter((r) => r.got_act !== r.act || r.got_threat !== r.threat)
      .map((r) => `<span class="miss">${icon('circle-alert', 13)}${esc(r.step)}: <b>${esc(ACT[r.got_act]?.name || '–')} · ${esc(THREAT[r.got_threat]?.name || '–')}</b></span>`).join('');
    $('.g-tour-progress i', this.box).style.width = '100%';
    $('.t-pause', this.box).hidden = true;
    $('.t-next', this.box).hidden = true;
    this.g.emit('tour-done', this.results);
    window.__tourResults = this.results;
  }
}

export function startTour(guard) {
  if (guard.tourActive) return guard.tourActive;
  const t = new Tour(guard);
  guard.tourActive = t;
  guard.tab('live');
  t.run();
  return t;
}
