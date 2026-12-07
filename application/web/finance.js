// Finance manager tab: a department summary page with a chat beside it.
// Every figure comes from /finance/* (procurement_finance.py); this file only renders.
const $ = id => document.getElementById('finance-' + id);
// Budget categories, in stack order; the server sends the same order with each summary.
const TYPES = ['capital', 'services', 'supplies', 'it', 'energy', 'pass_through'];
const CONTROLLABLE = TYPES.slice(0, 5);
const YEARS = ['2023', '2024', '2025', '2026'];
const SVG = 'http://www.w3.org/2000/svg';

const state = {dept: null, attribute: false, data: null, draft: null, preview: null, memo: [], recent: [], live: false,
  busy: false, saving: false, timer: null, loaded: false};

function money(cents, signed = false) {
  const value = cents / 100;
  const sign = signed ? (value > 0 ? '+' : value < 0 ? '−' : '') : (value < 0 ? '−' : '');
  const v = Math.abs(value);
  const text = v >= 1e9 ? '$' + (v / 1e9).toFixed(2) + 'B' : v >= 1e6 ? '$' + (v / 1e6).toFixed(1) + 'M'
    : v >= 1e3 ? '$' + Math.round(v / 1e3) + 'K' : '$' + Math.round(v).toLocaleString('en-US');
  return sign + text;
}
const pct = (value, signed = true) => value === null || value === undefined || !Number.isFinite(value) ? 'n/a'
  : (signed && value > 0 ? '+' : '') + value.toFixed(1) + '%';
const change = (now, before) => before ? 100 * (now - before) / before : null;
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === 'class') node.className = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children) if (child !== null && child !== undefined) node.append(child);
  return node;
}
function svg(tag, attrs = {}) {
  const node = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}
async function post(path, data) {
  const response = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({department: state.dept, attribute: state.attribute, ...data})});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}
const typeName = kind => state.data.types[kind];
const copyParams = p => ({rates: {...p.rates}, one_time: p.one_time});

// ------------------------------------------------------------------ loading

async function loadDepartments() {
  try {
    const response = await fetch('/finance/departments');
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    state.live = result.live;
    $('mode').textContent = result.live ? 'Chat: GPT interprets questions; Python computes every figure.'
      : 'Chat: offline rules. Python computes every figure.';
    const select = $('dept');
    select.replaceChildren(...result.departments.map(d =>
      el('option', {value: d.name}, d.name + ' · ' + money(d.controllable_fy2025) + ' FY2025')));
    select.value = result.departments.some(d => d.name === 'Fleet Op & Energy') ? 'Fleet Op & Energy'
      : result.departments[0].name;
    select.disabled = false;
    state.dept = select.value;
    await loadSummary(true);
  } catch (error) {
    $('status').textContent = error.message;
  }
}
async function loadSummary(resetChat) {
  $('status').textContent = 'Loading ' + state.dept + '…';
  try {
    state.data = await post('/finance/summary');
    state.draft = copyParams(state.data.plan.saved.params);
    state.preview = null;
    if (resetChat) resetConversation();
    $('status').textContent = '';
    $('body').hidden = false;
    render();
  } catch (error) {
    $('status').textContent = error.message;
  }
}

// ------------------------------------------------------------------ rendering

function render() {
  const d = state.data;
  $('chat-dept').textContent = d.department;
  renderTiles();
  renderChecks();
  renderChart();
  renderChanges();
  renderRisks();
  renderPlan();
  renderMemo();
  renderSuggestions();
}
function tile(label, value, note, warn = false) {
  return el('div', {class: 'fin-tile' + (warn ? ' warn' : '')}, el('span', {class: 'fin-tile-label'}, label),
    el('strong', {}, value), el('small', {}, note));
}
function renderTiles() {
  const h = state.data.headline;
  const saved = state.data.plan.saved;
  const pass = state.data.years['2025'].pass_through;
  $('tiles').replaceChildren(
    tile('FY2025 spend', money(h.controllable_fy2025), pct(h.change) + ' vs FY2024' +
      (pass ? ' · excludes ' + money(pass) + ' pass-throughs' : '')),
    tile('FY2026 plan', money(saved.fy2026.controllable), 'Jul–Dec 2025 actual orders: ' + money(h.fy2026_to_date) +
      (saved.fy2026.controllable ? ' (' + Math.round(100 * h.fy2026_to_date / saved.fy2026.controllable) + '% of plan)' : '')),
    tile('FY2027 plan', money(saved.controllable), 'Saved v' + saved.version));
}

