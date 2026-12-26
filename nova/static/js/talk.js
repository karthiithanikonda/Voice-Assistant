// The main page: the ring, the last answer in large letters, and the conversation.
import { api, attempt, el, graph, icon, state, written } from './core.js';
import { voice } from './voice.js';
import { dial } from './dial.js';

const IDEAS = [
  'open YouTube', 'play Naatu Naatu', 'suggest a comedy movie', 'arrange downloads', 'solve x² − 5x + 6 = 0', 'explain flexbox',
  'remind me to study at 6 pm', 'weather today', 'plot sin x', 'set a timer for 10 minutes', 'close YouTube', 'open downloads',
];
let lines = null, headline = null, hint = null;

const greeting = () => state.settings.user_name ? `What shall we do, ${state.settings.user_name}?` : 'What shall we do?';

function headlineText(text) {
  if (!headline) return;
  headline.textContent = text;
  headline.classList.toggle('long', text.length > 60);
}

function hintText() {
  if (!hint) return;
  const name = state.settings.assistant_name;
  const text = {
    listening: voice.shared ? ['I keep listening. Just speak, also in other windows. Click the circle to pause.'] : ['Listening. Speak now.'], thinking: ['One moment…'], speaking: ['Press ', el('kbd', {}, 'Esc'), ' to stop me.'],
    idle: voice.shared ? ['Click the circle once, and I keep listening.'] : state.settings.hands_free ? [`Say “Hey ${name}” and your command.`] : ['Click the circle or press ', el('kbd', {}, 'Space'), ' to speak.'],
  }[voice.state];
  hint.replaceChildren(...state.settings.enabled ? text : [`${name} is off. Click the circle or press `, el('kbd', {}, 'Ctrl+Alt+N'), ' to turn it on.']);
}

/** Send a command from anywhere in the page and show, speak and act on the answer. */
export async function command(text, { extra = '', quiet = false } = {}) {
  voice.release();
  voice.hush();
  add('me', text);
  headlineText(text);
  if (!voice.shared) voice.set('thinking');
  let reply;
  try {
    reply = await api('say', 'POST', { text, extra, aloud: voice.shared && !quiet });
  } catch (error) {
    reply = { say: error.message, show: '', kind: 'error', data: {}, ok: false };
  }
  add('nova', reply.show || reply.say, reply);
  headlineText(reply.say || greeting());
  if (voice.shared) { /* the bar speaks and goes on listening */ }
  else if (reply.kind === 'quiet' || quiet) voice.set('idle');
  // A question is followed by listening, so that "yes" needs no click.
  else voice.say(reply.say, () => reply.kind === 'confirm' && voice.able && document.visibilityState === 'visible' && voice.listen());
  if (reply.kind !== 'quiet' && !lines && !quiet) document.querySelector('#toasts').append(briefly(reply.say));
  return reply;
}

/** Something that was said to the bar. */
export function exchange({ said, reply }) {
  add('me', said);
  add('nova', reply.show || reply.say, reply);
  if (headline) headlineText(reply.say || reply.show || greeting());
}

function briefly(text) {
  const note = el('div.toast', {}, text);
  setTimeout(() => note.remove(), 7000);
  return note;
}

function add(who, text, reply) {
  if (!lines || !text) return;
  lines.querySelector(':scope > .empty')?.remove();
  const line = el(`div.line.${who}`);
  if (who === 'me') line.textContent = text;
  else line.append(answer(text, reply));
  if (reply?.ok === false) line.classList.add('bad');
  lines.append(line);
  if (lines.children.length > 80) lines.firstElementChild.remove();
  lines.scrollTop = lines.scrollHeight;
}

