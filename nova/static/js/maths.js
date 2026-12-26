// Type or say a sum and see the working.
import { api, attempt, el } from './core.js';
import { answer } from './talk.js';

const KEYS = [['√', 'sqrt('], ['x²', '^2'], ['xⁿ', '^'], ['π', 'pi'], ['÷', '/'], ['×', '*'], ['( )', '('], ['sin', 'sin('], ['cos', 'cos('], ['log', 'log('], ['d/dx', 'derivative of '], ['∫', 'integrate '], ['lim', 'limit of '], ['graph', 'plot '], ['n!', '!'], ['%', '% of ']];
const EXAMPLES = {
  Algebra: ['solve x^2 - 5x + 6 = 0', 'solve x + y = 10 and x - y = 2', 'factorise x^3 - 27', 'expand (x + 2)^4'],
  Calculus: ['derivative of x^2 sin x', 'integrate x^2 from 0 to 3', 'limit of sin x / x as x approaches 0', 'plot x^3 - 4x'],
  Numbers: ['LCM of 12, 18 and 30', 'prime factors of 5040', 'standard deviation of 4, 8, 6, 5, 3', '10 choose 3'],
  'Everyday sums': ['18 percent of 2500', 'compound interest on 20000 at 7 percent for 3 years', 'EMI on 500000 at 9 percent for 5 years', 'convert 72 km/h to m/s', 'area of a circle with radius 7', 'inverse of matrix [[2, 1], [5, 3]]'],
};

export function maths(view) {
  const input = el('input.sum', { placeholder: 'x^2 - 5x + 6 = 0', ariaLabel: 'Your sum', maxLength: 300, autocomplete: 'off', spellcheck: false });
  const results = el('div', { ariaLive: 'polite' });
  results.style.display = 'grid';
  results.style.gap = '14px';
  const work = text => attempt(async () => {
    input.value = text;
    const reply = await api('say', 'POST', { text });
    results.prepend(el('section.panel', {}, el('p.muted', {}, text), answer(reply.show || reply.say, reply)));
  });
  view.append(el('div.page', {},
    el('header', {}, el('h1', {}, 'Maths'), el('p.muted', {}, 'Type it, or say it in words: “x squared minus five x plus six equals zero”.')),
    el('div.two', {},
      el('div', { className: 'page-column' },
        el('section.panel', {},
          el('form.row', { onsubmit: event => { event.preventDefault(); if (input.value.trim()) work(input.value.trim()); } }, input, el('button.button.primary', {}, 'Solve')),
          el('div.keys', {}, KEYS.map(([label, text]) => el('button', { type: 'button', onclick: () => {
            input.setRangeText(text, input.selectionStart, input.selectionEnd, 'end');
            input.focus();
          } }, label)))),
        results),
      el('section.panel', {}, el('h2', {}, 'Examples'), el('div.examples', {}, Object.entries(EXAMPLES).flatMap(([title, list]) => [el('h3', {}, title), ...list.map(text => el('button', { type: 'button', onclick: () => work(text) }, text))]))))));
  results.parentElement.style.cssText = 'display:grid;gap:14px;min-width:0';
  input.focus();
}
