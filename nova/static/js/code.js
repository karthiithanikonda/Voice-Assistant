// Write HTML, CSS, JavaScript and Node.js, run it, and read what could be better.
import { api, attempt, el, icon } from './core.js';
import { command } from './talk.js';
import { checkCss, checkHtml, checkJs } from './check.js';

const SAMPLES = {
  'Marks calculator': {
    html: '<main class="card">\n  <h1>Marks calculator</h1>\n  <label>Your marks, with commas\n    <input id="marks" value="72, 85, 91">\n  </label>\n  <button id="work">Average</button>\n  <p id="result"></p>\n</main>',
    css: 'body {\n  font-family: system-ui, sans-serif;\n  display: grid;\n  place-items: center;\n  min-height: 100vh;\n  margin: 0;\n  background: #e9edfb;\n}\n.card {\n  background: white;\n  padding: 2rem;\n  border-radius: 16px;\n  display: grid;\n  gap: 1rem;\n}\nbutton {\n  padding: 0.7rem;\n  border: 0;\n  border-radius: 10px;\n  background: #2438c9;\n  color: white;\n}',
    js: "const input = document.querySelector('#marks');\nconst result = document.querySelector('#result');\n\ndocument.querySelector('#work').addEventListener('click', () => {\n  const marks = input.value.split(',').map(Number);\n  const total = marks.reduce((sum, mark) => sum + mark, 0);\n  const average = total / marks.length;\n  result.textContent = `Average: ${average.toFixed(1)}`;\n  console.log('Marks:', marks);\n});",
  },
  'To-do list': {
    html: '<main>\n  <h1>To do</h1>\n  <form>\n    <input placeholder="New task" aria-label="New task" required>\n    <button>Add</button>\n  </form>\n  <ul></ul>\n</main>',
    css: 'body { font-family: system-ui, sans-serif; margin: 2rem; }\nform { display: flex; gap: 0.5rem; }\nli { cursor: pointer; padding: 0.4rem 0; }\n',
    js: "const form = document.querySelector('form');\nconst list = document.querySelector('ul');\n\nform.addEventListener('submit', event => {\n  event.preventDefault();\n  const input = form.querySelector('input');\n  const item = document.createElement('li');\n  item.textContent = input.value;\n  item.addEventListener('click', () => item.remove());\n  list.append(item);\n  input.value = '';\n});",
  },
  'Find the mistakes': {
    html: '<div class="box">\n  <h2>Spot the errors<h2>\n  <img src="cat.png">\n</div>\n</section>',
    css: '.box {\n  colour: red;\n  padding 10px;\n  width: 50 px;\n}\n.card { margin: 1rem; }',
    js: "var total = 0;\nconst limit = 5;\nfor (let i = 0; i < limit; i++) {\n  total += i;\n}\nif (total == '10') {\n  limit = 6;\n}\nlet unused = 1;",
  },
};
const NODE = "// Runs in Node.js on this computer, without access to your files.\nconst students = [\n  { name: 'Asha', marks: 91 },\n  { name: 'Ravi', marks: 78 },\n  { name: 'Meena', marks: 85 },\n];\n\nconst sorted = students.toSorted((a, b) => b.marks - a.marks);\nsorted.forEach((student, place) => {\n  console.log(`${place + 1}. ${student.name}: ${student.marks}`);\n});\nconsole.log('Node.js', process.version);";
const LANGUAGES = { html: ['HTML', 'xml'], css: ['CSS', 'css'], js: ['JavaScript', 'javascript'], node: ['Node.js', 'javascript'] };

const saved = () => { try { return JSON.parse(localStorage.getItem('nova-code')); } catch { return null; } };

