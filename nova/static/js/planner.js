// Tasks, reminders and notes.
import { api, attempt, el, icon } from './core.js';

const time = due => new Date(due).toLocaleString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });

export function planner(view) {
  const lists = { tasks: el('ul.items'), reminders: el('ul.items'), notes: el('ul.items') };

  const load = () => attempt(async () => {
    const found = await api('planner');
    const bin = (table, row) => el('button.icon-button', { type: 'button', ariaLabel: `Remove ${row.text}`, title: 'Remove', onclick: () => attempt(() => api(`${table}/${row.id}`, 'DELETE').then(load)) }, icon('x'));
    const fill = (table, empty, draw) => lists[table].replaceChildren(...(found[table].length ? found[table].map(draw) : [el('li', {}, el('span.empty', {}, empty))]));
    fill('tasks', 'Nothing to do. Say “add finish the lab record to my tasks”.', row => el(`li.task${row.done ? '.done' : ''}`, {},
      el('button.tick', { type: 'button', ariaLabel: `${row.done ? 'Reopen' : 'Finish'} ${row.text}`, onclick: () => attempt(() => api(`tasks/${row.id}/toggle`, 'POST').then(load)) }, icon('check')), el('span', {}, row.text), bin('tasks', row)));
    fill('reminders', 'No reminders. Say “remind me to revise at 7 pm”.', row => el('li', {}, el('div', {}, row.text, el('p.muted.small', {}, time(row.due))), bin('reminders', row)));
    fill('notes', 'No notes. Say “take a note the exam is on Friday”.', row => el('li', {}, el('span', {}, row.text), bin('notes', row)));
  });

  const panel = (title, table, placeholder) => {
    const input = el('input', { placeholder, ariaLabel: placeholder, maxLength: 500 });
    const note = el('p.muted.small', { hidden: true });
    return el('section.panel', {}, el('h2', {}, title), el('form.row', { onsubmit: event => {
      event.preventDefault();
      if (!input.value.trim()) return;
      attempt(async () => {
        const reply = await api(table, 'POST', { text: input.value.trim() });
        note.hidden = reply.ok;
        note.textContent = reply.say;
        if (reply.ok) input.value = '';
        load();
      });
    } }, input, el('button.button', { ariaLabel: `Add to ${title.toLowerCase()}` }, icon('plus'))), note, lists[table]);
  };

  view.append(el('div.page', {},
    el('header', {}, el('h1', {}, 'Planner'), el('p.muted', {}, 'Reminders are spoken aloud while the assistant is running, even when this page is closed.')),
    el('div.three', {}, panel('Tasks', 'tasks', 'New task'), panel('Reminders', 'reminders', 'Revise maths at 7 pm'), panel('Notes', 'notes', 'New note'))));
  load();
  const changed = event => ['planner', 'reminder'].includes(event.detail.type) && load();
  addEventListener('nova', changed);
  return () => removeEventListener('nova', changed);
}
