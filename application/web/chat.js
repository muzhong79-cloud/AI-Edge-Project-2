const byId = id => document.getElementById('chat-' + id);
let session;
let sessionIsOffline = false;
const turns = [];
async function request(path, data) {
  const response = await fetch(path, data ? {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)
  } : undefined);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}
async function sendTurn(message) {
  if (!session) {
    const config = await request('/config');
    session = (await request('/start', {variant: 'chat'})).session_id;
    sessionIsOffline = !config.live;
  }
  try {
    return await request('/turn', {session_id: session, message});
  } catch (error) {
    if (error.message !== 'This conversation has expired. Start a new chat.') throw error;
    const config = await request('/config');
    if (!sessionIsOffline || config.live) {
      throw new Error('The server lost this session. Your message is still in the input box. Choose New chat to continue.');
    }

    byId('status').textContent = 'Reconnecting and restoring this conversation…';
    const restored = (await request('/start', {variant: 'chat'})).session_id;
    for (const turn of turns) {
      const result = await request('/turn', {session_id: restored, message: turn.message});
      if (JSON.stringify(result) !== JSON.stringify(turn.result)) {
        throw new Error('The demo changed and could not restore this conversation. Your message is still in the input box. Choose New chat to continue.');
      }
    }
    session = restored;
    return request('/turn', {session_id: session, message});
  }
}

function show(role, text, source, citations = []) {
  const box = document.createElement('div');
  box.className = 'bubble ' + role;
  const tag = document.createElement('strong');
  tag.textContent = role === 'buyer' ? 'You' : 'Assistant';
  const content = document.createElement('p');
  const characters = Array.from(text);
  let cursor = 0;
  const links = citations.filter(citation => citation.url.startsWith('https://'));
  function citationLink(citation) {
    const link = document.createElement('a');
    link.href = citation.url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.textContent = citation.title;
    return link;
  }
  const inline = links.filter(citation =>
    Number.isInteger(citation.index) && citation.index >= 0 && citation.index <= characters.length
  ).sort((left, right) => left.index - right.index);
  for (const citation of inline) {
    content.append(characters.slice(cursor, citation.index).join(''), ' ', citationLink(citation));
    cursor = citation.index;
  }
  content.append(characters.slice(cursor).join(''));
  for (const citation of links) {
    if (!inline.includes(citation)) content.append(document.createElement('br'), citationLink(citation));
  }
  box.append(tag, content);
  if (source) {
    const link = document.createElement('a');
    link.href = source;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.textContent = 'Search for alternatives ↗';
    box.append(link);
  }
  byId('chat').append(box);
  byId('chat').scrollTop = byId('chat').scrollHeight;
}

// Example prompts come from the offline evaluation, so each one works without GPT.
const PROMPTS = {
  forecast: 'Forecast Staples Recycled Copy Paper (KAR) for the Library for the first quarter of 2026.',
  forecast2027: 'Forecast Staples Recycled Copy Paper (KAR) for the Library for the full year 2027.',
  quote: 'Which costs less at $80 per unit or a subscription of $200 that includes 3 units?',
  cut40: 'What if demand is reduced by 40%?',
  cut20: 'What if demand is reduced by 20%?',
  notice: 'The supplier price goes to $100 effective 2026-01-01.',
  alert: 'Find alternatives if average unit cost rises by 4%.',
  market: 'Compare supplier prices and customer reviews for 30% recycled US letter copy paper, 5,000 sheets.',
  confirm: 'Yes, confirm that.',
  cancel: 'Never mind.',
};
const CAPABILITIES = [
  {id:'forecast', title:'Forecast an order', text:'How much will a department need in any month, quarter or year of 2026–2027, based on 2023–2025 orders?',
    prompt:PROMPTS.forecast, tag:'Start here'},
  {id:'quote', title:'Compare quotes', text:'Unit pricing vs a subscription at the forecast quantity.',
    prompt:PROMPTS.quote, needsItem:true, tag:'Uses your forecast'},
  {id:'whatif', title:'Ask “what if”', text:'Preview a demand change. Nothing is saved until you confirm.',
    prompt:PROMPTS.cut40, needsItem:true, tag:'Uses your forecast'},
  {id:'notice', title:'Supplier price increase', text:'See the cost impact of a new price from a given date.',
    prompt:PROMPTS.notice, needsItem:true, tag:'Uses your forecast'},
  {id:'alert', title:'Watch unit cost', text:'Flag the item if its average cost rose past a threshold.',
    prompt:PROMPTS.alert, needsItem:true, tag:'Uses your forecast'},
  {id:'market', title:'Check the market', text:'Compare supplier listings against your budget and delivery needs.',
    prompt:PROMPTS.market, tag:'Works on its own'},
];
const MENU_LABELS = {forecast:'Forecast', quote:'Quotes', whatif:'What if', notice:'Price notice', alert:'Cost alert', market:'Market'};