export function code(view) {
  const files = { ...SAMPLES['Marks calculator'], node: NODE, ...saved() };
  let now = 'html', frame = null, waiting;
  const area = el('textarea', { spellcheck: false, autocapitalize: 'off', ariaLabel: 'Code editor' });
  const coloured = el('code'), numbers = el('div.numbers', { ariaHidden: 'true' });
  const consoleBox = el('pre.console'), checks = el('ul.checks'), facts = el('p.muted.small');
  const pageBox = el('div'), output = el('section.output', { ariaLabel: 'Result' });

  function check() {
    const result = now === 'html' ? checkHtml(files.html) : now === 'css' ? checkCss(files.css, files.html) : checkJs(files[now], now === 'node');
    const wrong = new Set(result.found.filter(one => one.kind === 'bad').map(one => one.line));
    numbers.replaceChildren(...files[now].split('\n').flatMap((_, index) => [wrong.has(index + 1) ? el('span.bad', {}, String(index + 1)) : String(index + 1), '\n']));
    const list = [...result.found].sort((a, b) => (a.kind === 'tip') - (b.kind === 'tip')).slice(0, 14);
    checks.replaceChildren(...(list.length ? list.map(one => el(`li.${one.kind}`, {}, icon(one.kind === 'bad' ? 'x' : 'circle-help'), one.text)) : files[now].trim() ? [el('li.good', {}, icon('check'), 'No mistakes found by the checker.')] : []));
    facts.textContent = result.facts;
  }

  function draw() {
    const [, language] = LANGUAGES[now];
    coloured.innerHTML = hljs.highlight(files[now] + '\n', { language }).value;
    check();
  }

  function choose(name) {
    now = name;
    area.value = files[now];
    tabs.querySelectorAll('button').forEach(button => button.setAttribute('aria-pressed', button.dataset.name === name));
    output.classList.toggle('no-page', name === 'node');
    draw();
  }

  function print(level, text) {
    consoleBox.append(el(`span.${level}`, {}, text + '\n'));
    if (consoleBox.childNodes.length > 300) consoleBox.firstChild.remove();
  }

  async function run() {
    consoleBox.replaceChildren();
    if (now === 'node') {
      runButton.disabled = true;
      await attempt(async () => {
        const result = await api('run', 'POST', { code: files.node });
        print(result.ok ? 'log' : 'error', result.output);
        if (result.seconds !== undefined) print('info', `\nFinished in ${result.seconds} seconds`);
      });
      runButton.disabled = false;
      return;
    }
    frame = el('iframe', { src: '/preview', title: 'Your page', sandbox: 'allow-scripts allow-modals' });
    pageBox.replaceChildren(frame);
  }

  function fromPage(event) {
    if (!frame || event.source !== frame.contentWindow || typeof event.data !== 'object') return;
    if (event.data.level === 'ready') {
      const page = `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><style>${files.css.replaceAll('</style', '<\\/style')}</style></head><body>${files.html}<script>${files.js.replaceAll('</script', '<\\/script')}<\/script></body></html>`;
      frame.contentWindow.postMessage({ page }, '*');
    } else if (['log', 'info', 'warn', 'error'].includes(event.data.level)) print(event.data.level, String(event.data.text).slice(0, 4000));
  }

  const tabs = el('div.tabs', {}, Object.entries(LANGUAGES).map(([name, [label]]) => {
    const button = el('button', { type: 'button', onclick: () => { choose(name); if (name === 'node') consoleBox.replaceChildren(); } }, label);
    button.dataset.name = name;
    return button;
  }));
  const runButton = el('button.button.tiny.primary', { type: 'button', title: 'Ctrl+Enter', onclick: run }, icon('play'), 'Run');
  const sample = el('select', { ariaLabel: 'Examples', onchange: () => {
    if (!sample.value) return;
    Object.assign(files, SAMPLES[sample.value]);
    localStorage.setItem('nova-code', JSON.stringify(files));
    sample.value = '';
    choose(now === 'node' ? 'html' : now);
    run();
  } }, el('option', { value: '' }, 'Examples'), Object.keys(SAMPLES).map(name => el('option', { value: name }, name)));

  area.addEventListener('input', () => {
    files[now] = area.value;
    clearTimeout(waiting);
    waiting = setTimeout(() => localStorage.setItem('nova-code', JSON.stringify(files)), 400);
    draw();
  });
  area.addEventListener('keydown', event => {
    if (event.key === 'Tab' && !event.shiftKey) {
      event.preventDefault();
      area.setRangeText('  ', area.selectionStart, area.selectionEnd, 'end');
      area.dispatchEvent(new Event('input'));
    } else if (event.key === 'Enter' && event.ctrlKey) run();
  });

  output.append(pageBox, el('div.report', {},
    el('div', {}, el('h2', {}, 'Check'), facts), checks,
    el('h2', {}, 'Console'), consoleBox));
  view.append(el('div.lab', {},
    el('div.lab-bar', {}, tabs, el('div.row', {}, sample,
      el('button.button.tiny', { type: 'button', onclick: () => {
        const label = LANGUAGES[now][0];
        location.hash = '#/';
        setTimeout(() => command(`Explain my ${label} code and how to improve it`, { extra: `\`\`\`${now === 'node' ? 'js' : now}\n${files[now].slice(0, 20000)}\n\`\`\`` }), 50);
      } }, icon('sparkles'), 'Explain my code'), runButton)),
    el('section.editor', { ariaLabel: 'Code' }, numbers, el('div.paper', {}, el('pre', { ariaHidden: 'true' }, coloured), area)),
    output));
  addEventListener('message', fromPage);
  choose('html');
  run();
  return () => { removeEventListener('message', fromPage); clearTimeout(waiting); localStorage.setItem('nova-code', JSON.stringify(files)); };
}
