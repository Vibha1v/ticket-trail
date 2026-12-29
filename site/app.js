const $ = (id) => document.getElementById(id);

const EXAMPLES = [
  ['Wi-Fi', 'wifi', 'Wifi keeps dropping', 'The library wifi disconnects my laptop every ten minutes.'],
  ['Fees', 'receipt', 'Paid twice', 'My exam fee payment went through twice and I need a refund for one.'],
  ['Hostel', 'fan', 'Broken fan', 'The fan in my hostel room stopped working last night.'],
  ['Too vague', 'cloud-fog', 'Help', 'It is broken'],
  ['Sensitive', 'heart-handshake', 'Need help', 'Two seniors are ragging me near the hostel gate.'],
  ['Wants a person', 'message-circle', 'Marks query', 'Please let me talk to a real person about my internal marks.'],
];

const TEAM_ICONS = {
  'IT Support': 'monitor',
  'Accounts Office': 'wallet',
  'Academic Section': 'graduation-cap',
  'Hostel Office': 'bed-double',
  'Student Help Desk': 'life-buoy',
  'Human Help Desk': 'user-round',
  'Student Welfare Officer': 'heart-handshake',
};

const REASONS = {
  sensitive_content: 'Sensitive topic',
  human_requested: 'Student asked for a person',
  too_little_detail: 'Too little detail',
  low_confidence: 'AI was not confident',
  invalid_model_output: 'AI gave an invalid answer',
  model_unavailable: 'AI was not available',
};
const reasonText = (r) => r.escalation_reasons.map((x) => REASONS[x] || x).join(', ');

// All text goes in through textContent, so a ticket can never inject HTML
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', `icons.svg#${name}`);
  svg.setAttribute('class', 'i');
  svg.setAttribute('aria-hidden', 'true');
  svg.append(use);
  return svg;
}

function tile(name) {
  const node = el('span', undefined, 'tile');
  node.append(icon(name));
  return node;
}

function meter(value) {
  const node = el('span', undefined, 'meter');
  const bar = el('i');
  bar.style.width = `${value * 100}%`;
  node.append(bar);
  return node;
}

function drawTrail(stops, arrive = false) {
  $('trail').className = arrive ? 'arrive' : '';
  $('trail').replaceChildren(...stops.map(([name, title, detail, state, confidence]) => {
    const li = el('li', undefined, state);
    const text = el('div');
    text.append(el('strong', title));
    if (confidence !== undefined) text.append(meter(confidence));
    text.append(el('span', detail, 'detail'));
    li.append(tile(name), text);
    return li;
  }));
}

const idle = () => drawTrail([
  ['clipboard-check', 'Input check', 'Are all fields present and valid?'],
  ['scan-text', 'AI classification', 'Ollama picks a category and a confidence score'],
  ['shield-check', 'Escalation rules', 'Fixed rules decide if a person is needed'],
  ['signpost', 'Destination', 'A team, or a person in the staff queue'],
]);

const busy = () => drawTrail([
  ['clipboard-check', 'Input check', 'Sent', 'go'],
  ['scan-text', 'AI classification', 'Working. The first ticket can take a minute.', 'busy'],
  ['shield-check', 'Escalation rules', 'Waiting'],
  ['signpost', 'Destination', 'Waiting'],
]);

function showResult(r) {
  $('raw').hidden = false;
  $('raw').querySelector('pre').textContent = JSON.stringify(r, null, 2);
  $('reply').hidden = !r.message;
  $('reply').textContent = r.message || '';
  if (r.status !== 'routed' && r.status !== 'escalated') {
    $('trail-title').textContent = 'Ticket not accepted';
    drawTrail([['circle-alert', 'Stopped', (r.errors || ['Something went wrong']).join('. '), 'stop']], true);
    return;
  }
  const escalated = r.status === 'escalated';
  $('trail-title').textContent = `Route for ${r.ticket_id}`;
  drawTrail([
    ['clipboard-check', 'Input check', 'All fields are valid', 'go'],
    ['scan-text', 'AI classification', r.category
      ? `${r.category}, ${Math.round(r.confidence * 100)}% confident, ${r.priority} priority. ${r.summary}`
      : 'No usable answer', r.category ? 'go' : 'stop', r.category ? r.confidence : undefined],
    ['shield-check', 'Escalation rules', escalated ? reasonText(r) : 'No rule matched', escalated ? 'stop' : 'go'],
    [TEAM_ICONS[r.assigned_team] || 'signpost', r.assigned_team, escalated ? 'Waiting in the staff queue' : 'Routed automatically', escalated ? 'stop' : 'go'],
  ], true);
}