let hasItem = false;

// "Your plan" keeps the latest value of each part of the purchase decision in plain language.
let plan = {};
const usd = value => value.toLocaleString('en-US', {style:'currency', currency:'USD'});
const MONTH_NAMES = ['January','February','March','April','May','June','July','August','September','October','November','December'];
function periodLabel({start, horizon}) {
  const [year, month] = start.split('-').map(Number);
  if (horizon === 12) return 'Full year ' + year;
  if (horizon === 3) return 'Q' + ((month + 2) / 3) + ' ' + year;
  return MONTH_NAMES[month - 1] + ' ' + year;
}
function updatePlan(result) {
  const confirmed = result.confirmed || {};
  const unit = confirmed.unit || '';
  if (confirmed.item) {
    if (plan.itemKey !== confirmed.department + confirmed.item + unit) plan = {itemKey: confirmed.department + confirmed.item + unit};
    plan.item = confirmed.item.replace(/[,\s]+$/, '') + ' (' + unit + ') · ' + confirmed.department;
  }
  if (result.forecast) {
    plan.forecast = result.forecast.quantity + ' ' + unit + ' for ' + periodLabel(result.forecast);
    delete plan.demand;
    delete plan.comparison;
    delete plan.price;
  }
  if (confirmed.quantity !== undefined) {
    plan.demand = confirmed.quantity + ' ' + unit + ' (confirmed, v' + confirmed.version + ')';
  }
  plan.pending = result.demand_preview
    ? 'Demand ' + result.demand_preview.quantity + ' ' + result.demand_preview.unit + ' — preview, not saved' : undefined;
  if (result.comparison) {
    const c = result.comparison;
    if (c.subscription_total === null) {
      plan.comparison = c.units + ' units at ' + usd(c.spot_total) + ' per unit; subscription overage fee needed';
    } else {
      const gap = Math.abs(c.spot_total - c.subscription_total);
      plan.comparison = 'Per unit ' + usd(c.spot_total) + ' vs subscription ' + usd(c.subscription_total) + ' → ' +
        (c.preferred === 'tie' ? 'same cost' : (c.preferred === 'per unit' ? 'per unit' : 'subscription') + ' saves ' + usd(gap));
    }
  }
  if (result.scenario) {
    const s = result.scenario;
    plan.price = 'From ' + s.effective_date + ': per-unit total ' + usd(s.old_spot_total) + ' → ' + usd(s.new_spot_total) +
      (s.applies_in_window ? '' : ' (after the forecast window)');
  }
  if (result.triggered !== undefined) plan.alert = result.triggered ? 'Unit cost passed your threshold' : 'Unit cost within your threshold';
  if (result.market_requirements) {
    const m = result.market_requirements;
    plan.market = [m.cartons && m.cartons + ' cartons', m.budget_usd && 'budget ' + usd(m.budget_usd),
      m.delivery_required && 'delivery required'].filter(Boolean).join(' · ') || 'Supplier listings checked';
  }
  renderPlan();
}
function renderPlan() {
  const rows = [['item','Item'], ['forecast','Forecast'], ['demand','Demand'], ['pending','Pending'],
    ['comparison','Lowest cost'], ['price','Price change'], ['alert','Cost alert'], ['market','Market']];
  const list = byId('plan');
  list.replaceChildren();
  for (const [key, label] of rows) {
    if (!plan[key]) continue;
    const term = document.createElement('dt');
    term.textContent = label;
    const value = document.createElement('dd');
    value.textContent = plan[key];
    if (key === 'pending') value.className = 'pending';
    list.append(term, value);
  }
  byId('plan-empty').hidden = list.childElementCount > 0;
}
let busy = false;

