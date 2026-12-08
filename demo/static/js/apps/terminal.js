// Terminal — a simulated shell. Commands are never executed: output is canned so the demo is safe.
import { registerApp } from '../os.js';
import { icon } from '../icons.js';
import { $, esc, sleep } from '../util.js';

const FS = {
  '~': ['Desktop', 'Documents', 'Downloads', 'screenguard', '.bashrc'],
  '~/screenguard': ['README.md', 'configs', 'demo', 'screenguard', 'scripts', 'tests', 'requirements.txt', 'pyproject.toml'],
};

function respond(cmd, cwd) {
  const c = cmd.trim(), [name, ...args] = c.split(/\s+/);
  if (!c) return [];
  if (name === 'help') return ['Simulated shell for the ScreenGuard demo — commands are not executed.', 'try: ls, pwd, whoami, git status, python train.py, nvidia-smi, neofetch, clear'];
  if (name === 'ls') return [(FS[args.find((a) => !a.startsWith('-')) ? `${cwd}/${args.find((a) => !a.startsWith('-'))}` : cwd] || FS['~/screenguard']).join('   ')];
  if (name === 'pwd') return [cwd.replace('~', '/home/demo')];
  if (name === 'whoami') return ['demo'];
  if (c.startsWith('git status')) return ['On branch main', "Your branch is up to date with 'origin/main'.", '', 'nothing to commit, working tree clean'];
  if (c.startsWith('git log')) return ['5ed1529 Merge pull request #3', 'a2c5795 Add result figures', 'ca762bb Add A1 poster builder'];
  if (name === 'python' || name === 'python3') return ['epoch 1/6  loss 0.8124  act_acc 0.912  threat_f1 0.874', 'epoch 2/6  loss 0.4410  act_acc 0.968  threat_f1 0.941', 'epoch 3/6  loss 0.2973  act_acc 0.989  threat_f1 0.973'];
  if (name === 'pip') return ['Requirement already satisfied: torch in ./venv/lib/python3.12/site-packages (2.5.1)', 'Requirement already satisfied: onnxruntime (1.20.1)'];
  if (name === 'nvidia-smi') return ['+-----------------------------------------------+', '| GPU  Name        Memory-Usage        GPU-Util |', '|  0   RTX 4070    3120MiB / 12282MiB     41% |', '+-----------------------------------------------+'];
  if (name === 'neofetch') return ['       .--.      demo@aurora', '      |o_o |     OS: Aurora OS 2.1', '      |:_/ |     Kernel: 6.8.0', '     //   \\ \\    Shell: bash 5.2', '    (|     | )   CPU: 8-core @ 3.2GHz', "   /'\\_   _/`\\   Memory: 6.1GiB / 16GiB"];
  if (name === 'cd') return [];
  if (/^(curl|wget|bash|sh|powershell|iex|certutil|mshta|nc|regsvr32|bitsadmin|vssadmin|reg|schtasks|chmod|rm|sudo|echo|base64)\b/i.test(name)) return [];
  return [`${name}: command not found`];
}

registerApp({
  id: 'terminal', name: 'Terminal', icon: 'square-terminal', grad: ['#334155', '#0f172a'], size: [0.6, 0.62], dark: true,
  create(body, os) {
    let state = { user: 'demo', host: 'aurora', cwd: '~/screenguard', history: [], shell: 'bash' };
    body.classList.add('tm');
    body.innerHTML = `<div class="tm-tabs"><span class="on">${icon('square-terminal', 13)} bash</span><span>${icon('plus', 13)}</span></div><div class="tm-screen"><div class="tm-out"></div>
      <div class="tm-line"><span class="tm-ps"></span><input class="tm-in" spellcheck="false" autocomplete="off"></div></div>`;
    const out = $('.tm-out', body), input = $('.tm-in', body), screen = $('.tm-screen', body);
    const ps = () => state.shell === 'powershell' ? `PS C:\\Users\\${state.user}> ` : `${state.user}@${state.host}:${state.cwd}$ `;

    function render() {
      out.innerHTML = state.history.map((h) => `<div><span class="tm-p">${esc(h.ps || ps())}</span>${esc(h.cmd)}</div>${(h.out || []).map((o) => `<div class="tm-o">${esc(o) || '&nbsp;'}</div>`).join('')}`).join('');
      $('.tm-ps', body).textContent = ps();
      screen.scrollTop = screen.scrollHeight;
      os.updateTitle('terminal');
      os.emit('change', { type: 'state', app: 'terminal' });
    }
    function run(cmd) {
      if (cmd.trim() === 'clear') { state.history = []; render(); return; }
      if (cmd.startsWith('cd ')) { const d = cmd.slice(3).trim(); state.cwd = d === '~' || d === '' ? '~' : d.startsWith('~') ? d : `${state.cwd}/${d}`.replace(/\/\.\.$/, ''); }
      state.history.push({ ps: ps(), cmd, out: respond(cmd, state.cwd) });
      render();
    }
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { run(input.value); input.value = ''; } });
    body.addEventListener('click', () => input.focus());
    render();
    return {
      getState: () => state,
      setState(s) { state = { ...state, ...s, history: (s.history || []).map((h) => ({ ...h })) }; render(); },
      title: () => `${state.user}@${state.host}: ${state.cwd} — Terminal`,
      run,
      /** Type a command character by character (used by the guided tour). */
      async type(cmd, cps = 28) {
        input.focus();
        for (const ch of cmd) { input.value += ch; await sleep(1000 / cps); }
        await sleep(250);
        run(input.value); input.value = '';
      },
    };
  },
});
