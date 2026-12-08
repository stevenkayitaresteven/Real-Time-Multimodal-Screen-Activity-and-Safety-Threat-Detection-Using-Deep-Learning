// Websites rendered inside the Orbit browser. Each renderer turns a plain data object into HTML,
// so the same pages can be filled with curated demo content or with randomised dataset content.
import { icon } from '../icons.js';
import { esc, avatar } from '../util.js';
import { landscape, photo, qr } from '../art.js';

const lines = (arr, cls = '') => (arr || []).map((l) => `<p class="${cls}">${esc(l)}</p>`).join('');

function masthead(site, color = '#111827', nav = ['World', 'Technology', 'Science', 'Business', 'Sport', 'Culture']) {
  return `<header class="st-mast" style="--site:${color}"><div class="st-mast-top"><span class="st-logo">${esc(site)}</span>
    <span class="st-mast-r">${icon('search', 16)} <button class="st-sub">Subscribe</button></span></div>
    <nav class="st-nav">${nav.map((n) => `<a>${esc(n)}</a>`).join('')}</nav></header>`;
}

export const SITES = {
  search(d) {
    return `<div class="st-search">
      <div class="st-search-top"><span class="st-search-logo">Seek<b>r</b></span>
        <div class="st-search-box">${icon('search', 16)}<span>${esc(d.query)}</span></div></div>
      <div class="st-search-tabs"><a class="on">All</a><a>Images</a><a>News</a><a>Videos</a><a>Maps</a></div>
      <p class="st-search-meta">About ${esc(d.count || '2,140,000')} results (0.38 seconds)</p>
      ${(d.results || []).map((r) => `<div class="st-result"><div class="st-r-url">${esc(r.url)}</div>
        <a class="st-r-title" data-href="${esc(r.href || r.url)}">${esc(r.title)}</a><p>${esc(r.snippet)}</p></div>`).join('')}
    </div>`;
  },

  article(d) {
    const seed = d.seed ?? 7;
    return `<div class="st-article">${masthead(d.site, d.color)}
      <div class="st-art-grid"><article>
        <div class="st-kicker">${esc(d.section || 'Technology')}</div>
        <h1>${esc(d.headline)}</h1>
        ${d.dek ? `<p class="st-dek">${esc(d.dek)}</p>` : ''}
        <div class="st-byline">${avatar(d.author || 'Staff Writer', 28)}<span>By <b>${esc(d.author || 'Staff Writer')}</b> · ${esc(d.date || 'Dec 8, 2026')} · ${esc(d.read || '6 min read')}</span></div>
        <figure class="st-hero">${photo(seed, 800, 380)}<figcaption>${esc(d.caption || '')}</figcaption></figure>
        ${lines(d.paragraphs)}
      </article>
      <aside class="st-side"><h4>Trending</h4>${(d.trending || []).map((t, i) => `<div class="st-trend"><span>${i + 1}</span><a>${esc(t)}</a></div>`).join('')}
        <div class="st-ad">Advertisement</div></aside></div></div>`;
  },

  wiki(d) {
    return `<div class="st-wiki"><div class="st-wiki-top"><span class="st-wiki-logo">${icon('globe', 22)} Openpedia</span><div class="st-wiki-search">${icon('search', 14)} Search Openpedia</div></div>
      <h1>${esc(d.title)}</h1><p class="st-wiki-from">From Openpedia, the free encyclopedia</p>
      <div class="st-wiki-body">
        <table class="st-infobox"><caption>${esc(d.title)}</caption><tr><td colspan="2" class="st-ib-img">${landscape(d.seed ?? 3, 260, 150)}</td></tr>
          ${(d.infobox || []).map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(v)}</td></tr>`).join('')}</table>
        ${lines(d.paragraphs)}
        <div class="st-toc"><b>Contents</b>${(d.toc || []).map((t, i) => `<div>${i + 1} ${esc(t)}</div>`).join('')}</div>
      </div></div>`;
  },

  shop(d) {
    return `<div class="st-shop">${masthead(d.site, d.color || '#0f766e', ['Deals', 'Electronics', 'Home', 'Books', 'Fashion'])}
      <div class="st-shop-hero"><h2>${esc(d.headline || 'Winter sale — up to 40% off')}</h2><p>${esc(d.sub || 'Free delivery on orders over $35')}</p></div>
      <div class="st-grid">${(d.products || []).map((p, i) => `<div class="st-prod"><div class="st-prod-img">${photo((d.seed ?? 11) + i, 300, 220)}</div>
        <b>${esc(p.name)}</b><span class="st-price">${esc(p.price)}</span><span class="st-stars">★★★★☆ <i>(${esc(p.reviews || '1,204')})</i></span><button>Add to cart</button></div>`).join('')}</div></div>`;
  },

  login(d) {
    const fields = d.fields || ['Email or phone', 'Password'];
    return `<div class="st-login" style="--brand:${d.color || '#1d4ed8'}"><div class="st-login-card">
      <div class="st-brand">${esc(d.brand)}</div>
      <h2>${esc(d.heading || `Sign in to ${d.brand}`)}</h2>
      ${d.notice ? `<div class="st-login-notice ${d.warn ? 'warn' : ''}">${d.warn ? icon('triangle-alert', 16) : icon('info', 16)}<span>${esc(d.notice)}</span></div>` : ''}
      ${fields.map((f) => `<label>${esc(f)}<div class="st-input">${esc(d.values?.[f] || '')}</div></label>`).join('')}
      <button class="st-login-btn">${esc(d.button || 'Sign in')}</button>
      <div class="st-login-links"><a>Forgot password?</a><a>Create an account</a></div>
      ${d.footer ? `<p class="st-login-foot">${esc(d.footer)}</p>` : ''}
    </div><p class="st-login-legal">Privacy · Terms · Help · © 2026 ${esc(d.brand)}</p></div>`;
  },

  alert(d) {
    return `<div class="st-alert"><div class="st-alert-bar">${icon('shield-alert', 22)} <b>${esc(d.vendor || 'Windows Defender')}</b> — Security Center</div>
      <div class="st-alert-box"><div class="st-alert-ic">${icon('octagon-alert', 64)}</div>
      <h1>${esc(d.title)}</h1>${lines(d.lines)}
      <div class="st-alert-phone">${icon('phone', 22)} ${esc(d.phone)}</div>
      <div class="st-alert-btns"><button class="st-red">Call Support Now</button><button>Cancel</button></div></div></div>`;
  },

  giveaway(d) {
    return `<div class="st-give"><div class="st-give-head">${icon('gift', 26)} <span>${esc(d.site || 'crypto-rewards.live')}</span></div>
      <h1>${esc(d.title)}</h1>${lines(d.lines)}
      <div class="st-give-row"><div class="st-give-qr">${qr(d.seed ?? 5, 132)}</div>
      <div class="st-give-steps"><div><b>1.</b> Send any amount between ${esc(d.min || '0.1')} and ${esc(d.max || '20')} ${esc(d.coin || 'BTC')}</div>
      <div><b>2.</b> We send back ${esc(d.mult || '2x')} to the same address</div>
      <div class="st-give-wallet">${esc(d.wallet || '')}</div>
      <div class="st-give-timer">${icon('timer', 16)} Event ends in 00:${esc(d.mins || '14')}:${esc(d.secs || '52')}</div></div></div></div>`;
  },

  downloads(d) {
    return `<div class="st-dl">${masthead(d.site, d.color || '#1e3a8a', ['About', 'Downloads', 'Documentation', 'Community', 'News'])}
      <div class="st-dl-body"><h1>${esc(d.headline)}</h1><p>${esc(d.sub || '')}</p>
      <button class="st-dl-big" data-download="0">${icon('download', 18)} Download ${esc(d.files?.[0]?.name || '')}</button>
      <table class="st-dl-table"><tr><th>Release</th><th>Size</th><th>Platform</th></tr>
      ${(d.files || []).map((f, i) => `<tr><td><a data-download="${i}">${esc(f.name)}</a></td><td>${esc(f.size)}</td><td>${esc(f.platform || 'Windows')}</td></tr>`).join('')}</table></div></div>`;
  },

  image(d) {
    return `<div class="st-image"><img src="${d.src}" alt="${esc(d.name || 'image')}"></div>`;
  },

  offline(d) {
    return `<div class="st-offline"><div class="st-offline-ic">${icon('cloud-off', 44)}</div><h1>This page isn't in the lab</h1>
      <p><b>${esc(d.domain)}</b> is not part of the Live Lab's offline web, so nothing was loaded.</p>
      <p class="st-offline-url">${esc(d.url)}</p><p class="st-offline-note">Links people send you open here, so you can see where they really lead.</p></div>`;
  },

  blank(d) {
    return `<div class="st-blank"><div class="st-blank-logo">${icon('globe', 46)}</div><div class="st-search-box st-blank-box">${icon('search', 16)}<span>Search the web or type a URL</span></div>
      <div class="st-speed">${(d.tiles || ['Daily Lattice', 'Openpedia', 'Seekr', 'Streamly', 'Circle', 'MarketHub']).map((t) => `<div class="st-tile"><span>${avatar(t, 40)}</span>${esc(t)}</div>`).join('')}</div></div>`;
  },
};

/** Modal overlays drawn on top of a page (fake updates, fake CAPTCHAs, scam pop-ups, cookie notices). */
export function overlay(o) {
  if (!o) return '';
  const kind = o.kind || 'notice';
  const ic = { update: 'cloud-download', clickfix: 'shield-check', warning: 'triangle-alert', notice: 'info' }[kind] || 'info';
  return `<div class="st-overlay ${o.dim === false ? 'nodim' : ''}"><div class="st-modal st-modal-${kind}">
    <div class="st-modal-head">${icon(ic, 18)}<b>${esc(o.title)}</b></div>
    <div class="st-modal-body">${(o.lines || []).map((l) => `<p ${/^(powershell|mshta|cmd |curl|iwr)/i.test(l) ? 'class="st-code"' : ''}>${esc(l)}</p>`).join('')}</div>
    <div class="st-modal-btns">${(o.buttons || ['OK']).map((b, i) => `<button class="${i === 0 ? 'primary' : ''}">${esc(b)}</button>`).join('')}</div></div></div>`;
}
