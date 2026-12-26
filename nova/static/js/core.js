// Shared helpers: requests, building elements and showing answers.
const token = document.querySelector('meta[name="nova-token"]').content;

export const state = { settings: {} };

export async function api(path, method = 'GET', body) {
  let response;
  try {
    response = await fetch('/api/' + path, {
      method,
      headers: { 'X-Token': token, ...(body && { 'Content-Type': 'application/json' }) },
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new Error('The assistant is not running. Start it again from its folder.');
  }
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) { // the assistant was restarted, so this page has an old token
    location.reload();
    throw new Error('Reloading the page.');
  }
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'That did not work.');
  return data;
}

export const socketAddress = () => `ws://${location.host}/ws?token=${token}`;

/** el('button.primary', { onclick }, 'Text', child) */
export function el(name, options = {}, ...children) {
  const [tag, ...classes] = name.split('.');
  const node = document.createElement(tag || 'div');
  if (classes.length) node.className = classes.join(' ');
  for (const [key, value] of Object.entries(options)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== 'list') node[key] = value;
    else node.setAttribute(key, value === true ? '' : value);
  }
  node.append(...children.flat().filter(child => child !== null && child !== undefined && child !== false));
  return node;
}

export function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', `/static/icons.svg#${name}`);
  svg.append(use);
  return svg;
}

export function toast(text) {
  const note = el('div.toast', {}, text);
  document.querySelector('#toasts').append(note);
  setTimeout(() => note.remove(), 4500 + text.length * 25);
}

/** Runs an action and shows its problem instead of failing silently. */
export async function attempt(action) {
  try {
    return await action();
  } catch (error) {
    toast(error.message);
  }
}

/** Markdown with mathematics and coloured code, made safe. */
export function written(markdown) {
  const kept = [];
  const keep = (tex, display) => {
    try {
      kept.push(katex.renderToString(tex, { displayMode: display, throwOnError: false }));
      return `\u0001${kept.length - 1}\u0002`;
    } catch {
      return tex;
    }
  };
  const source = markdown
    .split(/(```[\s\S]*?(?:```|$)|`[^`\n]*`)/)
    .map((part, index) => index % 2 ? part : part
      .replace(/\$\$([\s\S]+?)\$\$/g, (_, tex) => keep(tex, true))
      .replace(/\$(?!\s)([^$\n]+?)(?<!\s)\$(?!\d)/g, (_, tex) => keep(tex, false)))
    .join('');
  const clean = DOMPurify.sanitize(marked.parse(source), { FORBID_TAGS: ['style', 'form', 'input'], FORBID_ATTR: ['style'] });
  const node = el('div.text');
  node.innerHTML = clean.replace(/\u0001(\d+)\u0002/g, (_, index) => kept[index]);
  node.querySelectorAll('a').forEach(link => { link.target = '_blank'; link.rel = 'noreferrer'; });
  node.querySelectorAll('pre code').forEach(code => hljs.highlightElement(code));
  return node;
}

/** Draws a graph from [x, y] points. */
export function graph(points) {
  const canvas = el('canvas.graph', { width: 960, height: 600, role: 'img', ariaLabel: 'Graph of the function' });
  const paint = canvas.getContext('2d');
  const css = getComputedStyle(document.documentElement);
  const colour = name => css.getPropertyValue(name).trim();
  const heights = points.map(point => point[1]).filter(y => y !== null).sort((a, b) => a - b);
  // Leave out the far ends, so that x^4 or tan x still shows its shape.
  let low = Math.min(0, heights[Math.floor(heights.length * .08)]), high = Math.max(0, heights[Math.floor(heights.length * .92)]);
  if (high - low < 1e-9) { low -= 1; high += 1; }
  const pad = (high - low) * .12;
  low -= pad; high += pad;
  const side = points.at(-1)[0];
  const px = x => 60 + (x + side) / (2 * side) * 880, py = y => 560 - (y - low) / (high - low) * 530;
  const even = (from, to, parts) => {
    const rough = (to - from) / parts, size = 10 ** Math.floor(Math.log10(rough));
    return [1, 2, 5, 10].map(n => n * size).find(value => value >= rough);
  };
  const step = even(low, high, 6), across = even(-side, side, 10);
  paint.font = '20px Schibsted, sans-serif';
  paint.lineWidth = 1;
  const rule = (x1, y1, x2, y2, axis) => {
    paint.strokeStyle = colour(axis ? '--muted' : '--line');
    paint.beginPath(); paint.moveTo(x1, y1); paint.lineTo(x2, y2); paint.stroke();
  };
  paint.fillStyle = colour('--muted');
  paint.textAlign = 'center';
  for (let x = Math.ceil(-side / across) * across; x <= side; x += across) { rule(px(x), 30, px(x), 560, Math.abs(x) < across / 1000); paint.fillText(Number(x.toPrecision(3)), px(x), 588); }
  paint.textAlign = 'right';
  for (let y = Math.ceil(low / step) * step; y <= high; y += step) {
    rule(60, py(y), 940, py(y), Math.abs(y) < step / 1000);
    paint.fillText(Number(y.toPrecision(4)), 52, py(y) + 7);
  }
  paint.save();
  paint.beginPath(); paint.rect(60, 30, 880, 530); paint.clip();
  paint.strokeStyle = colour('--idle');
  paint.lineWidth = 4;
  paint.lineJoin = 'round';
  paint.beginPath();
  let down = false, last = 0;
  for (const [x, y] of points) {
    const jump = y !== null && Math.abs(y - last) > (high - low) * 1.5 && Math.sign(y) !== Math.sign(last);
    if (y === null || jump) down = false;
    if (y !== null) {
      paint[down ? 'lineTo' : 'moveTo'](px(x), Math.max(-5000, Math.min(5000, py(y))));
      down = true;
      last = y;
    }
  }
  paint.stroke();
  paint.restore();
  return canvas;
}
