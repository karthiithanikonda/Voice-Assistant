// Names, voice, looks and the free Gemini key.
import { api, attempt, el, state, toast } from './core.js';
import { command } from './talk.js';
import { voice } from './voice.js';

export function settings(view) {
  const save = (key, value) => attempt(async () => { state.settings = { ...state.settings, ...await api('settings', 'PUT', { [key]: value }) }; });
  const setting = (title, note, control) => el('label.setting', {}, el('span', {}, el('b', {}, title), note && el('p', {}, note)), control);
  const text = (key, placeholder = '') => el('input', { value: state.settings[key] || '', placeholder, maxLength: 60, onchange: event => save(key, event.target.value) });
  const toggle = key => el('input', { type: 'checkbox', role: 'switch', checked: state.settings[key], onchange: async event => {
    const box = event.target;
    await save(key, box.checked);
    box.checked = state.settings[key];
  } });
  const choice = (key, options) => {
    const select = el('select', { onchange: () => save(key, select.value) }, Object.entries(options).map(([value, label]) => el('option', { value }, label)));
    select.value = state.settings[key];
    return select;
  };
  const speed = el('input', { type: 'range', min: .7, max: 1.6, step: .1, value: state.settings.voice_rate, onchange: async event => {
    await save('voice_rate', Number(event.target.value));
    voice.say('This is how fast I speak now.');
  } });

  const key = el('input', { type: 'password', placeholder: state.settings.ai_ready ? 'A key is saved. Paste a new one to replace it.' : 'Paste your Gemini key', ariaLabel: 'Gemini key', autocomplete: 'off' });
  const keyNote = el('p', { role: 'status' }, state.settings.ai_ready ? 'Gemini is connected.' : 'Not connected. Commands, maths and basic coding answers work without it.');
  const keyButton = el('button.button.primary', {}, 'Test and save');
  const keyForm = el('form.row', { onsubmit: event => {
    event.preventDefault();
    if (!key.value.trim()) return;
    keyButton.disabled = true;
    keyNote.textContent = 'Asking Google. This can take up to 30 seconds.';
    attempt(async () => {
      const result = await api('key', 'POST', { text: key.value });
      keyNote.textContent = result.message;
      if (result.saved) key.value = '';
    }).finally(() => { keyButton.disabled = false; });
  } }, key, keyButton);

  view.append(el('div.page.settings', {},
    el('header', {}, el('h1', {}, 'Settings')),
    el('section.panel', {}, el('h2', {}, 'You and your assistant'),
      setting('Your name', '', text('user_name', 'Your first name')),
      setting('Assistant’s name', 'This is also the word that wakes it. Letters only.', text('assistant_name')),
      setting('Your city', 'Used for the weather.', text('city'))),
    el('section.panel', {}, el('h2', {}, 'Voice'),
      setting('Speak answers aloud', '', toggle('speak')),
      setting('Speaking speed', '', speed),
      setting('Language you speak', 'Telugu and Hindi commands need Gemini.', choice('language', { 'en-IN': 'English (India)', 'en-US': 'English (US)', 'te-IN': 'Telugu', 'hi-IN': 'Hindi' })),
      setting('Listen from the start', 'The microphone is then on as soon as the assistant starts. While it is on, what it hears is sent to Google’s speech service. Click the circle to pause it.', toggle('hands_free')),
      setting('Answer only to its name', 'Useful in a noisy room: only “Nova, open YouTube” counts, not “open YouTube”.', toggle('name_only'))),
    el('section.panel', {}, el('h2', {}, 'Smarter answers with Gemini'),
      el('p.muted', {}, 'A free key from Google lets me answer almost any question, understand Telugu and Hindi, and explain your code. The key stays on this computer.'),
      keyForm, keyNote,
      el('div.row', {}, el('a.button.tiny', { href: 'https://aistudio.google.com/apikey', target: '_blank', rel: 'noreferrer' }, 'Get a free key'),
        el('button.button.tiny.quiet', { type: 'button', onclick: () => attempt(async () => { await api('key', 'DELETE'); keyNote.textContent = 'The key was removed.'; }) }, 'Remove the key'))),
    el('section.panel', {}, el('h2', {}, 'Bar and appearance'),
      setting('Circle at the top of the screen', 'Click it once and it keeps listening. Press Ctrl+Alt+V to speak to it from any program.', choice('bar_mode', { always: 'Always', away: 'When this page is hidden', closed: 'When it is closed', off: 'Never' })),
      setting('Start with Windows', 'The bar is then ready when you sign in.', toggle('start_with_windows')),
      setting('Colours', '', choice('theme', { dark: 'Dark', light: 'Light' }))),
    el('div.row', {},
      el('button.button', { type: 'button', onclick: () => attempt(async () => { await api('history', 'DELETE'); toast('The conversation is cleared.'); }) }, 'Clear the conversation'),
      el('button.button', { type: 'button', onclick: () => command('goodbye') }, 'Quit the assistant'))));
}
