const byId = id => document.getElementById('benchmark-' + id);
const variant = byId('variant');
const scenario = byId('scenario');
const chat = byId('chat');
const trace = byId('trace');
const statusLine = byId('status');
const message = byId('message');
let session, records = [], saved = null, config, busy = false, activePreview = null;

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content !== undefined) node.textContent = content;
  if (className) node.className = className;
  return node;
}
async function request(path, data) {
  const response = await fetch(path, data ? {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(data)
  } : undefined);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}
function status(text, error = false) {
  statusLine.textContent = text;
  statusLine.classList.toggle('error', error);
}
function bubble(role, content) {
  const box = element('div', undefined, 'bubble ' + role);
  box.append(element('strong', role === 'user' ? 'Buyer' : 'Assistant'), element('p', content));
  chat.append(box);
  chat.scrollTop = chat.scrollHeight;
}
function requirements(state) {
  const budget = state.budget_usd === null ? 'Budget pending' : '$' + state.budget_usd + ' max';
  const capacity = state.min_sheets === null ? 'Capacity pending' : state.min_sheets + ' sheets min';
  return budget + ' · ' + capacity;
}
function showState(output) {
  if (output?.action === 'preview') activePreview = output;
  if (!output || ['commit','discard_preview'].includes(output.action)) activePreview = null;
  renderState(output, activePreview);
}
function renderState(output, preview) {
  byId('version').textContent = output?.model_version ? '· v' + output.model_version : '';
  byId('committed').textContent = output ? requirements(output.committed_state) : 'Awaiting requirements';
  byId('current-pick').textContent = output?.committed_recommendation_id ? 'Pick ' + output.committed_recommendation_id : '';
  byId('preview').textContent = preview ? requirements(preview.evaluated_state) : 'No active preview';
  byId('preview-pick').textContent = preview?.scenario_recommendation_id ? 'Pick ' + preview.scenario_recommendation_id : '';
  const labels = {feasible:'Catalog check · feasible', infeasible:'Catalog check · no feasible product', not_evaluated:'No new catalog check on this turn'};
  const checked = byId('result');
  checked.textContent = output ? labels[output.status] : 'Catalog check appears once requirements are complete.';
  const options = output?.conflict?.alternatives;
  if (options) {
    const keepBudget = options.keep_budget;
    const keepCapacity = options.keep_capacity;
    if (keepBudget) checked.append(element('div', 'Keep budget · ' + keepBudget.shortfall_vs_original_sheets + ' fewer sheets (' + keepBudget.product_id + ')'));
    if (keepCapacity) checked.append(element('div', 'Keep capacity · $' + keepCapacity.extra_budget_vs_original_usd + ' more (' + keepCapacity.product_id + ')'));
  }
}
function entry(label, output, plan) {
  const panel = element('details', undefined, 'entry');
  panel.append(element('summary', label + ' · ' + output.action.replaceAll('_', ' ')));
  panel.append(element('pre', JSON.stringify(plan ? {model_plan:plan, catalog_result:output} : output, null, 2)));
  trace.append(panel);
  showState(output);
  const previewAtTurn = activePreview;
  panel.querySelector('summary').addEventListener('click', () => renderState(output, previewAtTurn));
}
function clear() {
  chat.replaceChildren();
  trace.replaceChildren();
  byId('runs').replaceChildren();
  byId('runs').hidden = true;
  byId('score').hidden = true;
  byId('download').disabled = true;
  session = null;
  records = [];
  saved = null;
  showState(null);
}
function updateControls() {
  for (const id of ['variant', 'reset', 'scenario', 'replay']) byId(id).disabled = busy;
  byId('compare').disabled = busy || !config?.live;
  byId('composer').querySelector('button').disabled = busy;
}
async function work(callback, label) {
  if (busy) return;
  busy = true;
  updateControls();
  status(label);
  try { await callback(); }
  catch (error) { status(error.message, true); }
  finally { busy = false; updateControls(); }
}
function showRun(run) {
  chat.replaceChildren();
  trace.replaceChildren();
  showState(null);
  for (const turn of run.trace.transcript) bubble(turn.role, turn.content);
  for (const turn of run.trace.requests || []) {
    const plan = run.trace.model_plans?.find(item => item.stage === turn.stage)?.plan;
    if (turn.structured_output) entry(turn.stage, turn.structured_output, plan);
    else trace.append(element('p', turn.stage + ' · error', 'error'));
  }
  const score = byId('score');
  score.hidden = false;
  score.textContent = 'Structured checks: ' + (run.score.structured_passed ? 'Passed' : 'Failed') +
    ' · Explanation review: ' + run.score.explanation_review_status.replaceAll('_', ' ');
  if (run.trace.runner_error) score.append(element('p', run.trace.runner_error, 'error'));
}
function replay(path) {
  work(async () => {
    const result = await request(path, {case_id:scenario.value, variant:variant.value});
    clear();
    saved = result;
    byId('download').disabled = false;
    if (result.runs.length > 1) {
      const options = byId('runs');
      options.hidden = false;
      for (const run of result.runs) {
        const button = element('button', (run.variant === 'history' ? 'Conversation' : 'Conversation + ledger') +
          ' · ' + (run.score.structured_passed ? 'Passed' : 'Failed'));
        button.addEventListener('click', () => showRun(run));
        options.append(button);
      }
    }
    showRun(result.runs[0]);
    status('Case complete. Choose New chat to try your own messages.');
  }, 'Running case…');
}
function newChat() {
  clear();
  chat.append(element('p','Tell the assistant what you need, or run a benchmark case above.','muted'));
  status(config.live ? 'Live model available · ' + config.model : 'Offline rule-based demo available.');
}
byId('replay').addEventListener('click', () => replay('/replay'));
byId('compare').addEventListener('click', () => replay('/compare'));
byId('reset').addEventListener('click', newChat);
variant.addEventListener('change', newChat);
byId('composer').addEventListener('submit', event => {
  event.preventDefault();
  const text = message.value.trim();
  if (!text || busy) return;
  work(async () => {
    if (saved?.runs) newChat();
    if (!session) session = (await request('/start', {variant:variant.value})).session_id;
    const response = await request('/turn', {session_id:session, message:text});
    if (!records.length) chat.replaceChildren();
    bubble('user', text);
    bubble('assistant', response.assistant_message);
    records.push({message:text, ...response});
    entry('Turn ' + records.length, response.output, response.model_plan);
    saved = {variant:variant.value, records};
    byId('download').disabled = false;
    message.value = '';
    status('');
  }, 'Checking your request…');
});
byId('download').addEventListener('click', () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(saved, null, 2)],{type:'application/json'}));
  const link = element('a');
  link.href = url;
  link.download = 'procurement-trace.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
work(async () => {
  config = await request('/config');
  for (const option of variant.options) option.disabled = !config.live && option.value !== 'rule';
  for (const [id,label] of Object.entries(config.cases)) {
    const option = element('option', label);
    option.value = id;
    scenario.append(option);
  }
  const table = element('table');
  const heading = table.createTHead().insertRow();
  for (const name of ['Product','Price','Capacity','Weight']) heading.append(element('th', name));
  const body = table.createTBody();
  for (const product of config.products) {
    const row = body.insertRow();
    for (const value of [product.id + ' · ' + product.title, '$' + product.price_usd, product.capacity_sheets + ' sheets', product.weight_g + ' g']) row.insertCell().textContent = value;
  }
  byId('catalog').append(table);
  newChat();
}, 'Loading the catalog…');
