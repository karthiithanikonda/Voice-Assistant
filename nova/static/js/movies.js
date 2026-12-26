// Films on this computer, where to watch others, and ideas.
import { api, attempt, el, icon, written } from './core.js';
import { command } from './talk.js';

const KINDS = ['Student', 'Comedy', 'Action', 'Thriller', 'Science fiction', 'Inspiring', 'Family', 'Telugu', 'Hindi', 'Tamil', 'English'];
const size = bytes => bytes > 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`;

export function movies(view) {
  const input = el('input', { placeholder: 'Movie name', ariaLabel: 'Movie name', maxLength: 120 });
  const about = el('section.panel', { hidden: true });
  const mine = el('div.shelf', {}, el('p.empty', {}, 'Looking in your folders…')), ideas = el('div.shelf');

  async function find(name) {
    about.hidden = false;
    about.replaceChildren(el('p.empty', {}, `Looking up ${name}…`));
    await attempt(async () => {
      const found = await api('movies/about?name=' + encodeURIComponent(name));
      const link = (label, address) => el('a.button.tiny', { href: address, target: '_blank', rel: 'noreferrer' }, label, icon('external-link'));
      about.replaceChildren(el('div.about', {},
        found.article?.image ? el('img.picture', { src: found.article.image, alt: '', referrerPolicy: 'no-referrer' }) : el('span'),
        el('div.panel-text', {}, found.article ? written(`**${found.article.title}**\n\n${found.article.text}`) : el('p', {}, `I could not find details about ${name}, but you can still search for it.`))),
      el('div.row', {},
        el('button.button.tiny.primary', { type: 'button', onclick: () => command(`play movie ${name}`) }, icon('play'), 'Play'),
        el('button.button.tiny', { type: 'button', onclick: () => command(`play the trailer of ${name}`) }, 'Trailer'),
        link('Where to watch', found.links.justwatch), link('Netflix', found.links.netflix), link('Prime Video', found.links['prime video']), link('Hotstar', found.links.hotstar), link('IMDb', found.links.imdb)));
    });
    about.scrollIntoView({ block: 'nearest' });
  }

  const film = (name, note, action) => el('button.film', { type: 'button', onclick: action }, el('b', {}, name), el('span', {}, note));

  async function suggest(kind, tab) {
    tabs.querySelectorAll('button').forEach(button => button.setAttribute('aria-pressed', button === tab));
    await attempt(async () => {
      const reply = await api('say', 'POST', { text: `suggest a ${kind.toLowerCase()} movie` });
      ideas.replaceChildren(...reply.data.films.map(name => film(name, 'See details', () => find(name))));
    });
  }

  const tabs = el('div.tabs', {}, KINDS.map(kind => el('button', { type: 'button', ariaPressed: 'false', onclick: event => suggest(kind, event.currentTarget) }, kind)));
  view.append(el('div.page', {},
    el('header', {}, el('h1', {}, 'Movies'), el('p.muted', {}, 'Say “play movie Interstellar”. A film on this computer starts at once. For others I open the services that have it.')),
    el('form.row', { onsubmit: event => { event.preventDefault(); if (input.value.trim()) find(input.value.trim()); } }, input, el('button.button.primary', {}, icon('search'), 'Find')),
    about,
    el('section.panel', {}, el('h2', {}, 'Ideas for tonight'), tabs, ideas),
    el('section.panel', {}, el('h2', {}, 'On this computer'), mine)));
  suggest('Student', tabs.firstElementChild);
  attempt(async () => {
    const found = await api('movies');
    mine.replaceChildren(...found.length
      ? found.map(movie => film(movie.name, `${movie.folder}, ${size(movie.size)}`, () => attempt(() => api('folder/open', 'POST', { path: movie.path }))))
      : [el('p.empty', {}, 'No videos in your Videos, Downloads or Desktop folders yet.')]);
  });
}