function renderChecks() {
  // Only checks that change the numbers are shown; partial years are labelled on the chart.
  const items = state.data.checks.filter(c => c.kind !== 'partial').map(check => {
    let text = check.text;
    if (check.kind === 'relabel') {
      const [from, to] = [...check.labels].sort((a, b) => (b.fy2024 - b.fy2025) - (a.fy2024 - a.fy2025));
      text = check.group.replace(/ \(.*\)/, '') + ' was relabeled (' + from.label + ' → ' +
        check.labels.reduce((best, l) => l.fy2025 > best.fy2025 ? l : best).label + '). Combined in all comparisons.';
    } else if (check.kind === 'unattributed') {
      text = money(check.cents) + ' of lines with no department match this department\'s contracts.';
    }
    const row = el('div', {class: 'fin-check-item ' + check.kind},
      el('span', {class: 'fin-icon', 'aria-hidden': 'true'}, '⚠'), el('p', {}, text));
    if (check.kind === 'unattributed') {
      row.append(el('button', {type: 'button', class: state.attribute ? '' : 'primary',
        onclick: () => setAttribute(!state.attribute)}, state.attribute ? 'Included · undo' : 'Include'));
    }
    return row;
  });
  $('checks').replaceChildren(...items);
}

function setAttribute(value) {
  state.attribute = value;
  $('attribute').checked = value;
  loadSummary(false);
}

