// Amber's page. Everything from a website is set as text, never as HTML.
'use strict';
const $ = (s) => document.querySelector(s);
const secret = $('meta[name=amber]').content;
let state = null, detail = null, shownFor = '';

const h = (tag, props = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (k in e && k !== 'list') e[k] = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kids.flat(3).filter((x) => x !== null && x !== undefined && x !== false));
  return e;
};
const plural = (n, one, many = one + 's') => `${n.toLocaleString()} ${n === 1 ? one : many}`;

async function call(path, body) {
  const r = await fetch('/api/' + path, body === undefined ? {headers: {'X-Amber': secret}} :
    {method: 'POST', headers: {'X-Amber': secret, 'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const said = await r.json();
  if (!r.ok) throw new Error(said.error || 'Something went wrong.');
  return said;
}
let quiet;
const say = (text) => { $('#say').textContent = text; clearTimeout(quiet); quiet = setTimeout(() => { $('#say').textContent = ''; }, 6000); };
// An order from a button: it waits, shows what went wrong, and then draws everything again.
const order = (path, body, after) => async (event) => {
  const b = event?.currentTarget;
  if (b) b.disabled = true;
  try {
    const got = await call(path, typeof body === 'function' ? body() : body ?? {});
    if (after) await after(got);
    await refresh(true);
  } catch (e) { say(e.message); } finally { if (b) b.disabled = false; }
};

const when = (at) => {
  const d = new Date(at.replace(' ', 'T')), day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate());
  const ago = Math.round((day(new Date()) - day(d)) / 864e5), time = d.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
  return `${ago === 0 ? 'today' : ago === 1 ? 'yesterday' : d.toLocaleDateString([], {day: 'numeric', month: 'short'})} at ${time}`;
};
const SAYS = {ok: 'Fine', repaired: 'Fine, after a repair', check: 'Asked you', failed: 'Failed'};
const ANSWERS = {approved: 'you said yes', dismissed: 'you set it aside', wrong: 'you said it was wrong'};
const taskLink = (name) => '#/task/' + encodeURIComponent(name);

function line(t) {
  if (t.status === 'running') return 'Running…';
  if (t.status === 'waiting') return 'Waiting its turn…';
  if (t.status === 'new') return 'Not run yet';
  if (t.status === 'check') return 'Needs a look';
  if (t.status === 'failed') return `Failed ${when(t.last.at)}`;
  if (t.status === 'wrong') return 'You said the last list was wrong';
  if (t.status === 'set aside') return `Set aside, ${when(t.last.at)}`;
  return `${plural(t.last.found, 'item')}, ${when(t.last.at)}`;
}

function item(i, task) {
  const safe = /^https?:/.test(i.link) ? i.link : null;
  return h('li', {},
    h('span', {}, h(safe ? 'a' : 'span', {class: 'title' + (i.fresh ? ' fresh' : ''), title: i.fresh && 'New', href: safe, target: safe && '_blank', rel: safe && 'noopener noreferrer'}, i.title)),
    i.file && h('button', {type: 'button', class: 'quiet', title: i.saved ? 'Saved on this computer' : 'Save this PDF on this computer',
      onclick: async (e) => {
        const b = e.currentTarget;
        b.disabled = true; b.textContent = 'Saving…';
        try { const got = await call('pdf', {name: task, file: i.file}); window.open(encodeURI(got.open), '_blank', 'noopener'); b.textContent = 'Open PDF'; }
        catch (x) { say(x.message); b.textContent = 'Save PDF'; }
        b.disabled = false;
      }}, i.saved ? 'Open PDF' : 'Save PDF'),
    i.detail && h('p', {class: 'detail'}, i.detail));
}

function side() {
  const at = location.hash || '#/';
  document.body.dataset.at = at === '#/' ? 'new' : 'inside';
  const total = state.tasks.reduce((n, t) => n + t.fresh.length, 0);
  $('#to-new .n').textContent = total || '';
  $('#to-new').toggleAttribute('aria-current', false);
  if (at === '#/') $('#to-new').setAttribute('aria-current', 'page');
  $('#tasks').replaceChildren(...state.tasks.map((t) => h('a', {class: 'row', href: taskLink(t.name), 'aria-current': at === taskLink(t.name) ? 'page' : null},
    h('span', {class: 't'}, t.title), h('span', {class: 'n'}, t.fresh.length || ''), h('span', {class: 's ' + t.status}, line(t)))));
  const running = state.tasks.filter((t) => t.status === 'running' || t.status === 'waiting').length;
  $('#busy').textContent = running ? `Running, ${plural(running, 'task')} to go` : '';
  $('#run-all').disabled = running > 0;
  if (!$('#daily').contains(document.activeElement)) {
    const time = h('input', {type: 'time', value: state.daily || '08:00', 'aria-label': 'Time of the daily run', onchange: () => box.checked && order('daily', {at: time.value})()});
    const box = h('input', {type: 'checkbox', checked: !!state.daily, onchange: () => order('daily', {at: box.checked ? time.value : null})()});
    $('#daily').replaceChildren(h('label', {}, box, ' Run every day at'), h('div', {class: 'line'}, time),
      h('small', {class: 'sub'}, 'While this page’s program is open. A missed run is made when you next open it.'));
  }
  const r = state.record;
  $('#record').textContent = r.runs ? `${plural(r.runs, 'run')} on ${plural(r.days, 'day')}: ${r.fine} fine, ${r.repaired} repaired, ${r.asked} asked you, ${r.failed} failed, ${r.wrong} wrong.` : '';
}

function newView() {
  const asks = state.tasks.filter((t) => t.status === 'check'), broken = state.tasks.filter((t) => t.status === 'failed');
  // Short lists first, so that two new internships are not buried under hundreds of papers.
  const some = state.tasks.filter((t) => t.fresh.length).sort((a, b) => a.fresh.length - b.fresh.length), total = some.reduce((n, t) => n + t.fresh.length, 0);
  const never = state.tasks.every((t) => !t.last);
  return [
    h('div', {class: 'head'}, h('h1', {}, total ? `${plural(total, 'new item')}` : never ? 'Nothing here yet' : 'Nothing new'),
      total > 0 && h('button', {type: 'button', class: 'plain', onclick: order('read')}, 'Mark all as read')),
    state.trouble && h('div', {class: 'notice'}, h('p', {}, state.trouble)),
    never && h('p', {}, 'Press “Run all now” to see what your tasks find. The first run lists everything, and later runs only what is new.'),
    asks.length > 0 && h('section', {class: 'ask'}, h('h2', {}, asks.length === 1 ? 'One task needs a look' : `${asks.length} tasks need a look`),
      h('ul', {}, asks.map((t) => h('li', {}, h('a', {href: taskLink(t.name)}, t.title), `: ${t.last.note}`)))),
    broken.length > 0 && h('div', {class: 'notice'}, broken.map((t) => h('p', {}, h('a', {href: taskLink(t.name)}, t.title), ` failed: ${t.last.note}`))),
    some.map((t) => {
      const list = h('ul', {class: 'items'}, t.fresh.slice(0, 15).map((i) => item(i, t.name)));
      return h('section', {class: 'group'}, h('h2', {}, h('a', {href: taskLink(t.name)}, t.title), h('span', {class: 'sub'}, ` ${t.fresh.length}`)), list,
        t.fresh.length > 15 && h('button', {type: 'button', class: 'quiet', onclick: (e) => { list.append(...t.fresh.slice(15).map((i) => item(i, t.name))); e.currentTarget.remove(); }}, `Show ${t.fresh.length - 15} more`));
    })];
}

const shots = (list) => h('div', {class: 'shots'}, list.map((p) => {
  const what = p.split('/').pop().replace(/^\d+-|\.jpg$/g, '');
  const words = {goto: 'The first page', click: 'After a click', fill: 'After typing', search: 'After searching', select: 'After choosing', broken: 'Where something was missing', stopped: 'Where it stopped', result: 'The page it read the list from'};
  return h('figure', {}, h('img', {src: '/pictures/' + p.split('/').map(encodeURIComponent).join('/'), alt: words[what] || what, loading: 'lazy'}), h('figcaption', {}, words[what] || what));
}));

function review(r) {
  return h('section', {class: 'ask'}, h('h2', {}, 'Is this right?'), h('p', {}, `Amber finished, but was not sure, because ${r.note}.`),
    r.changes.length > 0 && [h('p', {}, 'If you say yes, it will remember:'), h('ul', {}, r.changes.map((c) => h('li', {}, c)))],
    h('p', {}, r.found ? `It found ${plural(r.found, 'item')}, starting with “${r.items[0].title.slice(0, 90)}”.` : 'It found no items.'),
    h('details', {}, h('summary', {}, 'See what it saw'), shots(r.pictures), r.items.length > 0 && h('ul', {class: 'items'}, r.items.slice(0, 25).map((i) => item({...i, file: ''}, '')))),
    h('div', {class: 'actions'}, h('button', {type: 'button', onclick: order('approve', {run: r.id})}, 'Yes, that is right'),
      h('button', {type: 'button', class: 'plain', onclick: order('dismiss', {run: r.id})}, 'No, ignore this run'),
      /^https?:/.test(r.address) && h('a', {class: 'button plain', href: r.address, target: '_blank', rel: 'noopener noreferrer'}, 'Open the page')));
}

function taskView(d) {
  const last = d.runs[0];
  const list = h('ul', {class: 'items'}), LIMIT = 100;
  const draw = (words) => {
    const w = words.toLowerCase().split(/\s+/).filter(Boolean);
    const hits = d.items.filter((i) => w.every((x) => `${i.title} ${i.detail}`.toLowerCase().includes(x)));
    list.replaceChildren(...hits.slice(0, LIMIT).map((i) => item(i, d.name)));
    if (hits.length > LIMIT) list.append(h('li', {}, h('span', {class: 'sub'}, `${hits.length - LIMIT} more. Type above to find them.`)));
    if (!hits.length) list.append(h('li', {}, h('span', {class: 'sub'}, d.items.length ? 'Nothing matches.' : 'No list yet.')));
  };
  draw('');
  const keep = h('input', {value: d.keep.join(', '), placeholder: 'robotics, reinforcement learning'});
  const pages = h('input', {type: 'number', min: 1, max: 10, value: d.pages}), title = h('input', {value: d.own_title});
  const vary = Object.entries(d.inputs).map(([k, v]) => [k, h('input', {placeholder: v})]);
  return [
    h('div', {class: 'head'}, h('h1', {}, d.title), h('button', {type: 'button', class: 'plain', disabled: !!d.status, onclick: order('run', {names: [d.name]})}, d.status ? 'Running…' : 'Run now')),
    d.review && review(d.review),
    !d.review && last?.status === 'failed' && h('div', {class: 'notice'}, h('p', {}, `The last run failed ${when(last.at)}: ${last.note}.`), h('p', {class: 'sub'}, 'If this keeps happening, the site has probably changed too much. Teach the task again.'),
      d.pictures.length > 0 && h('details', {}, h('summary', {}, 'See where it stopped'), shots(d.pictures.slice(-2)))),
    d.from && h('p', {class: 'sub'}, `${plural(d.items.length, 'item')} from ${when(d.from.at)}. `,
      d.hidden > 0 && `${plural(d.hidden, 'other')} hidden, because you only want: ${d.keep.join(', ')}. `,
      h('button', {type: 'button', class: 'quiet', onclick: order('wrong', {run: d.from.id}, (g) => say(g.undone ? 'Noted. The repair it had saved was taken back.' : 'Noted. That list no longer counts.'))}, 'This list is wrong')),
    d.items.length > 8 && h('input', {class: 'filter', type: 'search', placeholder: 'Find in this list', 'aria-label': 'Find in this list', oninput: (e) => draw(e.currentTarget.value)}),
    list,
    h('div', {class: 'set'},
      h('details', {}, h('summary', {}, 'What to show'), h('div', {class: 'in'},
        h('label', {class: 'field'}, h('span', {}, 'Only items with one of these words'), keep, h('small', {}, 'Separate them with commas. Leave it empty to show everything.')),
        h('label', {class: 'field'}, h('span', {}, 'Pages of results to read'), pages),
        h('label', {class: 'field'}, h('span', {}, 'Name'), title),
        h('button', {type: 'button', onclick: order('options', () => ({name: d.name, keep: keep.value.split(','), pages: +pages.value, title: title.value}), () => say('Saved.'))}, 'Save'))),
      vary.length > 0 && h('details', {}, h('summary', {}, 'Run it for something else too'), h('div', {class: 'in'},
        h('p', {class: 'sub'}, 'The same steps with another value, every time this task runs. For example, another company on the same job board, written as it appears in the address.'),
        vary.map(([k, i]) => h('label', {class: 'field'}, h('span', {}, k.replace(/_/g, ' ')), i)),
        h('button', {type: 'button', onclick: order('also', () => ({name: d.name, values: Object.fromEntries(vary.map(([k, i]) => [k, i.value]))}), (g) => { location.hash = taskLink(g.name); })}, 'Add'))),
      h('details', {}, h('summary', {}, 'Past runs'), h('div', {class: 'in'}, h('div', {class: 'scroll'}, h('table', {}, h('tr', {}, ['When', 'Result', 'Items', 'Note'].map((x) => h('th', {}, x))),
        d.runs.map((r) => h('tr', {}, h('td', {}, when(r.at)), h('td', {}, SAYS[r.status] + (r.answer ? `, ${ANSWERS[r.answer]}` : '')), h('td', {class: 'num'}, r.found), h('td', {}, r.note))))))),
      h('details', {}, h('summary', {}, 'Steps and changes'), h('div', {class: 'in'}, h('ol', {}, d.steps.map((s) => h('li', {}, s))),
        d.history.length > 0 && h('ul', {}, d.history.map((x) => h('li', {}, `Version ${x.version}, by ${x.by}: ${x.changes.join('; ')}`))),
        d.version > 1 && h('button', {type: 'button', class: 'plain', onclick: order('undo', {name: d.name}, () => say('Back to the version before.'))}, 'Undo the last change'))),
      h('details', {}, h('summary', {}, 'Remove'), h('div', {class: 'in'}, Object.keys(d.values).length ? [h('p', {}, 'Stops running it with this value, and forgets what it found. The main task stays.'),
        h('button', {type: 'button', class: 'plain', onclick: order('drop', {name: d.name}, () => { location.hash = '#/'; })}, 'Stop watching this')] :
        [h('p', {}, 'Removes the task and everything it found.'), h('button', {type: 'button', class: 'plain', onclick: order('remove', {name: d.name}, () => { location.hash = '#/'; })}, 'Remove this task')])))];
}

const STAGES = [['doing', 'Do the task in the window that opened'], ['pointing', 'Click the title of one result there'], ['confirm', 'Check the list it found'], ['details', 'Answer a few questions here'], ['proving', 'Amber repeats it once, to be sure']];
function teachView() {
  const l = state.lesson, stop = (text) => h('button', {type: 'button', class: 'quiet', onclick: order('answer', {what: 'stop'})}, text);
  if (!l) {
    const title = h('input', {required: true, placeholder: 'Robotics internships at Acme'}), address = h('input', {required: true, placeholder: 'https://…', inputMode: 'url'});
    return [h('div', {class: 'lesson'}, h('h1', {}, 'Teach a task'),
      h('p', {}, 'A browser window opens. You do the task once, such as searching and filtering, and click one result. Amber learns the rest.'),
      h('p', {class: 'sub'}, 'It works for pages that show a list, stay on one site and need no sign-in. Amber only reads: it cannot apply, send, buy or change anything.'),
      h('label', {class: 'field'}, h('span', {}, 'Name'), title), h('label', {class: 'field'}, h('span', {}, 'Page to start on'), address),
      h('div', {}, h('button', {type: 'button', onclick: order('teach', () => ({title: title.value, address: address.value}))}, 'Open the window')))];
  }
  if (l.stage === 'saved') return [h('div', {class: 'lesson'}, h('h1', {}, l.text), h('p', {}, 'Run it now to see its first list.'),
    h('div', {class: 'line'}, h('button', {type: 'button', onclick: order('run', {names: [l.name]}, async () => { await call('answer', {what: 'stop'}); location.hash = taskLink(l.name); })}, 'Run it now'), stop('Teach another')))];
  if (l.stage === 'failed') return [h('div', {class: 'lesson'}, h('h1', {}, 'That did not work'), h('p', {class: 'now'}, l.text), h('div', {}, h('button', {type: 'button', onclick: order('answer', {what: 'stop'})}, 'Try again')))];
  const press = (what) => order('answer', {what}), here = STAGES.findIndex(([s]) => s === l.stage);
  let form = null;
  if (l.stage === 'details') {
    const vary = l.may_change.map((o) => [o, h('input', {value: o.what.startsWith('you typed') ? o.name : '', placeholder: 'always the same', 'aria-label': `Short name for ${o.what}`})]);
    const keep = h('input', {placeholder: 'intern, internship'}), pages = h('input', {type: 'number', min: 1, max: 10, value: 1});
    form = [vary.length > 0 && h('div', {class: 'field'}, h('span', {}, 'What may you want to change later?'), h('small', {}, 'Give it a short name, such as “company”. Leave the others empty.'),
      h('div', {class: 'vary'}, vary.map(([o, i]) => [h('span', {}, o.what[0].toUpperCase() + o.what.slice(1)), i]))),
    h('label', {class: 'field'}, h('span', {}, 'Show only items with one of these words'), keep, h('small', {}, 'Separate them with commas. Leave it empty to show everything.')),
    h('label', {class: 'field'}, h('span', {}, 'Pages of results to read'), pages),
    h('div', {}, h('button', {type: 'button', onclick: order('answer', () => ({what: 'details', with: {title: l.title, keep: keep.value.split(',').map((x) => x.trim()).filter(Boolean), pages: +pages.value,
      inputs: Object.fromEntries(vary.filter(([, i]) => i.value.trim()).map(([o, i]) => [i.value.trim().toLowerCase().replace(/\W+/g, '_'), o.value]))}}))}, 'Save the task'))];
  }
  return [h('div', {class: 'lesson'}, h('h1', {}, l.title), h('p', {class: 'now', role: 'status'}, l.text),
    l.stage === 'doing' && h('div', {}, h('button', {type: 'button', onclick: press('done')}, 'Done')),
    l.stage === 'confirm' && [h('ul', {class: 'items'}, (l.items || []).map((i) => item({...i, file: ''}, ''))),
      h('div', {class: 'line'}, l.count > 0 && h('button', {type: 'button', onclick: press('yes')}, 'Yes, that is the list'), h('button', {type: 'button', class: 'plain', onclick: press('again')}, 'Pick again'))],
    form, h('ol', {}, STAGES.map(([, text], n) => h('li', {class: n === here ? 'here' : ''}, text))), h('div', {}, stop('Stop teaching')))];
}

let drawn = '';
async function view(force) {
  const at = location.hash || '#/', name = at.startsWith('#/task/') ? decodeURIComponent(at.slice(7)) : '';
  if (name) {
    try { detail = await call('task?name=' + encodeURIComponent(name)); } catch (e) { say(e.message); location.hash = '#/'; return; }
  }
  if ((location.hash || '#/') !== at) return; // the person moved on while this was loading
  const now = JSON.stringify([at, name ? detail : at === '#/teach' ? state.lesson : [state.tasks, state.trouble]]);
  const moved = shownFor !== at;
  // Do not redraw under the person's hands: only when something changed, and not while they type.
  if (now === drawn || (!force && !moved && /^(INPUT|TEXTAREA)$/.test(document.activeElement?.tagName) && $('#view').contains(document.activeElement))) return;
  const open = moved ? [] : [...document.querySelectorAll('#view details[open] > summary')].map((s) => s.textContent);
  $('#view').replaceChildren(...(name ? taskView(detail) : at === '#/teach' ? teachView() : newView()).flat(3).filter((x) => x instanceof Node));
  document.querySelectorAll('#view details > summary').forEach((s) => { if (open.includes(s.textContent)) s.parentElement.open = true; });
  document.title = name ? `${detail.title} · Amber` : 'Amber';
  drawn = now; shownFor = at;
  if (moved) { scrollTo(0, 0); $('#view').focus({preventScroll: true}); }
}

async function refresh(force) {
  try { state = await call('state'); } catch (e) { if (e instanceof TypeError) say('Amber is closed. Start it again to go on.'); else say(e.message); return; }
  side();
  await view(force);
}
$('#run-all').addEventListener('click', order('run'));
addEventListener('hashchange', () => refresh(true));
(async function loop() { await refresh(); setTimeout(loop, state?.busy || state?.lesson ? 1000 : 4000); })();
