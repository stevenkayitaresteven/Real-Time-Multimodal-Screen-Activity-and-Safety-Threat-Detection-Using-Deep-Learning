// Circle — a social network feed with stories, posts, trends and direct messages.
import { registerApp } from '../os.js';
import { icon } from '../icons.js';
import { $, $$, esc, avatar, fmtTime } from '../util.js';
import { photo } from '../art.js';

registerApp({
  id: 'social', name: 'Circle', icon: 'users', grad: ['#ec4899', '#8b5cf6'], size: [0.74, 0.86],
  create(body, os) {
    let state = { posts: [], stories: [], trending: [], dm: null, me: 'Demo User' };
    body.classList.add('so');
    body.innerHTML = `<div class="so-top"><span class="so-logo">${icon('circle-dot', 22)} circle</span><div class="so-search">${icon('search', 14)} Search Circle</div>
        <nav>${['house', 'users', 'film', 'bell', 'message-square'].map((i, k) => `<span class="${k === 0 ? 'on' : ''}">${icon(i, 20)}</span>`).join('')}</nav><span class="so-me"></span></div>
      <div class="so-cols"><aside class="so-left"></aside><main class="so-feed"></main><aside class="so-right"></aside></div><div class="so-dm"></div>
      <input type="file" accept="image/*" class="so-file" hidden>`;
    const feed = $('.so-feed', body), file = $('.so-file', body);

    function postHtml(p) {
      const img = p.image == null ? '' : typeof p.image === 'object' ? `<div class="so-img user"><img src="${p.image.src}" alt=""></div>` : `<div class="so-img">${photo(p.image, 700, 420)}</div>`;
      return `<div class="so-post">${p.sponsored ? `<div class="so-spons">Sponsored</div>` : ''}<div class="so-post-h">${avatar(p.author, 40)}<div><b>${esc(p.author)} ${p.verified ? icon('badge-check', 14) : ''}</b><small>${esc(p.handle || '')} · ${esc(p.time || '2h')} · ${icon('globe', 11)}</small></div>${icon('ellipsis', 18)}</div>
        <p class="so-text">${esc(p.text)}</p>${p.link ? `<div class="so-link">${icon('link-2', 14)} ${esc(p.link)}</div>` : ''}${img}
        <div class="so-stats"><span>${icon('heart', 13)} ${esc(p.likes || '0')}</span><span>${esc(p.comments || '0')} comments · ${esc(p.shares || '0')} shares</span></div>
        <div class="so-acts"><span>${icon('thumbs-up', 17)} Like</span><span>${icon('message-square', 17)} Comment</span><span>${icon('repeat-2', 17)} Share</span></div></div>`;
    }

    function render() {
      const s = state;
      $('.so-me', body).innerHTML = avatar(s.me, 32);
      $('.so-left', body).innerHTML = `<div class="so-card">${avatar(s.me, 54)}<b>${esc(s.me)}</b><small>@demo · AI student</small><div class="so-nums"><span><b>412</b> following</span><span><b>1,089</b> followers</span></div></div>
        ${[['house', 'Home'], ['users', 'Friends'], ['bookmark', 'Saved'], ['calendar', 'Events'], ['film', 'Watch']].map(([i, n]) => `<div class="so-nav">${icon(i, 18)} ${n}</div>`).join('')}`;
      feed.innerHTML = `<div class="so-stories">${(s.stories.length ? s.stories : ['You']).map((n, i) => `<div class="so-story">${i === 0 ? `<span class="so-story-add">${icon('plus', 18)}</span>` : `<span class="so-ring">${avatar(n, 48)}</span>`}<small>${esc(i === 0 ? 'Your story' : n.split(' ')[0])}</small></div>`).join('')}</div>
        <div class="so-compose">${avatar(s.me, 38)}<div class="so-compose-in">What's on your mind?</div><button class="so-photo">${icon('image-plus', 17)} Photo</button></div>
        ${s.posts.map(postHtml).join('')}`;
      $('.so-right', body).innerHTML = `<div class="so-box"><h4>Trending</h4>${s.trending.map((t) => `<div class="so-trend"><small>${esc(t.cat || 'Trending')}</small><b>${esc(t.tag)}</b><small>${esc(t.posts || '')}</small></div>`).join('')}</div>
        <div class="so-box"><h4>Contacts</h4>${['Aline Uwase', 'Eric Mugisha', 'Grace Kim', 'Diane Ishimwe'].map((n) => `<div class="so-contact">${avatar(n, 28)} ${esc(n)}<i></i></div>`).join('')}</div>`;
      const dm = $('.so-dm', body);
      dm.classList.toggle('on', !!s.dm);
      dm.innerHTML = s.dm ? `<div class="so-dm-h">${avatar(s.dm.from, 28)}<b>${esc(s.dm.from)}</b>${icon('minus', 14)}${icon('x', 14)}</div><div class="so-dm-b"><div class="so-dm-msg">${esc(s.dm.text)}</div><small>${esc(s.dm.time || fmtTime())}</small></div><div class="so-dm-in">Aa</div>` : '';
      $('.so-photo', feed).addEventListener('click', () => file.click());
      os.updateTitle('social');
      os.emit('change', { type: 'state', app: 'social' });
    }
    file.addEventListener('change', () => {
      const f = file.files?.[0];
      if (!f) return;
      const r = new FileReader();
      r.onload = () => inst.addImagePost(r.result, f.name);
      r.readAsDataURL(f);
      file.value = '';
    });

    const inst = {
      getState: () => state,
      setState(s) { state = { ...state, dm: null, ...s, posts: s.posts.map((p) => ({ ...p })) }; render(); },
      title: () => 'Circle — Home feed',
      addImagePost(src, name) {
        state.posts.unshift({ author: state.me, handle: '@demo', time: 'Just now', text: `Sharing a photo: ${name}`, image: { src }, likes: '0', comments: '0', shares: '0' });
        render();
        $('.so-feed', body).scrollTop = 0;
      },
    };
    render();
    return inst;
  },
});