async function api(path, body) {
  const options = body && {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  };
  return (await fetch(path, options)).json();
}

async function refresh() {
  const { mock, tickets } = await api('/api/tickets');
  $('mock').hidden = !mock;
  const waiting = tickets.filter((t) => t.state === 'waiting');
  // Urgent tickets first, then the oldest
  waiting.sort((a, b) => (b.result.priority === 'high') - (a.result.priority === 'high') || a.id - b.id);
  $('count').textContent = waiting.length;

  const count = (state) => tickets.filter((t) => t.state === state).length;
  $('totals').replaceChildren(...[
    ['inbox', waiting.length, 'waiting', 'stop'],
    ['signpost', count('routed'), 'routed automatically', 'go'],
    ['user-check', count('done'), 'done by staff', 'go'],
  ].map(([name, number, label, state]) => {
    const node = el('div', undefined, state);
    node.append(tile(name), el('b', number), el('span', label));
    return node;
  }));

  $('waiting').replaceChildren(...waiting.map((t) => {
    const item = el('div', undefined, 'card item stop');
    const info = el('div');
    info.append(
      el('strong', `${t.result.ticket_id}: ${t.subject}`),
      el('p', t.message),
      el('p', `${t.result.assigned_team}, ${t.result.priority} priority. ${reasonText(t.result)}.`, 'why'),
    );
    const done = el('button', undefined, 'done');
    done.append(icon('check'), 'Mark as done');
    done.onclick = async () => { await api(`/api/tickets/${t.id}/done`, {}); refresh(); };
    item.append(tile(TEAM_ICONS[t.result.assigned_team] || 'user-round'), info, done);
    return item;
  }));
  if (!waiting.length) {
    const empty = el('div', undefined, 'card empty go');
    empty.append(tile('check'), 'No tickets are waiting.');
    $('waiting').append(empty);
  }

  $('handled').replaceChildren(...tickets.filter((t) => t.state !== 'waiting').map((t) => {
    const row = el('tr');
    row.append(...[t.result.ticket_id, t.subject, t.result.assigned_team,
      t.state === 'done' ? 'Done by staff' : 'Routed automatically', t.created].map((x) => el('td', x)));
    row.children[2].prepend(icon(TEAM_ICONS[t.result.assigned_team] || 'signpost'));
    return row;
  }));
}

function show(view) {
  for (const name of ['new', 'staff']) {
    $(`view-${name}`).hidden = name !== view;
    $(`tab-${name}`).toggleAttribute('aria-current', name === view);
  }
  $('headline').textContent = view === 'new' ? 'What do you need help with?' : 'Tickets that need a person';
}

$('tab-new').onclick = () => show('new');
$('tab-staff').onclick = () => { show('staff'); refresh(); };
$('examples').append(...EXAMPLES.map(([label, name, subject, message]) => {
  const button = el('button');
  button.append(icon(name), label);
  button.type = 'button';
  button.onclick = () => { $('subject').value = subject; $('message').value = message; };
  return button;
}));

$('form').onsubmit = async (event) => {
  event.preventDefault();
  $('send').disabled = true;
  $('reply').hidden = $('raw').hidden = true;
  $('trail-title').textContent = 'Ticket route';
  busy();
  try {
    showResult(await api('/api/tickets', { subject: $('subject').value, message: $('message').value }));
    await refresh();
  } catch {
    showResult({ errors: ['Cannot reach the server. Is run.py still running?'] });
  }
  $('send').disabled = false;
};

idle();
refresh();
