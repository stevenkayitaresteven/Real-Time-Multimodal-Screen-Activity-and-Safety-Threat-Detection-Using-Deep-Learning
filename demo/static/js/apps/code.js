// CodeForge — a code editor with a file tree, tabs, syntax highlighting and an integrated terminal panel.
import { registerApp } from '../os.js';
import { icon } from '../icons.js';
import { $, $$, esc } from '../util.js';

const KW = /\b(import|from|as|def|class|return|for|in|if|else|elif|while|with|try|except|raise|lambda|yield|None|True|False|self|const|let|var|function|new|async|await|export|SELECT|FROM|WHERE|GROUP|BY|ORDER|AND|OR|int|void|include|Sub|End|Shell|echo|curl|wget)\b/g;

/** Tiny tokenizer-free highlighter: escape first, then wrap strings, comments, keywords and numbers. */
function highlight(line) {
  let s = esc(line);
  const parts = [];
  const hold = (cls) => (m) => { parts.push(`<span class="${cls}">${m}</span>`); return String.fromCharCode(0xe100 + parts.length - 1); };
  s = s.replace(/(&quot;.*?&quot;|&#39;.*?&#39;|`.*?`)/g, hold('tk-s'));
  s = s.replace(/(#(?![0-9]).*$|\/\/.*$|^\s*--.*$)/, hold('tk-c'));
  s = s.replace(KW, '<span class="tk-k">$1</span>').replace(/\b(\d+(\.\d+)?)\b/g, '<span class="tk-n">$1</span>')
    .replace(/\b([A-Za-z_]\w*)(?=\()/g, '<span class="tk-f">$1</span>');
  return s.replace(/[\ue100-\ue1ff]/g, (c) => parts[c.charCodeAt(0) - 0xe100]);
}

const EXT_ICON = { py: '#3b82f6', js: '#eab308', ts: '#3b82f6', ps1: '#60a5fa', sh: '#22c55e', md: '#94a3b8', json: '#f59e0b', yaml: '#f472b6', yml: '#f472b6', sql: '#a78bfa', c: '#60a5fa', txt: '#94a3b8', bas: '#a78bfa' };

registerApp({
  id: 'code', name: 'CodeForge', icon: 'code-xml', grad: ['#7c3aed', '#2563eb'], size: [0.78, 0.86], dark: true,
  create(body, os) {
    let state = { project: 'screenguard', tree: [], tabs: [], filename: 'train.py', lines: [], panel: null, branch: 'main' };
    body.classList.add('cf');
    body.innerHTML = `<nav class="cf-rail">${icon('file', 20)}${icon('search', 20)}${icon('git-branch', 20)}${icon('bug', 20)}${icon('layers', 20)}<span></span>${icon('settings', 20)}</nav>
      <aside class="cf-tree"><div class="cf-tree-head">EXPLORER</div><div class="cf-proj"></div><div class="cf-files"></div></aside>
      <main class="cf-main"><div class="cf-tabs"></div><div class="cf-crumbs"></div>
        <div class="cf-editor"><div class="cf-gutter"></div><div class="cf-code" contenteditable="true" spellcheck="false"></div></div>
        <div class="cf-panel"></div></main>
      <footer class="cf-status"></footer>`;
    const code = $('.cf-code', body);

    function render() {
      const s = state;
      $('.cf-proj', body).innerHTML = `${icon('chevron-down', 14)} ${esc(s.project.toUpperCase())}`;
      $('.cf-files', body).innerHTML = s.tree.map((f) => {
        const depth = (f.replace(/\/$/, '').match(/\//g) || []).length, isDir = f.endsWith('/'), name = isDir ? f.slice(0, -1).split('/').pop() : f.split('/').pop();
        const ext = name.split('.').pop();
        return `<div class="cf-file ${f === s.filename ? 'on' : ''}" style="padding-left:${14 + depth * 12}px">${isDir ? icon('chevron-right', 13) + icon('folder', 14) : `<i style="background:${EXT_ICON[ext] || '#94a3b8'}"></i>`}${esc(name)}</div>`;
      }).join('');
      const tabs = s.tabs.length ? s.tabs : [s.filename];
      $('.cf-tabs', body).innerHTML = tabs.map((t) => `<div class="cf-tab ${t === s.filename ? 'on' : ''}"><i style="background:${EXT_ICON[t.split('.').pop()] || '#94a3b8'}"></i>${esc(t.split('/').pop())}<span>${icon('x', 12)}</span></div>`).join('');
      $('.cf-crumbs', body).textContent = `${s.project} › ${s.filename.split('/').join(' › ')}`;
      $('.cf-gutter', body).innerHTML = s.lines.map((_, i) => `<div>${i + 1}</div>`).join('');
      code.innerHTML = s.lines.map((l) => `<div>${highlight(l) || '<br>'}</div>`).join('');
      const p = $('.cf-panel', body);
      p.classList.toggle('on', !!s.panel);
      p.innerHTML = s.panel ? `<div class="cf-panel-tabs"><span>PROBLEMS</span><span>OUTPUT</span><span class="on">TERMINAL</span></div>${s.panel.map((l) => `<div>${esc(l)}</div>`).join('')}` : '';
      const ext = s.filename.split('.').pop();
      $('.cf-status', body).innerHTML = `<span>${icon('git-branch', 13)} ${esc(s.branch)}</span><span>${icon('circle-x', 13)} 0 ${icon('triangle-alert', 13)} 0</span><span class="sp"></span><span>Ln ${s.lines.length}, Col 1</span><span>Spaces: 4</span><span>UTF-8</span><span>${esc({ py: 'Python', js: 'JavaScript', ps1: 'PowerShell', sh: 'Shell Script', sql: 'SQL', md: 'Markdown', yaml: 'YAML', c: 'C', bas: 'VBA' }[ext] || 'Plain Text')}</span>`;
      os.updateTitle('code');
      os.emit('change', { type: 'state', app: 'code' });
    }
    code.addEventListener('input', () => os.emit('change', { type: 'state', app: 'code' }));
    render();
    return {
      getState: () => state,
      setState(s) { state = { ...state, panel: null, tabs: [], ...s }; render(); },
      title: () => `${state.filename.split('/').pop()} — ${state.project} — CodeForge`,
      typeLine(text) { state.lines.push(text); render(); },
    };
  },
});
