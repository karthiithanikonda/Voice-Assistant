// Look through folders and arrange them.
import { api, attempt, el, icon, toast } from './core.js';
import { command } from './talk.js';

const PLACE_ICONS = { desktop: 'square', documents: 'file-text', downloads: 'archive', pictures: 'image', videos: 'video', music: 'music' };
const GROUP_ICONS = { Images: 'image', Videos: 'video', Music: 'music', PDFs: 'file-text', Documents: 'file-text', Spreadsheets: 'table', Presentations: 'presentation', Archives: 'archive', Programs: 'package', Code: 'file-code' };
const size = bytes => bytes > 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : bytes > 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1e3))} KB`;

export function folders(view) {
  const places = el('nav.places', { ariaLabel: 'Your folders' }), space = el('p.muted.small');
  const content = el('section.panel', {}, el('p.empty', {}, 'Choose a folder.'));
  let current = '';

  const open = path => attempt(async () => {
    const folder = await api('folder?path=' + encodeURIComponent(path));
    current = folder.path;
    places.querySelectorAll('button').forEach(button => button.dataset.path === folder.path ? button.setAttribute('aria-current', 'true') : button.removeAttribute('aria-current'));
    const row = (item, name, action) => el('div', {}, icon(name), el('button', { type: 'button', title: item.name, onclick: action }, item.name),
      el('span.muted', {}, item.size === undefined ? '' : size(item.size)), el('span.muted', {}, new Date(item.changed).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })));
    const most = Math.max(1, ...Object.values(folder.groups));
    content.replaceChildren(
      el('header', {}, el('div.row', {}, folder.parent && el('button.icon-button', { type: 'button', ariaLabel: 'Up one folder', title: 'Up one folder', onclick: () => open(folder.parent) }, icon('arrow-up')), el('h2', {}, folder.name)),
        el('div.row', {},
          el('button.button.tiny', { type: 'button', onclick: () => attempt(() => api('folder/open', 'POST', { path: folder.path })) }, icon('external-link'), 'Open in Explorer'),
          el('button.button.tiny', { type: 'button', disabled: !folder.files.length, onclick: () => preview('date') }, 'By month'),
          el('button.button.tiny', { type: 'button', disabled: !folder.files.length, onclick: () => preview('name') }, 'By name'),
          el('button.button.tiny.primary', { type: 'button', disabled: !folder.files.length, onclick: () => preview('type') }, 'Arrange by type'))),
      folder.files.length ? bars(folder.groups, most) : '',
      el('div.files', {},
        folder.folders.map(item => row(item, 'folder-open', () => open(item.path))),
        folder.files.slice(0, 300).map(item => row(item, GROUP_ICONS[item.group] || 'file', () => attempt(() => api('folder/open', 'POST', { path: item.path }))))),
      folder.files.length > 300 ? el('p.muted', {}, `Showing the newest 300 of ${folder.files.length} files.`) : '',
      folder.files.length || folder.folders.length ? '' : el('p.empty', {}, 'This folder is empty.'));
  });

  const bars = (groups, most) => el('div.bars', {}, Object.entries(groups).map(([name, count]) => {
    const bar = el('i');
    bar.style.width = `${count / most * 100}%`;
    return el('div', {}, el('span', {}, name), bar, el('span', {}, count));
  }));

  const preview = by => attempt(async () => {
    const reply = await api('folder/arrange', 'POST', { path: current, by });
    if (reply.kind !== 'confirm') return toast(reply.say);
    const { plan } = reply;
    const answer = async text => { await command(text); open(plan.folder); };
    content.replaceChildren(
      el('h2', {}, `Arrange ${plan.name}?`),
      el('p', {}, `${plan.moves.length} files would move into ${Object.keys(plan.groups).length} folders inside ${plan.name}. Nothing is deleted, and you can undo it.`),
      bars(plan.groups, Math.max(...Object.values(plan.groups))),
      el('div.files', {}, plan.moves.slice(0, 60).map(move => el('div', {}, icon(GROUP_ICONS[move.group] || 'file'), el('span', {}, move.name), el('span'), el('span.muted', {}, move.group)))),
      plan.moves.length > 60 ? el('p.muted', {}, `and ${plan.moves.length - 60} more`) : '',
      el('div.row', {}, el('button.button.primary', { type: 'button', onclick: () => answer('yes') }, 'Yes, arrange it'), el('button.button', { type: 'button', onclick: () => answer('no') }, 'No, leave it')));
  });

  view.append(el('div.page', {},
    el('header', {}, el('h1', {}, 'Folders'), el('p.muted', {}, 'Say “open downloads”, “arrange downloads by type” or “arrange downloads by name”. I show you the plan first, and I never delete a file.')),
    el('div.folders', {}, el('div', {}, places, el('div.row', {}, el('button.button.quiet', { type: 'button', onclick: () => command('undo').then(() => current && open(current)) }, icon('undo-2'), 'Undo the last one')), space), content)));
  attempt(async () => {
    const found = await api('places');
    places.append(...Object.entries(found.places).map(([name, path]) => {
      const button = el('button', { type: 'button', onclick: () => open(path) }, icon(PLACE_ICONS[name]), name);
      button.dataset.path = path;
      return button;
    }));
    space.textContent = `${found.free} GB free of ${found.total} GB`;
    if (found.places.downloads) open(found.places.downloads);
  });
  const changed = event => event.detail.type === 'files' && current && open(current);
  addEventListener('nova', changed);
  return () => removeEventListener('nova', changed);
}