function hint(text) {
  const status = byId('status');
  status.textContent = text;
  status.classList.toggle('hint', Boolean(text));
}
// Cards and menu buttons fill the input so the buyer can read or edit the request before sending.
function prefill(capability) {
  const message = byId('message');
  if (capability.needsItem && !hasItem) {
    message.value = PROMPTS.forecast;
    hint(capability.title + ' builds on a forecast, so start with this one. ' +
      'After it runs, the next steps below the chat will take you there.');
  } else {
    message.value = capability.prompt;
    hint('Edit the example if you like, then press Send.');
  }
  message.focus();
}
function buildStartingPoints() {
  for (const capability of CAPABILITIES) {
    const card = document.createElement('button');
    card.type = 'button';
    card.className = 'card' + (capability.id === 'forecast' ? ' start' : '');
    const title = document.createElement('strong');
    title.textContent = capability.title;
    const text = document.createElement('span');
    text.textContent = capability.text;
    const tag = document.createElement('small');
    tag.className = 'tag';
    tag.textContent = capability.tag;
    card.append(title, text, tag);
    card.addEventListener('click', () => prefill(capability));
    byId('cards').append(card);

    const item = document.createElement('button');
    item.type = 'button';
    item.textContent = MENU_LABELS[capability.id];
    item.title = capability.text;
    item.addEventListener('click', () => prefill(capability));
    byId('menu').append(item);
  }
}

