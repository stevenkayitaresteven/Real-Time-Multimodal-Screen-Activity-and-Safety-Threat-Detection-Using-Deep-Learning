// Frame capture for the virtual desktop.
//
// Preferred: real pixels via screen capture of *this tab* (getDisplayMedia), restricted to the #desktop element with
// Element Capture (restrictTo) or cropped to it with Region Capture (cropTo). Both keep the ScreenGuard panel and the
// overlays (toasts, NSFW shield) out of the frame. Without either API, the desktop rectangle is cropped manually.
// Fallback (no permission prompt): a DOM snapshot of #desktop rendered by modern-screenshot.

export class Capture {
  constructor(target, { maxWidth = 1440, quality = 0.85 } = {}) {
    this.target = target;
    this.maxWidth = maxWidth;
    this.quality = quality;
    this.mode = null;       // 'tab' | 'dom'
    this.crop = null;       // 'element' | 'region' | 'manual' | 'none'
    this.surface = null;    // 'browser' | 'window' | 'monitor'
    this.canvas = document.createElement('canvas');
    this.ctx2d = this.canvas.getContext('2d', { alpha: false });
    this.onEnded = null;
  }

  static tabCaptureSupported() {
    return !!navigator.mediaDevices?.getDisplayMedia;
  }

  get label() {
    if (this.mode === 'dom') return 'DOM snapshot';
    if (this.mode !== 'tab') return 'Not capturing';
    if (this.surface && this.surface !== 'browser') return this.surface === 'monitor' ? 'Screen capture' : 'Window capture';
    return 'Tab capture';
  }

  async startTab() {
    const stream = await navigator.mediaDevices.getDisplayMedia({
      video: { displaySurface: 'browser', frameRate: { ideal: 8, max: 15 } },
      audio: false, preferCurrentTab: true, selfBrowserSurface: 'include', surfaceSwitching: 'exclude', monitorTypeSurfaces: 'include',
    });
    const [track] = stream.getVideoTracks();
    this.surface = track.getSettings().displaySurface || 'browser';
    this.crop = this.surface === 'browser' ? 'manual' : 'none';
    if (this.surface === 'browser') {
      try {
        if (window.RestrictionTarget && track.restrictTo) {
          await track.restrictTo(await window.RestrictionTarget.fromElement(this.target));
          this.crop = 'element';
        } else if (window.CropTarget && track.cropTo) {
          await track.cropTo(await window.CropTarget.fromElement(this.target));
          this.crop = 'region';
        }
      } catch (err) {
        // Another tab was shared, or the element is not eligible: fall back to a manual crop.
        console.info('[capture] element/region capture unavailable:', err.message);
      }
    }
    const video = document.createElement('video');
    video.muted = true;
    video.playsInline = true;
    video.srcObject = stream;
    await video.play();
    track.addEventListener('ended', () => { this.stop(); this.onEnded?.(); });
    this.stream = stream;
    this.video = video;
    this.mode = 'tab';
  }

  startDom() {
    this.stop();
    this.mode = 'dom';
  }

  stop() {
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    this.video = null;
    this.mode = null;
  }

  /** One JPEG data-URL of the desktop, or null when no frame is available yet. */
  async grab() {
    if (this.mode === 'tab') return this._grabVideo();
    if (this.mode === 'dom') return this._grabDom();
    return null;
  }

  _grabVideo() {
    const v = this.video;
    if (!v || !v.videoWidth) return null;
    let sx = 0, sy = 0, sw = v.videoWidth, sh = v.videoHeight;
    if (this.crop === 'manual') {
      const r = this.target.getBoundingClientRect();
      const kx = v.videoWidth / window.innerWidth, ky = v.videoHeight / window.innerHeight;
      sx = Math.max(0, r.left * kx); sy = Math.max(0, r.top * ky);
      sw = Math.min(v.videoWidth - sx, r.width * kx); sh = Math.min(v.videoHeight - sy, r.height * ky);
    }
    return this._encode(v, sx, sy, sw, sh);
  }

  async _grabDom() {
    if (!this.lib) this.lib = await import('../vendor/modern-screenshot.mjs');
    // Layout size, not the on-screen box: the desktop may be scaled down on the page (see pipeline.js), and the
    // snapshot must look the same either way.
    const width = this.target.offsetWidth, height = this.target.offsetHeight;
    const scale = Math.min(window.devicePixelRatio || 1, this.maxWidth / width);
    const canvas = await this.lib.domToCanvas(this.target, {
      width, height, scale, backgroundColor: '#000', timeout: 4000,
      filter: (n) => !(n.classList && n.classList.contains('sg-no-capture')),
    });
    return this._encode(canvas, 0, 0, canvas.width, canvas.height);
  }

  _encode(src, sx, sy, sw, sh) {
    const s = Math.min(1, this.maxWidth / sw);
    const w = Math.round(sw * s), h = Math.round(sh * s);
    if (this.canvas.width !== w || this.canvas.height !== h) { this.canvas.width = w; this.canvas.height = h; }
    this.ctx2d.drawImage(src, sx, sy, sw, sh, 0, 0, w, h);
    this.lastSize = [w, h];
    return this.canvas.toDataURL('image/jpeg', this.quality);
  }
}
