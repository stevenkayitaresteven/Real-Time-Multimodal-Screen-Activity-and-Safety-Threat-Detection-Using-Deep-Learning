// Writer — a word processor with an editable page.
import { registerApp } from '../os.js';
import { icon } from '../icons.js';
import { $, esc, avatar } from '../util.js';

const TAGS = { h1: 'h1', h2: 'h2', p: 'p', li: 'li', quote: 'blockquote' };

registerApp({
  id: 'docs', name: 'Writer', icon: 'file-text', grad: ['#6366f1', '#8b5cf6'], size: [0.7, 0.86],
  create(body, os) {
    let state = { filename: 'Untitled document', blocks: [] };
    body.classList.add('dc');
    body.innerHTML = `<div class="dc-top"><span class="dc-ic">${icon('file-text', 22)}</span><div><div class="dc-name"></div>
        <div class="dc-menus">${['File', 'Edit', 'View', 'Insert', 'Format', 'Tools', 'Help'].map((m) => `<span>${m}</span>`).join('')}</div></div>
        <span class="dc-top-r">${avatar('Steven K', 28)}${avatar('Justin I', 28)}<button class="dc-share">${icon('lock', 14)} Share</button></span></div>
      <div class="dc-tools">${icon('undo-2', 16)}${icon('redo-2', 16)}<i></i><span class="dc-sel">Normal text ${icon('chevron-down', 12)}</span><span class="dc-sel">Inter ${icon('chevron-down', 12)}</span><span class="dc-sel">11</span><i></i>
        <b data-cmd="bold">${icon('bold', 16)}</b><b data-cmd="italic">${icon('italic', 16)}</b><b data-cmd="underline">${icon('underline', 16)}</b><i></i>
        ${icon('align-left', 16)}${icon('align-center', 16)}${icon('list', 16)}${icon('list-ordered', 16)}<i></i>${icon('link-2', 16)}${icon('image', 16)}${icon('table', 16)}</div>
      <div class="dc-canvas"><div class="dc-page" contenteditable="true" spellcheck="false"></div></div>
      <div class="dc-status"><span class="dc-words"></span><span>English (US)</span><span>${icon('cloud-download', 13)} Saved to cloud</span></div>`;
    const page = $('.dc-page', body);
    body.querySelectorAll('[data-cmd]').forEach((b) => b.addEventListener('mousedown', (e) => { e.preventDefault(); document.execCommand(b.dataset.cmd); }));

    function words() {
      const n = (page.innerText.match(/\S+/g) || []).length;
      $('.dc-words', body).textContent = `${n} words`;
    }
    page.addEventListener('input', () => { words(); os.emit('change', { type: 'state', app: 'docs' }); });

    function render() {
      $('.dc-name', body).textContent = state.filename;
      page.innerHTML = state.blocks.map((b) => {
        const tag = TAGS[b.t] || 'p';
        return tag === 'li' ? `<ul><li>${esc(b.text)}</li></ul>` : `<${tag}>${esc(b.text)}</${tag}>`;
      }).join('');
      words();
      os.updateTitle('docs');
      os.emit('change', { type: 'state', app: 'docs' });
    }
    render();
    return {
      getState: () => state,
      setState(s) { state = { ...s }; render(); },
      title: () => `${state.filename} — Writer`,
      append(text) { page.insertAdjacentHTML('beforeend', `<p>${esc(text)}</p>`); words(); },
    };
  },
});