/** The written answer with what belongs to its kind: buttons, a graph or a forecast. */
export function answer(text, reply) {
  const parts = [written(text)], data = reply?.data || {};
  const button = (label, action, style = '') => el(`button.button.tiny${style}`, { type: 'button', onclick: action }, label);
  const once = (event, text) => { event.currentTarget.parentElement.remove(); command(text); };
  switch (reply?.kind) {
    case 'confirm':
      parts.push(el('div.row', {}, button('Yes, do it', event => once(event, 'yes'), '.primary'), button('No', event => once(event, 'no'))));
      break;
    case 'arranged':
      if (/moved/.test(text)) parts.push(el('div.row', {}, button('Undo', event => once(event, 'undo')), button('Open the folder', () => attempt(() => api('folder/open', 'POST', { path: data.folder })))));
      break;
    case 'plot':
      parts.push(graph(data.points));
      break;
    case 'films':
      parts.push(el('div.row', {}, data.films.map(film => button(film, () => command(`play movie ${film}`)))));
      break;
    case 'movie':
      parts.push(el('div.row', {}, button('Play the trailer', () => command(`play the trailer of ${data.movie}`))));
      break;
    case 'article':
      if (data.image) parts.unshift(el('img.picture', { src: data.image, alt: '', referrerPolicy: 'no-referrer' }));
      if (/^https:/.test(data.url)) parts.push(el('a.small', { href: data.url, target: '_blank', rel: 'noreferrer' }, `Read more on ${data.source}`));
      break;
    case 'weather':
      parts.push(el('div.days', {}, data.days.map((day, index) => el('div', {},
        el('span.muted', {}, index ? new Date(day.date + 'T12:00').toLocaleDateString('en-IN', { weekday: 'short' }) : 'Today'),
        el('b', {}, `${day.high}° / ${day.low}°`), el('span', {}, day.sky), el('span.muted', {}, `${day.rain}% rain`)))));
      break;
    case 'unknown':
      parts.push(el('div.row', {}, button('Search Google', () => command(`search for ${data.search}`)), !data.ai_ready && el('a.button.tiny', { href: '#/settings' }, 'Connect free Gemini')));
      break;
    case 'needs_ai':
      parts.push(el('div.row', {}, el('a.button.tiny.primary', { href: '#/settings' }, 'Open Settings')));
  }
  return parts.length > 1 ? el('div.line.nova', {}, parts) : parts[0];
}

export function talk(view) {
  const canvas = el('canvas', { width: 640, height: 640 });
  const input = el('input', { placeholder: 'Type a command or a question', ariaLabel: 'Command', maxLength: 2000, autocomplete: 'off' });
  const ideas = [...IDEAS].sort(() => Math.random() - .5).slice(0, 5);
  headline = el('h1.headline', { ariaLive: 'polite' }, greeting());
  hint = el('p.hint');
  lines = el('div.lines');
  view.append(el('div.talk', {},
    el('section.stage', { ariaLabel: 'Speak' },
      el('div.stage-middle', {},
        el('button.dial', { type: 'button', ariaLabel: 'Speak a command', onclick: () => voice.toggle() }, canvas),
        headline, hint),
      el('div.try', {}, ideas.map(idea => el('button', { type: 'button', onclick: () => command(idea) }, idea)))),
    el('section.log', { ariaLabel: 'Conversation' },
      el('header', {}, el('h2', {}, 'Conversation'),
        el('button.icon-button', { type: 'button', title: 'Clear the conversation', ariaLabel: 'Clear the conversation', onclick: () => attempt(async () => {
          await api('history', 'DELETE');
          lines.replaceChildren(emptyNote());
        }) }, icon('trash-2'))),
      lines,
      el('form.composer', { onsubmit: event => {
        event.preventDefault();
        const text = input.value.trim();
        input.value = '';
        if (text) command(text);
      } }, input, el('button.button.primary', { ariaLabel: 'Send' }, icon('arrow-up'))))));
  hintText();
  const stopDial = dial(canvas);
  const hearing = event => headlineText(event.detail);
  const nothing = () => headlineText('I did not hear you. Try again.');
  let before = '';
  const changed = () => {
    hintText();
    if (voice.shared) return;
    if (voice.state === 'listening') { before = headline.textContent; headlineText('I’m listening…'); }
    else if (headline.textContent === 'I’m listening…') headlineText(before);
  };
  const saved = event => event.detail.type === 'settings' && setTimeout(hintText, 300);
  voice.addEventListener('hearing', hearing);
  voice.addEventListener('nothing', nothing);
  voice.addEventListener('state', changed);
  addEventListener('nova', saved);
  const mine = lines;
  attempt(async () => {
    const rows = await api('history');
    if (lines !== mine || lines.children.length) return;
    rows.forEach(row => add(row.role === 'user' ? 'me' : 'nova', row.text));
    if (!rows.length) lines.append(emptyNote());
  });
  return () => {
    stopDial();
    voice.removeEventListener('hearing', hearing);
    voice.removeEventListener('nothing', nothing);
    voice.removeEventListener('state', changed);
    removeEventListener('nova', saved);
    lines = headline = hint = null;
  };
}

const emptyNote = () => el('p.empty', {}, 'Your commands and my answers will be listed here.');