function renderChart() {
  const d = state.data;
  const hasPass = YEARS.some(y => d.years[y].pass_through);
  $('pass').closest('label').hidden = !hasPass;
  const showPass = $('pass').checked && hasPass;
  const kinds = showPass ? TYPES : CONTROLLABLE;
  const saved = d.plan.saved;
  const columns = [...YEARS.map(y => ({label: 'FY' + y, note: {'2023': 'Jan–Jun 2023', '2026': 'Jul–Dec 2025'}[y] || '', values: d.years[y]})),
    {label: 'FY2027', note: 'plan v' + saved.version + (saved.one_time ? ' · incl. one-time' : ''), values: saved, plan: true}];
  const max = Math.max(...columns.map(c => kinds.reduce((sum, k) => sum + (c.values[k] || 0), 0)), 1);
  const step = niceStep(max / 4);
  const top = Math.ceil(max / step) * step;
  const W = 640, H = 250, left = 56, right = 12, base = 205, height = 180;
  const chart = svg('svg', {viewBox: `0 0 ${W} ${H}`, role: 'img', class: 'fin-svg',
    'aria-label': 'Stacked columns of spend by fiscal year and type. See the table view for values.'});
  for (let v = 0; v <= top; v += step) {
    const y = base - height * v / top;
    chart.append(svg('line', {x1: left, x2: W - right, y1: y, y2: y, class: v ? 'fin-grid' : 'fin-axis'}));
    const label = svg('text', {x: left - 8, y: y + 4, class: 'fin-tick', 'text-anchor': 'end'});
    label.textContent = money(v * 100 / 100);
    chart.append(label);
  }
  const band = (W - left - right) / columns.length;
  const tip = $('chart').querySelector('.fin-tip') || el('div', {class: 'fin-tip', role: 'status'});
  columns.forEach((column, index) => {
    const x = left + band * index + band / 2 - 12;
    let y = base;
    const parts = kinds.filter(k => column.values[k] > 0);
    parts.forEach((kind, i) => {
      const value = column.values[kind];
      const h = Math.max(1, height * value / top);
      const isTop = i === parts.length - 1;
      const gap = i > 0 ? 2 : 0;
      const segment = svg('path', {d: segmentPath(x, y - h, 24, h - gap, isTop), class: 'fin-seg', fill: `var(--fin-${kind})`,
        tabindex: 0, 'aria-label': `${column.label} ${typeName(kind)} ${money(value)}`});
      const show = () => {
        tip.replaceChildren(el('strong', {}, column.label + (column.plan ? ' (saved plan)' : '')),
          el('span', {}, typeName(kind) + ': ' + money(value)),
          el('span', {}, 'Column total: ' + money(kinds.reduce((s, k) => s + (column.values[k] || 0), 0))));
        tip.style.left = Math.min(x / W * 100, 70) + '%';
        tip.style.top = Math.max(0, (y - h) / H * 100 - 8) + '%';
        tip.hidden = false;
      };
      segment.addEventListener('mouseenter', show);
      segment.addEventListener('focus', show);
      segment.addEventListener('mouseleave', () => { tip.hidden = true; });
      segment.addEventListener('blur', () => { tip.hidden = true; });
      chart.append(segment);
      y -= h;
    });
    // The plan column also carries the one-time allowance, which is not a category segment.
    const total = kinds.reduce((s, k) => s + (column.values[k] || 0), 0) + (column.plan ? column.values.one_time || 0 : 0);
    const value = svg('text', {x: x + 12, y: y - 6, class: 'fin-total', 'text-anchor': 'middle'});
    value.textContent = money(total);
    chart.append(value);
    const name = svg('text', {x: x + 12, y: base + 17, class: 'fin-xlabel', 'text-anchor': 'middle'});
    name.textContent = column.label;
    chart.append(name);
    if (column.note) {
      const note = svg('text', {x: x + 12, y: base + 32, class: 'fin-xnote', 'text-anchor': 'middle'});
      note.textContent = column.note;
      chart.append(note);
    }
  });
  tip.hidden = true;
  $('chart').replaceChildren(chart, tip);
  $('legend').replaceChildren(...kinds.map(kind => el('span', {class: 'fin-key'},
    el('i', {style: `background: var(--fin-${kind})`}), typeName(kind))));
  const defined = TYPES.filter(k => k !== 'pass_through' || hasPass);
  $('defs').replaceChildren(...defined.flatMap(kind => [el('dt', {}, el('i', {style: `background: var(--fin-${kind})`}),
    typeName(kind)), el('dd', {}, d.definitions[kind])]));
  const head = el('tr', {}, el('th', {}, 'Fiscal year'), ...TYPES.map(k => el('th', {class: 'number'}, typeName(k))),
    el('th', {class: 'number'}, 'Controllable'));
  const rows = columns.map(c => el('tr', {}, el('td', {}, c.label + (c.note ? ' (' + c.note + ')' : '')),
    ...TYPES.map(k => el('td', {class: 'number'}, money(c.values[k] || 0))),
    el('td', {class: 'number'}, money(CONTROLLABLE.reduce((s, k) => s + (c.values[k] || 0), 0) + (c.plan ? c.values.one_time || 0 : 0)))));
  $('table').replaceChildren(el('thead', {}, head), el('tbody', {}, ...rows));
}
function niceStep(raw) {
  const power = 10 ** Math.floor(Math.log10(raw || 1));
  return [1, 2, 2.5, 5, 10].map(m => m * power).find(s => s >= raw) || power * 10;
}
function segmentPath(x, y, w, h, round) {
  const r = round ? Math.min(4, h) : 0;
  return `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
}

function divergingRows(rows, container, scale = null) {
  const max = scale || Math.max(...rows.map(r => Math.abs(r.delta)), 1);
  container.replaceChildren(...rows.map(row => {
    const width = 50 * Math.abs(row.delta) / max;
    const bar = el('span', {class: 'fin-bar ' + (row.delta < 0 ? 'down' : 'up'),
      style: row.delta < 0 ? `right: 50%; width: ${width}%` : `left: 50%; width: ${width}%`});
    return el('button', {type: 'button', class: 'fin-row', onclick: row.ask, title: 'Ask why this changed'},
      el('span', {class: 'fin-row-label'}, el('span', {}, row.label, row.tag ? el('em', {class: 'fin-tag'}, row.tag) : null),
        row.sub ? el('small', {}, row.sub) : null),
      el('span', {class: 'fin-track'}, el('span', {class: 'fin-zero'}), bar),
      el('span', {class: 'fin-row-value'}, money(row.delta, true)));
  }));
}
function renderChanges() {
  const c = state.data.changes;
  divergingRows(CONTROLLABLE.map(kind => ({label: typeName(kind), delta: c.by_type[kind].delta,
    ask: () => ask('Why did ' + typeName(kind).toLowerCase() + ' change?', {intent: 'explain_change', target: typeName(kind)})})),
  $('types'));
  const rows = c.drivers.map(d => ({label: d.group.replace(' (all fuel labels)', ''), delta: d.delta,
    tag: d.one_time ? 'one-time' : null,
    ask: () => ask('Why did ' + d.group + ' change?', {intent: 'explain_change', group: d.group})}));
  const scale = Math.max(...rows.map(r => Math.abs(r.delta)), 1);
  divergingRows(rows.slice(0, 5), $('drivers'), scale);
  divergingRows(rows.slice(5), $('more'), scale);
  $('more-wrap').hidden = rows.length <= 5;
  $('more-label').textContent = 'Show ' + (rows.length - 5) + ' more';
}

function renderRisks() {
  const r = state.data.risks;
  const capital = r.capital_first_half;
  const late = capital.change !== null && capital.change < -25;
  $('risk-tiles').replaceChildren(
    tile('Single-vendor categories', r.single_vendor + ' of ' + r.categories_over_250k, 'one vendor has >80%',
      r.single_vendor > r.categories_over_250k / 2),
    tile('Largest vendor', pct(100 * (r.largest_vendor_share || 0), false), 'of FY2025 spend', (r.largest_vendor_share || 0) > 0.3),
    tile('Capital orders', pct(capital.change), 'Jul–Dec vs last year', late));
  for (const node of $('risk-tiles').querySelectorAll('.warn strong')) node.prepend(el('span', {'aria-label': 'Warning'}, '⚠ '));
  const head = el('tr', {}, el('th', {}, 'Category'), el('th', {class: 'number'}, 'FY2025'),
    el('th', {class: 'number'}, 'Top vendor share'));
  $('risk-table').replaceChildren(el('thead', {}, head), el('tbody', {}, ...r.top_categories.map(c => el('tr', {},
    el('td', {}, c.label), el('td', {class: 'number'}, money(c.cents)),
    el('td', {class: 'number'}, (c.top_vendor_share > 0.8 ? '⚠ ' : '') + Math.round(100 * c.top_vendor_share) + '%')))));
}

// ------------------------------------------------------------------ plan

// Plan parameters: an annual rate per category plus a one-time allowance, all defaulted from history.
const ratePct = rate => (rate > 0 ? '+' : '') + (100 * rate).toFixed(1) + '%';
const normal = p => ({rates: Object.fromEntries(CONTROLLABLE.map(k => [k, Math.round(1000 * p.rates[k])])),
  one_time: Math.round(p.one_time / 1e6)});
const sameParams = (a, b) => JSON.stringify(normal(a)) === JSON.stringify(normal(b));
function numberInput(value, step, label, onchange) {
  const input = el('input', {type: 'number', step, class: 'fin-rate-input', 'aria-label': label});
  input.value = value;
  input.addEventListener('change', () => { if (input.value !== '') onchange(Number(input.value)); schedulePreview(); });
  return input;
}
function renderPlan() {
  const saved = state.data.plan.saved;
  const shown = state.preview || saved;
  const dirty = !sameParams(state.draft, saved.params);
  const f = state.data.forecast;
  $('plan').replaceChildren(el('div', {class: 'fin-result' + (dirty ? ' dirty' : '')},
    el('span', {class: 'fin-tile-label'}, dirty ? 'Preview · not saved' : 'FY2027 plan · saved v' + saved.version),
    el('strong', {}, money(shown.controllable)),
    el('small', {}, (dirty ? money(shown.controllable - saved.controllable, true) + ' vs saved v' + saved.version + ' · '
      : '') + 'FY2026 ' + money(shown.fy2026.controllable))));
  const head = el('tr', {}, el('th', {}, 'Line'), el('th', {class: 'number'}, 'Starting point'),
    el('th', {class: 'number'}, 'Rate / year'), el('th', {class: 'number'}, 'FY2026'), el('th', {class: 'number'}, 'FY2027'));
  const rows = CONTROLLABLE.map(kind => el('tr', {},
    el('td', {}, typeName(kind), el('small', {class: 'fin-basis'}, f.basis[kind])),
    el('td', {class: 'number'}, money(f.base[kind])),
    el('td', {class: 'number'}, numberInput((100 * state.draft.rates[kind]).toFixed(1), '0.5', typeName(kind) + ' rate per year, percent',
      value => { state.draft.rates[kind] = value / 100; }), el('span', {class: 'muted'}, ' %')),
    el('td', {class: 'number'}, money(shown.fy2026[kind])), el('td', {class: 'number'}, money(shown[kind]))));
  rows.push(el('tr', {},
    el('td', {}, 'One-time projects', el('small', {class: 'fin-basis'}, 'FY2024–FY2025 average')),
    el('td', {class: 'number'}, money(f.one_time.allowance)),
    el('td', {class: 'number'}, el('span', {class: 'muted'}, '$ '), numberInput((state.draft.one_time / 1e8).toFixed(1), '0.1',
      'One-time allowance, millions of dollars', value => { state.draft.one_time = Math.max(0, value) * 1e8; }),
    el('span', {class: 'muted'}, ' M')),
    el('td', {class: 'number'}, money(shown.fy2026.one_time)), el('td', {class: 'number'}, money(shown.one_time))));
  rows.push(el('tr', {class: 'fin-total-row'}, el('td', {}, 'Total'), el('td', {class: 'number'},
    money(f.base_total + f.one_time.allowance)), el('td', {}), el('td', {class: 'number'}, money(shown.fy2026.controllable)),
    el('td', {class: 'number'}, money(shown.controllable))));
  $('rates').replaceChildren(el('thead', {}, head), el('tbody', {}, ...rows));
  const g = f.growth;
  $('plan-detail').replaceChildren(
    el('p', {}, 'Contracts & services, supplies and IT start from FY2025 and grow at the average of the two recent growth ' +
      'rates for these three combined: ' + pct(g.full_year) + ' (FY2025 vs FY2024) and ' + pct(g.half_year) +
      ' (Jul–Dec 2025 vs Jul–Dec 2024), so ' + pct(g.used) + ' a year' + (g.capped ? ', capped from ' + pct(g.average) : '') + '.'),
    el('p', {}, 'Capital outlay and energy jump with the timing of large orders, so they use the FY2024–FY2025 average, ' +
      'held flat. The one-time allowance is the average of FY2024 (' + money(f.one_time.fy2024) + ') and FY2025 (' +
      money(f.one_time.fy2025) + ') one-time orders: single orders of $1M+ that did not recur.' +
      (f.pass_through_base ? ' Debt and pass-throughs are excluded.' : '')));
  $('save').disabled = !dirty || state.saving;
  $('discard').disabled = !dirty || state.saving;
  $('save').textContent = dirty ? 'Save as v' + (state.data.plan.versions.length + 1) : 'Save';
  $('versions').replaceChildren(...state.data.plan.versions.map(v => el('li', {},
    'v' + v.version + ' · FY2027 ' + money(v.controllable) + ' · ' + v.note)));
}
function schedulePreview() {
  clearTimeout(state.timer);
  state.timer = setTimeout(refreshPreview, 150);
}
async function refreshPreview() {
  try {
    state.preview = await post('/finance/preview', {params: state.draft});
  } catch (error) {
    $('chat-status').textContent = error.message;
  }
  renderPlan();
}
async function savePlan() {
  if (state.saving) return;
  state.saving = true;
  renderPlan();
  try {
    state.data.plan = await post('/finance/save', {params: state.draft});
    state.preview = null;
    addMessage('assistant', 'Saved v' + state.data.plan.saved.version + ': FY2027 controllable ' +
      money(state.data.plan.saved.controllable) + '.');
  } catch (error) {
    $('chat-status').textContent = error.message;
  }
  state.saving = false;
  renderTiles();
  renderChart();
  renderPlan();
  renderMemo();
}
function discardPlan() {
  state.draft = copyParams(state.data.plan.saved.params);
  state.preview = null;
  renderPlan();
}

// ------------------------------------------------------------------ chat

function resetConversation() {
  $('chat').replaceChildren();
  state.recent = [];
  state.memo = [];
  addMessage('assistant', 'Ask about this department, or click a row in “What changed”.');
}
function addMessage(role, text, memoable = false) {
  const bubble = el('div', {class: 'bubble ' + (role === 'user' ? 'buyer' : 'assistant')},
    el('strong', {}, role === 'user' ? 'You' : 'Assistant'), el('p', {}, text));
  if (memoable) {
    const button = el('button', {type: 'button', class: 'fin-memo-add'}, '+ Memo');
    button.addEventListener('click', () => {
      state.memo.push(text);
      button.textContent = '✓ Added';
      button.disabled = true;
      renderMemo();
    });
    bubble.append(button);
  }
  $('chat').append(bubble);
  $('chat').scrollTop = $('chat').scrollHeight;
}
async function ask(message, override = null) {
  if (!message || state.busy) return;
  state.busy = true;
  $('send').disabled = true;
  addMessage('user', message);
  $('chat-status').textContent = 'Working…';
  try {
    const result = await post('/finance/ask', {message, draft: state.draft, recent: state.recent, override});
    addMessage('assistant', result.reply, !['clarify', 'save_plan', 'scenario'].includes(result.intent));
    state.recent.push({role: 'user', content: message}, {role: 'assistant', content: result.reply});
    state.recent = state.recent.slice(-8);
    $('chat-status').textContent = result.router && result.router !== 'model' && result.router !== 'button'
      && state.live ? 'Interpreted with ' + result.router + '.' : '';
    if (result.draft) {
      state.draft = result.draft;
      state.preview = result.preview;
      renderPlan();
      $('plan-title').scrollIntoView({behavior: 'smooth', block: 'center'});
    }
    if (result.plan) {
      state.data.plan = result.plan;
      state.draft = copyParams(result.plan.saved.params);
      state.preview = null;
      renderTiles();
      renderChart();
      renderPlan();
      renderMemo();
    }
  } catch (error) {
    $('chat-status').textContent = error.message;
  }
  state.busy = false;
  $('send').disabled = false;
}
function renderSuggestions() {
  const d = state.data;
  const late = d.risks.capital_first_half.change !== null && d.risks.capital_first_half.change < -25;
  const largest = CONTROLLABLE.reduce((a, b) => d.years['2025'][b] > d.years['2025'][a] ? b : a);
  const options = ['Get me ready for the budget meeting', 'What drove the change?',
    'What\'s in ' + typeName(largest).toLowerCase() + '?',
    late ? 'Is capital spending behind last year?' : 'Which vendors do we depend on?',
    'If I have to cut 10%, where does it come from?'];
  $('suggest').replaceChildren(...options.map(text => el('button', {type: 'button', class: 'chip', onclick: () => ask(text)}, text)));
}

// ------------------------------------------------------------------ memo

function memoText() {
  const d = state.data;
  const h = d.headline;
  const saved = d.plan.saved;
  const lines = [
    `# FY2027 purchasing budget: ${d.department}`,
    '',
    `Prepared ${new Date().toISOString().slice(0, 10)} from City of San Diego purchase orders (Jan 2023–Dec 2025). ` +
    'Figures are non-personnel purchase-order commitments by fiscal year (July–June), grouped by budget category; staff costs are not included.' +
    (d.attributed ? ' Lines without a department that match this department\'s recurring contracts are included.' : ''),
    '',
    '## Baseline',
    `- Controllable spend: ${money(h.controllable_fy2025)} in FY2025, ${pct(h.change)} vs FY2024 (${money(h.controllable_fy2024)}).`,
    ...CONTROLLABLE.map(k => `- ${typeName(k)}: ${money(d.years['2025'][k])} in FY2025.`),
  ];
  if (d.years['2025'].pass_through) lines.push(`- Debt and pass-throughs (water purchases, debt service): ${money(d.years['2025'].pass_through)}, outside the plan. Including them, the raw total changed ${pct(h.raw_change)}.`);
  lines.push(`- FY2026 first half (actual orders, Jul–Dec 2025; the data ends December 2025): ${money(h.fy2026_to_date)}, ${pct(h.fy2026_first_half_change)} vs Jul–Dec 2024.`,
    '', '## Categories', ...TYPES.filter(k => k !== 'pass_through' || d.years['2025'].pass_through).map(k => `- ${typeName(k)}: ${d.definitions[k]}`));
  const checks = d.checks.filter(c => c.kind !== 'partial');
  if (checks.length) lines.push('', '## Data checks', ...checks.map(c => '- ' + c.text));
  lines.push('', '## What changed, FY2024 → FY2025',
    ...CONTROLLABLE.map(k => `- ${typeName(k)}: ${money(d.changes.by_type[k].delta, true)}`),
    '', 'Largest movers:', ...d.changes.drivers.slice(0, 5).map(x => `- ${x.group}: ${money(x.old)} → ${money(x.new)} (${money(x.delta, true)})${x.one_time ? ', one-time' : ''}`));
  const r = d.risks;
  lines.push('', '## Risks',
    `- ${r.single_vendor} of ${r.categories_over_250k} categories over $250K depend on one vendor for more than 80% of spend (${money(r.single_vendor_cents)}).`,
    `- The largest vendor received ${pct(100 * (r.largest_vendor_share || 0), false)} of FY2025 controllable spend.`,
    `- Capital orders Jul–Dec: ${money(r.capital_first_half.fy2026)} vs ${money(r.capital_first_half.fy2025)} last year (${pct(r.capital_first_half.change)}).`);
  const f = d.forecast;
  lines.push('', `## FY2026–FY2027 plan (saved v${saved.version})`,
    `- FY2026: ${money(saved.fy2026.controllable)} (Jul–Dec 2025 actual orders: ${money(h.fy2026_to_date)}).`,
    `- FY2027: ${money(saved.controllable)}.`,
    ...CONTROLLABLE.map(k => `- ${typeName(k)}: ${money(saved[k])} (from ${f.basis[k]} ${money(f.base[k])}, ${ratePct(saved.rates[k])} a year).`),
    `- One-time projects allowance: ${money(saved.one_time)} a year (FY2024–FY2025 average of one-time orders: ${money(f.one_time.allowance)}).`,
    `- Method: operating categories grow at the average of the two recent growth rates (${pct(f.growth.used)} a year${f.growth.capped ? ', capped' : ''}); capital and energy use their two-year average; one-time orders are planned as a separate allowance.`);
  if (state.memo.length) lines.push('', '## Notes from analysis', ...state.memo.map(note => '- ' + note));
  return lines.join('\n') + '\n';
}
function renderMemo() {
  $('memo-note').textContent = 'Baseline, changes, risks and plan v' + state.data.plan.saved.version +
    (state.memo.length ? ', plus ' + state.memo.length + ' chat note' + (state.memo.length > 1 ? 's' : '') : '') + '.';
}

