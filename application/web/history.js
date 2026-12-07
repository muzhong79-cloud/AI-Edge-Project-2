const byId = id => document.getElementById('history-' + id);
const dollars = new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'});
// Same compact format as the Budget tab ($63.0M, $345K); unit costs elsewhere keep full dollars.
const money = cents => {
  const v = Math.abs(cents / 100), sign = cents < 0 ? '−' : '';
  return sign + (v >= 1e9 ? '$' + (v / 1e9).toFixed(2) + 'B' : v >= 1e6 ? '$' + (v / 1e6).toFixed(1) + 'M'
    : v >= 1e4 ? '$' + Math.round(v / 1e3) + 'K' : dollars.format(v));
};
const number = value => value.toLocaleString('en-US');
let data, year = '2025', page = 0;
const pageSize = 20;
let supplyForecasts;
const examplePaper = 'recycled copy paper 8.5 x 11 letter 20 lb 30% recycled 5000 sheets case';
function showSourcing() {
  const item = supplyForecasts[Number(byId('forecast-item').value)];
  const before = item.unit_costs['2024'];
  const after = item.unit_costs['2025'];
  const threshold = byId('cost-trigger');
  const cap = byId('cost-cap');
  const alert = byId('cost-alert');
  const options = byId('sourcing-options');
  options.hidden = true;
  if (!(after > 0)) {
    alert.textContent = 'Order cost is unavailable for 2025.';
    return;
  }
  if ((!threshold.value && !cap.value) || !threshold.validity.valid || !cap.validity.valid) {
    alert.textContent = 'Enter a valid percentage increase or unit cost threshold.';
    return;
  }
  const change = before > 0 ? 100 * (after - before) / before : NaN;
  const triggered = (change >= threshold.valueAsNumber && change > 0) || after >= cap.valueAsNumber;
  const earlier = before > 0 ? dollars.format(before) + ' (2024) → ' : '';
  const comparison = Number.isFinite(change) ? ', ' + (change > 0 ? '+' : '') + change.toFixed(2) + '%.' :
    '. The 2024 cost is unavailable for a percentage comparison.';
  alert.textContent = 'Weighted order cost per ' + item.unit + ': ' + earlier +
    dollars.format(after) + ' (2025)' + comparison + ' ' +
    (triggered ? 'Alert triggered. Review alternatives.' : 'Alert threshold not reached.');
  options.hidden = !triggered;
  const specs = byId('search-specs').value.trim();
  const link = byId('public-search');
  link.hidden = !specs;
  if (specs) {
    const url = new URL('https://www.google.com/search');
    url.searchParams.set('q', specs + ' US office supplies suppliers');
    link.href = url;
  } else {
    link.removeAttribute('href');
  }
  byId('paper-candidates').hidden = specs !== examplePaper;
}
function resetSourcingSpecs() {
  const item = supplyForecasts[Number(byId('forecast-item').value)];
  const isExample = item.department === 'Library' && item.item.startsWith('Staples Recycled Copy Paper');
  byId('search-specs').value = isExample ? examplePaper : '';
  showSourcing();
}
const MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December'];
function windowLabel(horizon, index) {
  const offset = index * horizon;
  const year = 2026 + Math.floor(offset / 12);
  const month = offset % 12;
  if (horizon === 12) return 'Full year ' + year;
  if (horizon === 3) return 'Q' + (month / 3 + 1) + ' ' + year + ' (' + MONTHS[month] + '–' + MONTHS[month + 2] + ')';
  return MONTHS[month] + ' ' + year;
}
function fillWindows(item) {
  const select = byId('forecast-window');
  const groups = {12: 'Full year', 3: 'Quarter', 1: 'Month'};
  for (const horizon of [3, 12, 1]) {
    const result = item.results.find(entry => entry.horizon === horizon);
    const group = document.createElement('optgroup');
    group.label = groups[horizon];
    result.quantities.forEach((_, index) => group.append(new Option(windowLabel(horizon, index), horizon + ':' + index)));
    select.append(group);
  }
  select.value = '3:0';
}
function showForecast() {
  const item = supplyForecasts[Number(byId('forecast-item').value)];
  const [horizon, index] = byId('forecast-window').value.split(':').map(Number);
  const estimate = item.results.find(entry => entry.horizon === horizon);
  const monthsAhead = index * horizon;
  const amount = value => value.toLocaleString('en-US', {maximumFractionDigits: 1});
  byId('forecast-output').textContent = windowLabel(horizon, index) + ' estimated quantity: ' +
    amount(estimate.quantities[index]) + ' ' + item.unit +
    '. Method: ' + estimate.method + '. In ' + estimate.holdout_windows + ' test window' + (estimate.holdout_windows === 1 ? '' : 's') +
    ' in 2025, mean absolute error: ' +
    amount(estimate.holdout_mae) + ' ' + item.unit + '. Recent-order benchmark error: ' +
    amount(estimate.recent_mae) + ' ' + item.unit + '.' +
    (monthsAhead ? ' This window starts ' + monthsAhead + ' months after the last recorded order, so the real error is likely larger than the test shows.' : '');
}
byId('load-forecast').addEventListener('click', async () => {
  const button = byId('load-forecast');
  button.disabled = true;
  byId('forecast-output').textContent = 'Reading monthly orders and testing forecast accuracy…';
  try {
    const response = await fetch('/history/forecast');
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    if (!result.length) throw new Error('No recurring series matched the office-supply criteria.');
    supplyForecasts = result;
    result.forEach((item,index) => {
      const name = item.department + ' · ' + item.item + ' · ' + item.unit + ' · ' + item.code;
      byId('forecast-item').add(new Option(name,index));
    });
    const example = result.findIndex(item => item.department === 'Library' && item.item.startsWith('Staples Recycled Copy Paper'));
    if (example >= 0) byId('forecast-item').value = String(example);
    fillWindows(result[0]);
    byId('forecast-controls').hidden = false;
    byId('forecast-method').hidden = false;
    byId('sourcing-monitor').hidden = false;
    button.hidden = true;
    showForecast();
    resetSourcingSpecs();
  } catch (error) {
    byId('forecast-output').textContent = error.message;
    button.disabled = false;
  }
});
byId('forecast-item').addEventListener('change', () => {showForecast(); resetSourcingSpecs();});
byId('forecast-window').addEventListener('change', showForecast);
byId('cost-trigger').addEventListener('input', showSourcing);
byId('cost-cap').addEventListener('input', showSourcing);
byId('search-specs').addEventListener('input', showSourcing);
let trial;
function trialLine(text) {
  const line = document.createElement('p');
  line.textContent = text;
  byId('trial-result').append(line);
}
byId('trial-why').addEventListener('click', async () => {
  byId('trial-why').disabled = true;
  byId('trial-preview').disabled = true;
  byId('trial-commit').disabled = true;
  byId('trial-result').replaceChildren();
  try {
    if (!trial) {
      trialLine('Reading comparable purchase-order lines…');
      const response = await fetch('/history/toner-trial');
      const result = await response.json();
      if (!response.ok) throw new Error(result.error);
      trial = result;
      byId('trial-result').replaceChildren();
    }
    const before = trial.history['2024'];
    const after = trial.history['2025'];
    trialLine(trial.description + ' · ' + trial.department);
    trialLine('2024: ' + before.quantity + ' units, ' + money(before.value_cents) + ' in order value. 2025: ' +
      after.quantity + ' units, ' + money(after.value_cents) + '. The office ordered fewer units even though recorded value per unit rose from ' +
      money(before.value_per_unit_cents) + ' to ' + money(after.value_per_unit_cents) + '.');
    byId('trial-lines').textContent = trial.source_lines.map(line => line.date + ' · ' + line.order + '/' + line.item).join(' | ');
    byId('trial-source').hidden = false;
    byId('trial-preview').disabled = false;
  } catch (error) {
    byId('trial-result').replaceChildren();
    trialLine(error.message);
  } finally {
    byId('trial-why').disabled = false;
  }
});
function showAssessment(index, title) {
  const step = trial.steps[index];
  const value = step.assessment;
  trialLine(title + ' · Confirmed demand ' + step.confirmed_quantity + ' units (v' + step.version + '). OEM toner required.');
  trialLine('At ' + value.quantity + ' units, pay per unit costs ' + money(value.spot_cents) +
    ' and the subscription costs ' + money(value.subscription_cents) + '. Choose ' + value.recommended +
    ' for this scenario. Difference: ' + money(value.difference_cents) + '.');
}
byId('trial-preview').addEventListener('click', () => {
  const quote = trial.quotes;
  trialLine('Illustrative OEM quotes: ' + money(quote.spot_cents) + ' per unit, or ' + money(quote.subscription_cents) +
    ' annually for ' + quote.included + ' units, then ' + money(quote.overage_cents) + ' per extra unit.');
  showAssessment(1, 'Subscription preview');
  byId('trial-preview').disabled = true;
  byId('trial-commit').disabled = false;
});
byId('trial-commit').addEventListener('click', () => {
  showAssessment(2, 'Demand revised and confirmed');
  trialLine('At four units the fixed subscription still costs the same. Buying one fewer unit reduces the pay-per-unit cost enough to reverse the recommendation.');
  byId('trial-commit').disabled = true;
});
// Budget categories from the Budget tab, mapped by commodity code (see procurement_finance.py).
let budgetCategories = null;
const categoryOf = row => budgetCategories ? budgetCategories.codes[row.code] : undefined;
function active() { return data.scopes[byId('department').value]; }
function renderTable() {
  const search = byId('search').value.trim().toLowerCase();
  const wanted = byId('budget-category').value;
  const inYear = active()[year].categories;
  const matches = inYear.filter(row => (row.code + ' ' + row.name).toLowerCase().includes(search)
    && (!wanted || categoryOf(row) === wanted));
  const summary = byId('category-summary');
  if (wanted) {
    const total = matches.reduce((sum, row) => sum + row.cents, 0);
    const all = inYear.reduce((sum, row) => sum + row.cents, 0);
    summary.textContent = budgetCategories.names[wanted] + ' · ' + money(total) + ' in ' + year +
      (all ? ' (' + Math.round(100 * total / all) + '% of the total)' : '') + '. ' + budgetCategories.definitions[wanted];
  } else {
    summary.textContent = '';
  }
  const start = page * pageSize;
  const body = byId('categories');
  body.replaceChildren();
  for (const item of matches.slice(start,start + pageSize)) {
    const row = body.insertRow();
    const kind = categoryOf(item);
    for (const value of [item.code || '—', item.name, kind ? budgetCategories.names[kind] : '—', money(item.cents),
      number(item.lines)]) {
      const cell = row.insertCell();
      cell.textContent = value;
      if (row.cells.length > 3) cell.className = 'number';
    }
  }
  byId('category-title').textContent = 'Commodity breakdown · ' + year;
  byId('results').textContent = matches.length ? (start + 1) + '–' + Math.min(start + pageSize,matches.length) + ' of ' + number(matches.length) : 'No matching commodities';
  byId('previous').disabled = page === 0;
  byId('next').disabled = start + pageSize >= matches.length;
}
function renderTarget() {
  const input = byId('reduction');
  const result = byId('target-result');
  if (input.value === '' || !input.validity.valid) {
    result.textContent = 'Enter a reduction from 0 to 100%.';
    return;
  }
  const baseline = active()[year].cents;
  const reduction = Math.round(baseline * input.valueAsNumber / 100);
  result.textContent = year + ' baseline · Target ' + money(baseline - reduction) +
    ' · Required reduction ' + money(reduction);
}
function renderScope() {
  const cards = byId('years');
  cards.replaceChildren();
  for (const period of data.years) {
    const value = active()[period];
    const card = document.createElement('button');
    card.className = 'year';
    card.setAttribute('aria-pressed', period === year);
    card.append(period);
    const total = document.createElement('strong');
    total.textContent = money(value.cents);
    const count = document.createElement('small');
    count.textContent = number(value.lines) + ' lines';
    card.append(total,count);
    card.addEventListener('click', () => {year = period; page = 0; renderScope(); cards.querySelector('[aria-pressed=true]').focus();});
    cards.append(card);
  }
  renderTarget();
  renderTable();
}
byId('department').addEventListener('change', () => {page = 0; renderScope();});
byId('reduction').addEventListener('input', renderTarget);
byId('search').addEventListener('input', () => {page = 0; renderTable();});
byId('budget-category').addEventListener('change', () => {page = 0; renderTable();});
byId('next').addEventListener('click', () => {page++; renderTable();});
byId('previous').addEventListener('click', () => {page--; renderTable();});
async function loadOrderHistory() {
  if (location.hash !== '#history') return;
  window.removeEventListener('hashchange', loadOrderHistory);
  try {
    const [response, categories] = await Promise.all([fetch('/history/data'), fetch('/history/categories')]);
    data = await response.json();
    if (!response.ok) throw new Error(data.error);
    if (categories.ok) {
      budgetCategories = await categories.json();
      for (const kind of budgetCategories.order) {
        byId('budget-category').add(new Option(budgetCategories.names[kind], kind));
      }
    } else {
      byId('budget-category').closest('label').hidden = true;
    }
    for (const department of data.departments) byId('department').add(new Option(department,department));
    const a = data.audit;
    byId('audit').textContent = number(a.source_rows) + ' source rows. ' + number(a.included_lines) +
      ' unique order lines included. ' + number(a.conflicting_lines_excluded) +
      ' conflicting lines excluded. ' + number(a.multiple_department_lines || 0) +
      ' lines listed under multiple departments.';
    byId('status').hidden = true;
    byId('explorer').hidden = false;
    renderScope();
  } catch (error) {
    byId('status').textContent = error.message;
    byId('status').className = 'error';
  }
}
window.addEventListener('hashchange', loadOrderHistory);
loadOrderHistory();