// The forecast clarification lists choices as "Department · Product (UNIT) / ...".
function departmentChoices(reply) {
  const list = reply.split('? ').slice(1).join('? ');
  if (!list.includes(' · ')) return [];
  return [...new Set(list.split(' / ').map(choice => choice.split(' · ')[0].trim()).filter(Boolean))].slice(0, 4);
}
// Next steps follow the structured action the server returns, not the wording of the reply.
function nextSteps(result) {
  const chip = (label, message, kind) => ({label, message, kind});
  const missing = result.missing || [];
  switch (result.action) {
    case 'forecast':
      if (result.forecast) return [chip('Compare $80/unit vs $200 subscription', PROMPTS.quote),
        chip('What if demand drops 40%?', PROMPTS.cut40), chip('Is unit cost rising?', PROMPTS.alert)];
      if (departmentChoices(result.reply).length) return departmentChoices(result.reply).map(name => chip(name, name));
      if (missing.includes('forecast period')) return ['Q1 2026', 'Q1 2027', 'Full year 2027'].map(period => chip(period, period));
      return [chip('Library copy paper, Q1 2026', PROMPTS.forecast), chip('Library copy paper, 2027', PROMPTS.forecast2027)];
    case 'source':
      return [chip('Compare $80/unit vs $200 subscription', PROMPTS.quote), chip('What if demand drops 40%?', PROMPTS.cut40)];
    case 'quote':
      if (missing.includes('included_quantity')) return [chip('3 units included', '3 units'), chip('Cancel', PROMPTS.cancel, 'cancel')];
      return [chip('Use the $80 vs $200 example', PROMPTS.quote)];
    case 'preview':
      if (result.demand_preview) return [chip('✓ Confirm this change', PROMPTS.confirm, 'confirm'),
        chip('✗ Keep current plan', PROMPTS.cancel, 'cancel'), chip('Try a 20% cut instead', PROMPTS.cut20)];
      return [chip('What if demand drops 40%?', PROMPTS.cut40), chip('What if demand drops 20%?', PROMPTS.cut20),
        chip('Supplier raises price to $100', PROMPTS.notice)];
    case 'commit':
      return [chip('Compare quotes on the new plan', PROMPTS.quote), chip('Supplier raises price to $100', PROMPTS.notice)];
    case 'supplier_price':
      if (missing.includes('unit_price')) return [chip('$100 from 2026-01-01', PROMPTS.notice)];
      if (missing.includes('effective_date')) return [chip('From 2026-01-01', '2026-01-01'), chip('From 2026-04-01', '2026-04-01')];
      return [chip('Use a date at the start of the quarter', PROMPTS.notice)];
    case 'price_preview':
      return [chip('Compare quotes again', PROMPTS.quote), chip('What if demand drops 40%?', PROMPTS.cut40)];
    case 'market': {
      const needs = result.market_requirements;
      if (!needs) {
        if (missing.includes('product specification')) return [chip('30% recycled copy paper, 5,000 sheets', PROMPTS.market)];
        if (result.search_url || /do not have verified/i.test(result.reply)) return [chip('Back to the paper comparison', PROMPTS.market)];
        return [chip('10 cartons', 'What if I buy 10 boxes?'), chip('Budget is $800', 'Our budget is $800.')];
      }
      const steps = [chip('3 more cartons', 'Same paper, 3 more.')];
      if (needs.budget_usd === null) steps.unshift(chip('Budget is $800', 'Our budget is $800.'));
      if (!needs.delivery_required) steps.push(chip('I need delivery', 'I need delivery.'));
      steps.push(chip('Forecast an order instead', PROMPTS.forecast));
      return steps;
    }
    default:
      if (/no demand preview/i.test(result.reply)) return [chip('What if demand drops 40%?', PROMPTS.cut40)];
      return hasItem ? [chip('Compare quotes', PROMPTS.quote), chip('What if demand drops 40%?', PROMPTS.cut40)]
        : [chip('Forecast Library copy paper', PROMPTS.forecast), chip('Check the market', PROMPTS.market)];
  }
}
function showChips(steps) {
  const box = byId('chips');
  box.replaceChildren();
  for (const step of steps) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'chip' + (step.kind ? ' ' + step.kind : '');
    button.textContent = step.label;
    button.title = 'Sends: ' + step.message;
    button.addEventListener('click', () => send(step.message));
    box.append(button);
  }
  box.hidden = !steps.length;
}
function setBusy(value) {
  busy = value;
  byId('send').disabled = byId('reset').disabled = value;
  for (const button of document.querySelectorAll('#chat-chips button, #chat-menu button, #chat-cards button')) button.disabled = value;
}

async function send(text) {
  if (!text || busy) return;
  setBusy(true);
  hint('');
  byId('status').textContent = 'Checking your request…';
  try {
    const result = await sendTurn(text);
    turns.push({message: text, result});
    byId('welcome').hidden = true;
    byId('menu').hidden = false;
    show('buyer', text);
    show('assistant', result.reply, result.search_url, result.sources);
    hasItem = Boolean(result.confirmed?.item);
    updatePlan(result);
    if (byId('message').value.trim() === text) byId('message').value = '';
    byId('status').textContent = '';
    setBusy(false);
    showChips(nextSteps(result));
  } catch (error) {
    byId('status').textContent = error.message;
    setBusy(false);
  } finally {
    byId('message').focus();
  }
}
byId('form').addEventListener('submit', event => {
  event.preventDefault();
  send(byId('message').value.trim());
});
byId('reset').addEventListener('click', () => {
  session = null;
  sessionIsOffline = false;
  turns.length = 0;
  hasItem = false;
  for (const id of ['chat','status','chips']) byId(id).replaceChildren();
  plan = {};
  renderPlan();
  byId('chips').hidden = true;
  byId('menu').hidden = true;
  byId('welcome').hidden = false;
  byId('message').value = '';
  hint('');
  byId('message').focus();
});
buildStartingPoints();
request('/config').then(config => {
  byId('mode').textContent = config.live ? 'GPT-assisted chat · ' + config.model : 'Offline demo · GPT is not connected';
}).catch(error => {byId('mode').textContent = error.message;});
