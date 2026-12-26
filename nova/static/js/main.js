// Starts the page: the live connection, the page menu and the microphone everywhere.
import { api, attempt, el, socketAddress, state, toast } from './core.js';
import { voice } from './voice.js';
import { dial } from './dial.js';
import { command, exchange, talk } from './talk.js';
import { movies } from './movies.js';
import { folders } from './folders.js';
import { maths } from './maths.js';
import { code } from './code.js';
import { planner } from './planner.js';
import { settings } from './settings.js';

const PAGES = { '': talk, movies, folders, maths, code, planner, settings };
const view = document.querySelector('#view'), miniMic = document.querySelector('#mini-mic');
const power = document.querySelector('#power'), switchedOff = document.querySelector('#switched-off');
let leave = null, page = null;

function show() {
  const name = location.hash.replace(/^#\/?/, '').split('/')[0];
  leave?.();
  page = name in PAGES ? name : '';
  document.querySelectorAll('.rail [data-page]').forEach(link => link.dataset.page === page ? link.setAttribute('aria-current', 'page') : link.removeAttribute('aria-current'));
  miniMic.hidden = page === '';
  view.replaceChildren();
  view.scrollTop = 0;
  leave = PAGES[page](view) || null;
}

function applySettings(saved) {
  state.settings = saved;
  document.documentElement.dataset.theme = saved.theme;
  localStorage.setItem('nova-theme', saved.theme);
  power.setAttribute('aria-pressed', saved.enabled);
  power.title = saved.enabled ? `Disable ${saved.assistant_name} (Ctrl+Alt+N)` : `Enable ${saved.assistant_name} (Ctrl+Alt+N)`;
  power.querySelector('span').textContent = saved.enabled ? 'On' : 'Off';
  switchedOff.hidden = saved.enabled;
  switchedOff.querySelector('span').textContent = `${saved.assistant_name} is off. The circle is hidden, the microphone is closed and no command is carried out.`;
  if (!saved.enabled) voice.release();
  if (voice.shared) voice.follow({ on: saved.listening, state: saved.listening ? 'ready' : 'idle' });
  else if (saved.hands_free) voice.waitForName();
  else if (voice.state === 'idle') voice.release();
  voice.dispatchEvent(new Event('state'));
}

function connect() {
  const socket = new WebSocket(socketAddress());
  const tell = () => socket.readyState === 1 && socket.send(JSON.stringify({ visible: document.visibilityState === 'visible' }));
  socket.onopen = tell;
  document.addEventListener('visibilitychange', tell);
  socket.onmessage = async message => {
    const event = JSON.parse(message.data);
    if (event.type === 'voice') voice.follow(event);
    if (event.type === 'exchange') exchange(event);
    if (event.type === 'settings') applySettings(await api('settings'));
    if (event.type === 'reminder') {
      toast(event.text);
      if (!voice.shared && document.visibilityState === 'visible' || state.settings.bar_mode === 'off') voice.say(event.text);
    }
    dispatchEvent(new CustomEvent('nova', { detail: event }));
  };
  socket.onclose = () => {
    document.removeEventListener('visibilitychange', tell);
    setTimeout(retry, 2000);
  };
}

async function retry() {
  try {
    await fetch('/alive');
    location.reload();
  } catch {
    if (!document.querySelector('.off')) document.querySelector('#toasts').append(el('div.toast.off', {}, 'The assistant is not running. Start it again and this page will reconnect.'));
    setTimeout(retry, 3000);
  }
}

voice.addEventListener('command', event => command(event.detail));
voice.addEventListener('nothing', () => page === '' || toast('I did not hear you. Click the circle and try again.'));
document.addEventListener('visibilitychange', () => document.visibilityState === 'visible' ? voice.waitForName() : voice.release());
power.addEventListener('click', () => voice.enable(!state.settings.enabled));
switchedOff.querySelector('button').addEventListener('click', () => voice.enable(true));
miniMic.addEventListener('click', () => voice.toggle());
dial(miniMic.querySelector('canvas'));
addEventListener('keydown', event => {
  if (event.key === 'Escape') { voice.release(); voice.hush(); }
  if (event.code === 'Space' && !event.repeat && !event.ctrlKey && !event.altKey && (event.target === document.body || event.target === view)) {
    event.preventDefault();
    voice.toggle();
  }
});
addEventListener('hashchange', show);

await attempt(async () => applySettings(await api('settings')));
show();
connect();
