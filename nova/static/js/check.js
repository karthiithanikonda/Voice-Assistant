// Reads a student's HTML, CSS and JavaScript and lists mistakes and tips.
const VOID = new Set('area base br col embed hr img input link meta source track wbr'.split(' '));
const item = (kind, text, line) => ({ kind, text: line ? `Line ${line}: ${text}` : text, line });
const lineAt = (text, index) => text.slice(0, index).split('\n').length;
const once = found => [...new Map(found.map(one => [one.text, one])).values()];

export function checkHtml(source) {
  const found = [], open = [], ids = new Map();
  const text = source.replace(/<!--[\s\S]*?-->|<(script|style)\b[^>]*>[\s\S]*?<\/\1>/gi, part => part.replace(/[^\n]/g, ' '));
  for (const match of text.matchAll(/<(\/?)([a-z][\w-]*)((?:"[^"]*"|'[^']*'|[^'">])*)>/gi)) {
    const [, closing, raw, rest] = match, tag = raw.toLowerCase(), line = lineAt(text, match.index);
    if (closing) {
      const at = open.findLastIndex(one => one.tag === tag);
      if (at < 0) found.push(item('bad', `</${tag}> closes a tag that was never opened.`, line));
      else {
        for (const one of open.splice(at).slice(1)) if (!['li', 'p', 'td', 'tr', 'th', 'option', 'dt', 'dd'].includes(one.tag)) found.push(item('bad', `<${one.tag}> is never closed.`, one.line));
      }
      continue;
    }
    if (tag === 'img' && !/\balt\s*=/i.test(rest)) found.push(item('tip', 'This image needs an alt text for people who cannot see it.', line));
    if (/\son\w+\s*=/i.test(rest)) found.push(item('tip', 'Use addEventListener in JavaScript instead of an on… attribute.', line));
    const id = rest.match(/\bid\s*=\s*["']?([\w-]+)/i)?.[1];
    if (id && ids.has(id)) found.push(item('bad', `The id “${id}” is already used on line ${ids.get(id)}.`, line));
    else if (id) ids.set(id, line);
    if (!VOID.has(tag) && !/\/\s*$/.test(rest)) open.push({ tag, line });
  }
  for (const one of open) if (!['html', 'body', 'head', 'p', 'li'].includes(one.tag)) found.push(item('bad', `<${one.tag}> is never closed.`, one.line));
  const tags = (text.match(/<[a-z]/gi) || []).length;
  if (tags && !/<h1\b/i.test(text)) found.push(item('tip', 'A page usually has one main heading, <h1>.'));
  return { found: once(found), facts: tags ? `${tags} elements` : '' };
}

export function checkCss(source, html = '') {
  const found = [];
  const text = source.replace(/\/\*[\s\S]*?\*\//g, part => part.replace(/[^\n]/g, ' '));
  let depth = 0;
  for (const match of text.matchAll(/[{}]/g)) {
    depth += match[0] === '{' ? 1 : -1;
    if (depth < 0) { found.push(item('bad', 'There is one } too many.', lineAt(text, match.index))); depth = 0; }
  }
  if (depth) found.push(item('bad', 'A } is missing at the end of a rule.', text.split('\n').length));
  let rules = 0;
  for (const block of text.matchAll(/([^{}]*)\{([^{}]*)\}/g)) {
    rules++;
    const start = block.index + block[1].length + 1;
    let offset = 0;
    for (const part of block[2].split(';')) {
      const line = lineAt(text, start + offset + part.search(/\S|$/));
      offset += part.length + 1;
      if (!part.trim()) continue;
      const [name, ...value] = part.split(':'), property = name.trim();
      if (!value.length) found.push(item('bad', `“${property.split('\n')[0]}” needs a colon and a value.`, line));
      else if (value.length > 1 && /\n\s*[a-z-]+$/i.test(value[0])) found.push(item('bad', 'A semicolon is missing at the end of this line.', line));
      else if (!property.startsWith('--') && !CSS.supports(property, 'inherit') && property !== 'src' && !block[1].includes('@')) found.push(item('bad', `“${property}” is not a CSS property.`, line));
      else if (!property.startsWith('--') && !part.includes('var(') && !block[1].includes('@') && !CSS.supports(property, value.join(':').replace(/!important/i, '').trim())) found.push(item('bad', `“${value.join(':').trim()}” is not a valid value for ${property}.`, line));
    }
  }
  if (html) {
    for (const name of new Set([...text.matchAll(/\.([a-z][\w-]*)[^{};]*\{/gi)].map(match => match[1]))) {
      if (!new RegExp(`class\\s*=\\s*["'][^"']*\\b${name}\\b`, 'i').test(html)) found.push(item('tip', `.${name} is styled, but no element in the HTML has that class.`));
    }
  }
  if (/!important/.test(text)) found.push(item('tip', 'Try to avoid !important. A more exact selector is easier to change later.'));
  return { found, facts: rules ? `${rules} rules` : '' };
}

export function checkJs(source, module = false) {
  const found = [];
  let tree;
  try {
    tree = acorn.parse(source, { ecmaVersion: 'latest', sourceType: module ? 'module' : 'script', locations: true, allowAwaitOutsideFunction: module, allowHashBang: true });
  } catch (error) {
    if (!module && /import|export|await/.test(error.message)) return checkJs(source, true);
    return { found: [item('bad', error.message.replace(/\s*\(\d+:\d+\)$/, '') + '.', error.loc?.line)], facts: '', broken: true };
  }
  let functions = 0, deepest = 0;
  const declared = new Map(), used = new Map(), constants = new Set();
  const names = (pattern, kind) => {
    if (!pattern) return;
    if (pattern.type === 'Identifier') { declared.set(pattern.name, pattern.loc.start.line); if (kind === 'const') constants.add(pattern.name); }
    else if (pattern.type === 'ObjectPattern') pattern.properties.forEach(one => names(one.value || one.argument, kind));
    else if (pattern.type === 'ArrayPattern') pattern.elements.forEach(one => names(one, kind));
    else if (pattern.type === 'AssignmentPattern') names(pattern.left, kind);
  };
  const ways = new Set(['map', 'forEach', 'filter', 'reduce', 'some', 'every', 'find']);
  const stopsIn = (node, inner = false) => node && typeof node === 'object' && (Array.isArray(node) ? node.some(one => stopsIn(one, inner)) :
    node.type === 'BreakStatement' ? !inner || node.label : node.type === 'ReturnStatement' || node.type === 'ThrowStatement' || node.type === 'AwaitExpression' || node.type === 'YieldExpression' ? true :
    /Function/.test(node.type) ? false : Object.values(node).some(one => one && typeof one === 'object' && stopsIn(one, inner || /^(For|While|DoWhile|Switch)/.test(node.type || ''))));
  (function walk(node, loops) {
    if (!node || typeof node !== 'object') return;
    if (Array.isArray(node)) return node.forEach(one => walk(one, loops));
    const line = node.loc?.start.line;
    if (/Function/.test(node.type || '')) functions++;
    if (/^(For|While|DoWhile)/.test(node.type || '')) loops++;
    if (node.type === 'CallExpression' && node.callee.type === 'MemberExpression' && ways.has(node.callee.property.name)) loops++;
    deepest = Math.max(deepest, loops);
    if (node.type === 'VariableDeclaration') {
      if (node.kind === 'var') found.push(item('tip', 'Use let or const instead of var.', line));
      node.declarations.forEach(one => names(one.id, node.kind));
    }
    if (node.type === 'Identifier') used.set(node.name, (used.get(node.name) || 0) + 1);
    if (node.type === 'BinaryExpression' && ['==', '!='].includes(node.operator) && node.right.value !== null) found.push(item('tip', `Use ${node.operator}= so that types are compared too.`, line));
    if (node.type === 'IfStatement' && node.test.type === 'AssignmentExpression') found.push(item('bad', 'A single = changes the variable. Use === to compare.', line));
    if (node.type === 'AssignmentExpression' && node.left.type === 'Identifier' && constants.has(node.left.name)) found.push(item('bad', `“${node.left.name}” is a const, so it cannot be changed.`, line));
    if (['WhileStatement', 'ForStatement'].includes(node.type) && (!node.test || node.test.value === true) && !stopsIn(node.body)) found.push(item('bad', 'This loop never ends. It needs a break.', line));
    if (node.type === 'CallExpression' && node.callee.name === 'eval') found.push(item('tip', 'Avoid eval. It runs any text as code, which is unsafe.', line));
    if (node.type === 'MemberExpression' && node.property.name === 'innerHTML' && !node.computed) found.push(item('tip', 'Use textContent for plain text. innerHTML can run harmful code that a visitor typed.', line));
    for (const key in node) if (key !== 'loc' && node[key] && typeof node[key] === 'object') walk(node[key], loops);
  })(tree.body, 0);
  for (const [name, line] of declared) if (used.get(name) === 1) found.push(item('tip', `“${name}” is never used.`, line));
  const lines = source.split('\n').filter(line => line.trim()).length;
  const facts = !lines ? '' : `${lines} lines, ${functions} function${functions === 1 ? '' : 's'}` + (deepest > 1 ? `, loops ${deepest} deep, so the work can grow like n${{ 2: '²', 3: '³' }[deepest] || `^${deepest}`}` : '');
  return { found: once(found), facts };
}