function downloadMemo() {
  const blob = new Blob([memoText()], {type: 'text/markdown'});
  const link = el('a', {href: URL.createObjectURL(blob),
    download: 'FY2027-budget-' + state.data.department.replace(/[^A-Za-z0-9]+/g, '-') + '.md'});
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

// ------------------------------------------------------------------ events

$('dept').addEventListener('change', () => {
  state.dept = $('dept').value;
  state.attribute = false;
  $('attribute').checked = false;
  loadSummary(true);
});
$('attribute').addEventListener('change', () => setAttribute($('attribute').checked));
$('pass').addEventListener('change', renderChart);
$('save').addEventListener('click', savePlan);
$('discard').addEventListener('click', discardPlan);
$('memo-download').addEventListener('click', downloadMemo);
$('memo-copy').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(memoText());
    $('memo-copy').textContent = 'Copied';
  } catch {
    $('memo-copy').textContent = 'Copy failed';
  }
  setTimeout(() => { $('memo-copy').textContent = 'Copy to clipboard'; }, 2000);
});
$('form').addEventListener('submit', event => {
  event.preventDefault();
  const text = $('message').value.trim();
  if (!text) return;
  $('message').value = '';
  ask(text);
});

// Load the data only when the tab is first opened: the first read of the CSV takes a few seconds.
function maybeLoad() {
  if (location.hash === '#finance' && !state.loaded) {
    state.loaded = true;
    loadDepartments();
  }
}
window.addEventListener('hashchange', maybeLoad);
maybeLoad();
