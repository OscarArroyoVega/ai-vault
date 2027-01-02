/* The data: what the person is asked to do with it and why, and the tab where they label, correct and read it.
   It uses the helpers of guide.html and plan.js, which draw with it. */
const DATA_TABS = {review: 'Check and label', examples: 'All data', add: 'Add examples', validate: 'To fix', evals: 'Score', list: '', calls: ''};
const BY = {claude: 'an LLM (Claude)', developer: 'a developer', specialist: 'a specialist'};
const SAID = {pass: 'good', fail: 'bad', unsure: 'not sure', '': 'no answer yet'};
// Who wrote an example. It never changes, whoever checks it later.
const FROM = {llm: 'LLM-generated', person: 'Written by a person', existing: 'From an earlier dataset', production: 'From a real user'};
const fromTag = source => el('span', {class: 'from ' + source}, FROM[source]);
const big = text => text[0].toUpperCase() + text.slice(1);
const sum = o => Object.values(o || {}).reduce((a, n) => a + n, 0);
const listOf = id => (data.lists || []).find(l => l.id === id);

/* ---- a part of the plan that is the person's: why, what to do, where ---- */
const TASK = {label: 'data to label', list: 'a list to check', look: 'data to look at'};
// A plan from an older version has no guides. What its parts are about still shows.
const taskOf = x => x.who !== 'you' ? '' : x.guide?.task || (x.checks.some(c => c.by === 'data') ? 'label' : x.feature ? 'look' : 'other');
const isData = x => !!TASK[taskOf(x)];
const waitOf = (id, tab) => (data.pending || []).find(w => w.id === id && w.tab === tab);
const waitTag = w => w && el('span', {class: 'betatag'}, w.claude === w.total || w.llm === w.total && !w.done ? 'LLM-generated' : 'To check');
const betaOf = x => waitOf(x.list || x.feature, x.list ? 'list' : 'review');
// What an LLM generates in a part of the plan, in the same words wherever the part is shown.
const madeBox = x => x.llm_data && el('div', {class: 'made'}, el('b', {}, 'LLM-generated data'), el('p', {}, x.llm_data.what), x.llm_data.good && el('p', {}, el('b', {}, 'A good answer: '), x.llm_data.good), el('p', {class: 'soft'}, `Every example is marked as LLM-generated, on this page and in git. ${big(x.llm_data.expert)} checks it after this run.`));
// The plan's own words about a dataset or a list: the part that is under way, or else the last one that has a guide.
function partFor(id, tab) {
  if (!building()) return null;
  const all = steps().flatMap(s => s.substeps.filter(x => isData(x) && (tab === 'list' ? x.list === id : tab === 'calls' ? taskOf(x) === 'look' : x.feature === id && taskOf(x) === 'label')).map(x => ({s, x})));
  return all.find(({s, x}) => mineNow(s) === x) || all.filter(({x}) => x.guide).pop() || null;
}
const expertOf = (id, tab) => waitOf(id, tab)?.expert || partFor(id, tab)?.x.guide?.expert || 'a specialist';
const arrowTo = () => el('i', {class: 'to', 'aria-hidden': 'true'}, icon('arrow'));
// Why this data is needed: where it comes from, what the person does, and what stands on it. Below, the first version and the final check.
function purpose(g) {
  const boxes = (kind, list) => el('div', {class: 'col ' + kind}, list.map(t => el('span', {}, t)));
  const lane = (when, who, text, kind) => el('div', {class: 'lane ' + kind}, el('b', {}, when), el('span', {}, who), arrowTo(), el('span', {}, text));
  return el('figure', {class: 'purpose', 'aria-label': `${g.from.join(', ')}, then you, then ${g.to.join(', ')}`},
    el('div', {class: 'chain'}, boxes('from', g.from), arrowTo(), boxes('mine', [{label: 'You judge each answer', list: 'You check each row', look: 'You look at it'}[g.task]]), arrowTo(), boxes('next', g.to)),
    g.expert && el('div', {class: 'lanes'}, lane('Now', 'You, or an LLM for you', 'A first version: enough to build and try everything', 'beta'), lane('Later', big(g.expert), 'The final check: only then a score says something about quality', 'final')));
}
function guideBox(x) {
  const g = x.guide;
  if (!g) return el('p', {}, x.what);
  return el('div', {class: 'guide'}, el('p', {class: 'whyit'}, g.why), TASK[g.task] && purpose(g), g.wrong && el('p', {class: 'risk'}, el('b', {}, 'If this is wrong: '), g.wrong),
    el('h4', {}, 'What to do', g.minutes && el('span', {class: 'soft'}, ` about ${g.minutes} minutes`)), el('ol', {class: 'todo'}, g.steps.map(t => el('li', {}, t))),
    g.see && [el('h4', {}, 'You should see'), el('ul', {class: 'seen'}, g.see.map(t => el('li', {}, t)))],
    g.examples && [el('h4', {}, 'For example'), el('div', {class: 'samples'}, g.examples.map(e => el('div', {}, el('p', {class: 'case'}, e.text), el('p', {}, el('b', {}, e.answer + ': '), e.because))))]);
}
const placesOf = x => (x.guide?.open || []).map(p => el('a', {class: 'button', href: p.url, target: '_blank', rel: 'noopener noreferrer'}, p.label + ' ↗'));
// The buttons that bring the person to the place where a part is done.
function wayTo(x) {
  const task = taskOf(x), out = [], way = (text, on) => x.ready ? el('button', {on}, text) : main(text, on); // once it is done, the next step matters more
  if (task === 'list' && x.list) out.push(way('Open the list', () => go({tab: 'list', id: x.list})));
  if (task === 'label' && x.feature) out.push(way(feature(x.feature) ? 'Open the answers' : 'Start here', () => toData(x.feature)));
  if (task === 'look' && data.plan.project) out.push(way('Read the recorded calls', () => go({tab: 'calls'})));
  return [...out, ...placesOf(x)];
}

/* ---- texts that are easy to read ---- */
const ROLE = {user: 'User', human: 'User', assistant: 'AI', ai: 'AI', model: 'AI', system: 'Instructions', developer: 'Instructions', tool: 'Tool'};
const isTalk = v => Array.isArray(v) && v.length > 0 && v.every(m => m && typeof m === 'object' && typeof m.role === 'string' && ('content' in m || 'text' in m));
function parsed(text) {
  if (!/^\s*[[{]/.test(text || '')) return null;
  try { const v = JSON.parse(text); return v && typeof v === 'object' ? v : null; } catch { return null; }
}
function talk(list) {
  return el('div', {class: 'talk'}, list.map(m => {
    const who = ROLE[(m.role || '').toLowerCase()] || m.role || 'Text', text = m.content ?? m.text, body = typeof text === 'object' ? pretty(text, 1) : reading(String(text ?? ''));
    return who === 'Instructions' ? el('details', {class: 'say'}, el('summary', {}, `Instructions to the model (${String(text ?? '').length.toLocaleString('en')} characters)`), body) : el('div', {class: 'say ' + ({User: 'user', AI: 'ai'}[who] || '')}, el('b', {}, who), body);
  }));
}
function pretty(v, depth = 0) {
  if (v === null || v === '') return el('span', {class: 'soft'}, '(empty)');
  if (typeof v !== 'object') return el('p', {class: 'case'}, String(v));
  if (isTalk(v)) return talk(v);
  if (depth > 5) return el('code', {}, JSON.stringify(v));
  if (Array.isArray(v)) return v.length ? el('ul', {class: 'items'}, v.map(x => el('li', {}, pretty(x, depth + 1)))) : el('span', {class: 'soft'}, '(none)');
  return el('dl', {class: 'pairs'}, Object.entries(v).map(([k, x]) => el('div', {}, el('dt', {}, k.replaceAll('_', ' ')), el('dd', {}, pretty(x, depth + 1)))));
}
// JSON becomes names and values, and a conversation becomes what each side said. Anything else stays as it is.
function reading(text) {
  const v = parsed(text), long = (text || '').length > 2500, turns = !v && /^(user|human|assistant|ai|system): /i.test(text || '') ? text.split(/\n(?=(?:user|human|assistant|ai|system): )/i).map(t => ({role: t.split(': ')[0], text: t.slice(t.indexOf(': ') + 2)})) : [];
  const body = v ? pretty(v) : turns.length > 1 ? talk(turns) : el('p', {class: 'case'}, text || '(empty)');
  return el('div', {class: long ? 'long' : '', tabindex: long && 0}, body, v && el('details', {class: 'raw'}, el('summary', {}, 'As it was recorded'), el('pre', {}, text)));
}
const factsOf = (facts, link) => (sum(Object.keys(facts || {}).map(() => 1)) > 0 || link) && el('p', {class: 'factline'}, Object.entries(facts || {}).map(([k, v]) => el('span', {}, el('span', {class: 'soft'}, big(k) + ' '), v)), link && el('a', {href: link, target: '_blank', rel: 'noopener noreferrer'}, 'Open this call in Phoenix ↗'));
// The answer beside what the model was given, because one is judged by the other.
const reader = (c, tags) => el('div', {class: 'reader'}, el('div', {class: 'card'}, tags && el('p', {}, tags), eye('Question'), el('div', {class: 'ask'}, reading(c.input)), factsOf(c.facts, c.trace)),
  el('div', {class: c.context ? 'twin' : ''}, c.context && el('div', {class: 'card given'}, eye('What the model was given'), reading(c.context)), el('div', {class: 'card', id: 'answer'}, eye('The answer'), reading(c.output))));

/* ---- who wrote it and who checked it ---- */
const levelTag = (levels, total = sum(levels)) => total > 0 && (levels.specialist === total ? el('span', {class: 'state good'}, 'Checked by a specialist') : el('span', {class: 'betatag'}, levels.developer + levels.specialist ? `${levels.developer + levels.specialist} of ${total} checked by people` : 'Not checked by a person'));
// Above everything about a dataset, as long as an LLM wrote or judged a part of it.
function originStrip(f) {
  const all = sum(f.sources), first = all > 0 && f.levels.claude === all;
  if (!all || !f.sources.llm && !f.levels.claude) return null;
  const bar = Object.keys(FROM).filter(k => f.sources[k]).map(k => el('span', {class: 'from ' + k, style: `flex:${f.sources[k]} 1 0`}, `${FROM[k]}: ${f.sources[k]}`));
  return el('section', {class: 'origin'}, el('div', {}, el('b', {}, first ? f.sources.llm === all ? 'LLM-generated first version' : 'Judged only by an LLM' : 'This dataset is growing'), el('p', {}, first ? 'No person checked it yet. Its score shows that the pipeline works, not how good the answers are.' : `People checked ${all - f.levels.claude} of ${all}, a specialist ${f.levels.specialist}. Generated and real questions have separate scores.`)),
    el('div', {class: 'mix', role: 'img', 'aria-label': Object.keys(FROM).filter(k => f.sources[k]).map(k => `${FROM[k]}: ${f.sources[k]}`).join(', ')}, bar),
    el('div', {class: 'do', style: 'margin:0'}, where.tab !== 'review' && f.levels.claude > 0 && el('button', {on: () => toData(f.id, 'review')}, 'Check them'), where.tab !== 'add' && el('button', {on: () => toData(f.id, 'add')}, 'Add real ones')));
}
function rolePick(id, tab) {
  const expert = expertOf(id, tab), pick = (k, name) => el('button', {'aria-pressed': String(data.role === k), disabled: busy, on: () => send({role: k})}, name);
  return el('div', {class: 'whois'}, el('span', {class: 'soft'}, 'Who is checking now?'), el('div', {class: 'chips', role: 'group', 'aria-label': 'Who is checking now?'}, pick('developer', 'Developer'), pick('specialist', 'Specialist' + (expert !== 'a specialist' ? `: ${expert}` : ''))));
}
// The task that stays open until the specialist did it.
function laterCard(id, tab, levels, all = sum(levels)) {
  const expert = expertOf(id, tab);
  if (!all || levels.specialist === all) return null;
  return el('div', {class: 'card later'}, eye('Open task'), h(3, `Review with ${expert}`), el('p', {}, `${levels.specialist} of ${all} checked${levels.claude ? `, and ${levels.claude === all ? 'all of it was' : levels.claude + ' were'} judged only by an LLM` : ''}. You can go on and build with it, but its score says little about quality yet.`),
    data.role === 'specialist' ? el('p', {class: 'soft'}, 'You are checking as the specialist now. Each verdict you give replaces the earlier one.') : el('details', {}, el('summary', {}, 'How the review works'), el('p', {}, `Sit down together at this page. The specialist judges each one without seeing the earlier verdict, and can correct the texts.`), el('div', {class: 'do', style: 'margin-bottom:12px'}, el('button', {disabled: busy, on: () => send({role: 'specialist'})}, 'The specialist is here, start'))));
}
// What the plan asks for here, above the work itself.
function askStrip(id, tab) {
  const at = partFor(id, tab);
  if (!at) return null;
  const now = mineNow(at.s) === at.x;
  return el('details', {class: 'askstrip' + (now ? ' you' : '')}, el('summary', {}, el('span', {}, el('b', {}, `${now ? 'Your turn: ' : ''}${at.s.number}.${at.s.substeps.indexOf(at.x) + 1} ${at.x.title}`), el('span', {class: 'soft'}, at.x.guide?.why || at.x.what)), el('span', {class: 'more'}, now ? 'Why and how' : 'Why')),
    guideBox(at.x), now && [el('div', {class: 'do'}, placesOf(at.x), el('button', {on: () => go({tab: 'plan', step: at.s.id})}, 'Back to the plan'))]);
}

/* ---- the tab ---- */
const toData = (id, tab = dataTab(id)) => go({tab, id});
// The part of the data that needs the person first: answers to judge, then faults to correct.
const dataTab = id => !feature(id)?.now && feature(id)?.report.some(r => r.level === 'error') ? 'validate' : 'review';
// Where a part of the plan is done, if that is on this tab.
const placeOf = x => taskOf(x) === 'list' && x.list ? {tab: 'list', id: x.list} : taskOf(x) === 'label' && x.feature ? {tab: dataTab(x.feature), id: x.feature} : taskOf(x) === 'look' && data.plan.project ? {tab: 'calls'} : null;
function dataView() {
  const p = data.plan, ids = [...new Set([...p.calls, ...(data.features || []).map(f => f.id)])], lists = data.lists || [], reads = !!(p.project && p.viewer), now = active();
  if (!ids.length && !lists.length && !reads) return [el('section', {class: 'dark glow'}, eye('Data'), h(1, 'No data ', dim('to look at yet')), el('p', {}, 'This is where people check, label and correct the examples, and add new ones. ' + (p.phase === 'before' ? 'The first ones are generated by an LLM, after the audit and the plan.' : ['audit', 'asking', 'planning', 'approve'].includes(p.phase) ? 'The plan generates the first ones with an LLM.' : 'The plan covers no AI call.')))];
  let at = where;
  if (where.tab === 'data' || where.tab === 'list' && !listOf(where.id) || where.tab === 'calls' && !reads) at = now && mineNow(now) && placeOf(mineNow(now)) || (ids.length ? {tab: 'review', id: ids.find(i => feature(i)?.now) || ids[0]} : lists.length ? {tab: 'list', id: lists[0].id} : {tab: 'calls'});
  else if (!['list', 'calls'].includes(where.tab) && !ids.includes(where.id)) at = {tab: where.tab, id: ids.find(i => feature(i)?.now) || ids[0]};
  Object.assign(where, at);
  const {tab, id} = at, on = (t, i) => t === 'calls' ? tab === 'calls' : t === 'list' ? tab === 'list' && id === i : !['list', 'calls'].includes(tab) && id === i;
  const set = (t, i, name, waits) => el('button', {'aria-pressed': String(on(t, i)), on: () => go({tab: t, id: i})}, name, waitTag(waitOf(i, t)), waits && ' ●');
  const chips = el('div', {class: 'chips sets', role: 'group', 'aria-label': 'Data'}, ids.map(i => set('review', i, callName(i), feature(i)?.report.some(r => r.level === 'error'))), lists.map(l => set('list', l.id, l.title, l.state === 'ready' && l.count.open + l.count.fail > 0)), reads && set('calls', '', 'Recorded calls'));
  if (tab === 'calls') return [chips, askStrip('', 'calls'), ...callsView()];
  if (tab === 'list') return [chips, askStrip(id, 'list'), rolePick(id, 'list'), ...listView(listOf(id))];
  const f = feature(id);
  if (!f) return [chips, askStrip(id, 'review'), startBox(id)];
  return [chips, askStrip(id, 'review'), originStrip(f), f.state === 'ready' && el('div', {class: 'auditbar'}, parts(f, tab), rolePick(id, 'review')), ...({review: reviewView, examples: examplesView, add: addView, validate: validateView, evals: evalsView})[tab]().flat(9)];
}
const parts = (f, tab) => el('div', {class: 'chips', role: 'group', 'aria-label': 'Part of the data'}, ['review', 'examples', 'add', 'validate', 'evals'].map(k => el('button', {'aria-pressed': String(k === tab), on: () => toData(f.id, k)}, DATA_TABS[k], k === 'validate' && f.report.some(r => r.level === 'error') && ' ●')));

// The one sentence by which every answer is judged, with an example and a proposal to begin from.
function goodField(key, set, proposal) {
  const d = drafted(key);
  return [field(key, 'good', 'What is a good answer? You will judge every answer by this.', '', set), !proposal && el('p', {class: 'soft', style: 'margin:8px 0 0'}, 'Example: “It uses only the text it was given. If that text does not answer the question, it says so. It is at most three sentences long.”'),
    proposal && el('div', {class: 'propose'}, el('b', {}, 'Proposal from the plan'), el('p', {class: 'case'}, proposal), el('button', {on: () => { d.good = proposal; save(); draw(); }}, 'Use this, then edit it'))];
}
function startBox(id) {
  const c = (data.observe?.calls || []).find(x => x.id === id), key = 'call' + id, d = drafted(key), open = ['work', 'done'].includes(data.plan.phase);
  if (!c || !open) return el('section', {class: 'dark glow'}, eye('Data'), h(1, callName(id)), el('p', {}, 'Its answers are collected when the plan reaches the step for this data.'));
  const begin = made => send({feature: id, act: 'start', good: d.good, made}), start = main('Collect real answers', () => begin(false)), invent = el('button', {on: () => begin(true)}, 'No users yet: let an LLM generate them'), set = () => { start.disabled = invent.disabled = busy || !(d.good || '').trim(); };
  const out = [el('section', {class: 'dark glow', style: 'margin-bottom:18px'}, eye('Data'), h(1, callName(id)), el('p', {}, data.plan.calls.includes(id) ? 'First you say what a good answer is. Then the answers are collected, and you judge them one by one.' : 'The plan does not need this one. You can collect and judge its answers anyway.')),
    el('section', {class: 'card asked'}, goodField(key, set, partFor(id, 'review')?.x.guide?.good), el('p', {class: 'soft', style: 'margin-top:14px'}, 'Real answers: Claude writes a small script that collects them. You see it first, and run it yourself. Generated ones: Claude invents questions, asks your software, and marks all of it as LLM-generated. That calls your model.'), el('div', {class: 'do'}, start, invent), fails())];
  set();
  return out;
}

/* ---- label: one answer at a time ---- */
const reuse = (list, use, text) => list?.length > 0 && el('div', {class: 'reuse'}, el('span', {class: 'soft'}, text), list.map(t => el('button', {on: () => use(t)}, t)));
function scriptView(f, act, chips) {
  const key = `${f.id} ${f.state} ${f.since}`, s = f.script, d = drafted(key), stuck = f.state === 'stuck', revise = el('button', {on: () => act(stuck ? 'reply' : 'revise', {note: d.note})}, 'Send it to Claude'), set = () => { revise.disabled = busy || !d.note.trim(); };
  const note = noteBox(key, stuck ? 'Your answer' : 'What did it print last? Or what should be different?', set), needed = building() && data.plan.calls.includes(f.id);
  const skip = (!needed || f.cases > 0) && el('p', {class: 'soft', style: 'margin:14px 0 0'}, needed ? 'You have answers already. ' : building() ? 'The plan does not need these answers. ' : '', el('button', {class: 'link', disabled: busy, on: () => act('drop')}, 'Skip this, I do not need it'));
  set();
  if (stuck) return [chips, el('section', {class: 'card'}, eye(f.name), h(2, 'Claude needs an answer'), el('p', {}, f.problem), note, el('div', {class: 'do'}, revise), skip, fails())];
  const step = (title, ...rest) => el('li', {}, el('b', {}, title), rest);
  return [chips, el('section', {class: 'dark glow', style: 'margin-bottom:18px'}, eye(f.name), h(1, 'Get the answers ', dim('to judge')), el('p', {}, 'A small script collects them, and you run it. ' + (f.made ? 'It asks your software invented questions and saves what it answers.' : 'It reads real answers with your own access, so Claude never holds your keys.'))),
    el('div', {class: 'work'}, el('aside', {class: 'card side'}, eye('Then'), h(3, 'Did it work?'), el('div', {class: 'do', style: 'margin-top:0'}, main('Yes, import the answers', () => act('ran'), {disabled: busy}), el('button', {id: 'failed', 'aria-expanded': String(!!d.failed), on: () => { d.failed = !d.failed; save(); draw(); }}, 'It failed, or I want a change')), fails(),
        d.failed && el('div', {style: 'margin-top:14px'}, el('p', {}, 'Nothing is lost. Paste the last lines here, Claude corrects the script, and you run it again.'), note, el('div', {class: 'do'}, revise)), skip),
      el('div', {class: 'rest', style: 'grid-row:1/3'}, el('div', {class: 'card'}, eye('Your turn'), h(2, 'Run it in a terminal'), el('ol', {class: 'todo'},
          step('Open a terminal in this folder', el('pre', {}, data.folder), copyButton('Copy the folder', data.folder)), step('Run this command', el('pre', {tabindex: 0}, s.command), copyButton('Copy the command', s.command)),
          step('Wait until it says', el('pre', {}, s.says || 'It ends without an error.')), step('Come back here', el('p', {}, 'Press “Yes, import the answers”. You then see them one by one and say good or bad.')))),
        el('div', {class: 'card'}, eye('What it does'), el('p', {}, s.about), el('p', {class: 'soft'}, f.made ? 'The answers stay on this computer, outside git.' : 'On import, emails, long numbers and secrets are masked, and the raw file is deleted. The answers stay on this computer, outside git. Those older than 30 days are deleted.'), el('details', {}, el('summary', {}, `Read the script, ${s.file}`), el('pre', {class: 'diff', tabindex: 0}, s.text)))))];
}
function reviewView() {
  const got = pickFeature('review', 'Review', 'You read its recorded answers one at a time and say if they are good. The ones you approve become the examples of an eval.');
  if (Array.isArray(got)) return got;
  const {f, chips} = got, act = (act, more = {}) => send({feature: f.id, act, ...more});
  if (f.generate) return [chips, el('section', {class: 'dark glow atwork'}, spinner('big'), eye(f.name), h(1, 'An LLM is generating examples'), el('p', {}, 'Claude invents questions, asks your software and judges the answers. Every example is marked as LLM-generated.'))];
  if (f.state === 'collecting') return [chips, el('section', {class: 'dark glow'}, eye(f.name), h(1, 'Claude is writing the script'), el('p', {}, 'It collects the answers you will judge. You see it before anything runs, and you run it yourself.'))];
  if (f.state === 'stuck' || f.state === 'script') return scriptView(f, act, chips);
  const now = f.now, total = f.cases, n = f.examples.tuning + f.examples.test, left = total - f.judged, expert = expertOf(f.id, 'review');
  const draft = data.role !== 'specialist' && (left > 0 || f.draft) && el('div', {class: 'card'}, eye('Faster'), h(3, f.draft ? 'Claude is labelling them' : 'Let an LLM label them first'), el('p', {}, f.draft ? 'You can go on with yours. What you judge yourself stays yours.' : `Claude judges what is left, ${plural(left, 'answer')}, by your description of a good answer. Each one is marked as judged by an LLM until a person checks it, and the review with ${expert} stays open.`),
    !f.draft && [el('p', {class: 'soft'}, 'This sends the texts of these answers to Anthropic.'), el('button', {disabled: busy, on: () => act('draft')}, 'Let Claude label them')]);
  const progress = el('div', {class: 'card'}, eye('Progress'), h(3, `${f.judged} of ${total} answers judged`), el('div', {class: 'meter'}, el('span', {style: `width:${total ? f.judged / total * 100 : 0}%`})),
    el('p', {}, `${plural(n, 'example')}: ${f.examples.test} to test, ${f.examples.tuning} to tune. `, f.examples.test < 20 ? 'Below about 20 test examples a score says little.' : 'Enough for a first eval.'),
    f.examples.test > 0 && f.verdicts.fail < 5 && el('p', {}, `Only ${f.verdicts.fail} of the test examples show${f.verdicts.fail === 1 ? 's' : ''} a bad answer. At least 5 are needed to see if the grader notices them.`),
    el('details', {}, el('summary', {}, 'More numbers'), f.good_rate.total > 0 && el('p', {}, `In the random sample, ${f.good_rate.passed} of ${f.good_rate.total} are good, likely ${percent(f.good_rate.low)} to ${percent(f.good_rate.high)} of all answers.`, f.good_rate.total >= 30 && ` Ten more would narrow that range by about ${Math.max(0, f.gain)} points.`),
      f.again > 0 && el('p', {}, `When an answer came back, you gave the same verdict ${f.same} of ${f.again} times.`), f.claude.total > 0 && el('p', {}, `Claude agreed with you on ${f.claude.agree} of ${f.claude.total}.`), !f.good_rate.total && el('p', {}, 'They come after the first verdicts.')),
    el('details', {}, el('summary', {}, 'Change what a good answer is'), field('good' + f.id, 'goodtext', 'What you judged before stays as it is', f.good), el('div', {class: 'do', style: 'margin-bottom:12px'}, el('button', {on: () => act('good', {note: drafted('good' + f.id).goodtext})}, 'Save'))),
    el('details', {}, el('summary', {}, 'A second opinion from Claude'), el('p', {}, 'Claude judges the answers too, and you see its verdict after giving yours. This sends their texts to Anthropic.'),
      el('div', {class: 'do', style: 'margin-bottom:12px'}, el('button', {disabled: busy || !!f.suggest, on: () => act('suggest')}, f.suggest ? 'Claude is reading them' : f.claude.ready ? 'Judge the new ones too' : 'Ask for it'))));
  const side = [draft, laterCard(f.id, 'review', f.levels), progress, f.problem && el('div', {class: 'card'}, h(3, 'Claude could not go on'), el('p', {}, f.problem))];
  if (!now) return [chips, el('section', {class: 'dark glow end', style: 'margin-bottom:18px'}, el('div', {}, eye(f.name), h(1, total || n ? 'Every answer ' : 'No answers ', dim(total || n ? 'is judged' : 'are left')), el('p', {}, n ? 'Look through all data to correct something, run the eval again, or add what real users ask.' : 'Add examples to go on.')), el('div', {class: 'do', style: 'margin:0'}, n > 0 && main('See all data', () => toData(f.id, 'examples')), el('button', {on: () => toData(f.id, 'add')}, 'Add examples'))), el('div', {class: 'facts cards'}, side)];
  const c = now.case, key = f.id + c.id + now.step + f.again + (now.before?.by || ''), d = drafted(key), own = ['llm', 'person'].includes(c.source), bare = c.answer === 'none';
  const put = (name, text) => { d[name] = text; save(); draw(); }, good = el('p', {class: 'goal'}, el('b', {}, 'Good means: '), f.good);
  const clean = el('input', {type: 'checkbox', id: 'clean'}); clean.checked = own || !!d.clean;
  const sent = () => ({input: d.input, context: d.context, output: d.output, expected: d.expected, clean: true});
  const form = (first, set) => { clean.addEventListener('change', () => { d.clean = clean.checked; save(); set(); });
    return el('div', {class: 'form'}, field(key, 'expected', 'What does a good answer to this question say?', first, set), reuse(f.goals, t => put('expected', t), 'Use again:'),
      el('details', {}, el('summary', {}, 'Correct the texts'), el('div', {class: 'form', style: 'padding-bottom:14px'}, field(key, 'input', 'Question', c.input, set), field(key, 'context', 'What the model was given', c.context, set), field(key, 'output', 'The answer', c.output, set))),
      !own && el('label', {class: 'check'}, clean, 'No name or other personal data is left. This text goes into git.')); };
  const verdicts = (pick, on) => (bare ? [['pass', 'Yes, keep it', 'P'], ['unsure', 'Not sure', 'U']] : [['pass', 'Good', 'P'], ['fail', 'Bad', 'F'], ['unsure', 'Not sure', 'U']]).map(([v, name, k]) => el('button', {id: v, class: 'verdict ' + v, 'aria-pressed': on === undefined ? null : String(on === v), disabled: busy, on: () => pick(v)}, name, el('kbd', {}, k)));
  let box;
  if (now.step === 'judge') {
    const say = v => v === 'fail' && !d.note.trim() ? $('note').focus() : act('judge', {case: c.id, verdict: v, note: d.note});
    box = el('div', {class: 'card', id: 'judge'}, eye('Your verdict'), h(3, 'Is this a good answer?'), good, noteBox(key, 'What is wrong? (only for a bad one)', () => {}), reuse(f.reasons, t => put('note', t), 'Use again:'), el('div', {class: 'do verdicts'}, verdicts(say)), fails());
  } else if (now.step === 'review') {
    const b = now.before, keep = main('Save, next one', () => act('review', {case: c.id, verdict: d.v, note: d.note, example: sent()}), {id: 'keep'}), set = () => { keep.disabled = busy || d.v === 'fail' && !d.note.trim() && b.verdict !== 'fail' || d.v !== 'unsure' && (!clean.checked || !(d.expected || '').trim() || !(d.input || '').trim()); };
    // The earlier verdict comes after the new one, so that it does not lead the person.
    const pick = v => { d.v = v; if (v === 'fail' && b.verdict === 'fail' && !d.note) d.note = b.why || ''; save(); draw(); };
    box = el('div', {class: 'card', id: 'judge'}, eye(data.role === 'specialist' ? 'The specialist’s verdict' : 'Check what an LLM labelled'), h(3, bare ? 'Is this a good example to test with?' : 'Is this a good answer?'), good, el('div', {class: 'do verdicts'}, verdicts(pick, d.v || '')),
      !d.v ? el('p', {class: 'soft', style: 'margin-top:12px'}, `${big(BY[b.by])} judged it before. You see that after choosing.`) : [el('p', {class: 'earlier ' + (bare || d.v === b.verdict ? 'same' : 'other')}, el('b', {}, bare ? `${big(BY[b.by])} added it, without an answer of your software. ` : `${big(BY[b.by])} said ${SAID[b.verdict]}. `), b.why || '', c.answer === 'llm' && ' The LLM also wrote this answer itself, to see if the grader notices it.', !bare && d.v !== b.verdict && d.v !== 'unsure' && ' Your verdict replaces it.'),
        d.v === 'unsure' ? el('p', {}, data.role === 'specialist' ? 'An example that nobody can judge is taken out of the dataset.' : `It stays as it is, and waits for ${expert}.`) : [noteBox(key, d.v === 'fail' ? 'What is wrong?' : 'A remark (optional)', set), el('div', {style: 'height:12px'}), form(b.expected, set)], el('div', {class: 'do'}, keep)], fails());
    set();
  } else {
    const said = now.label.verdict, keep = main('Save as an example, next', () => act('example', {case: c.id, example: sent()}), {id: 'keep'}), set = () => { keep.disabled = busy || !clean.checked || !(d.expected || '').trim() || !(d.input || '').trim(); };
    box = el('div', {class: 'card'}, eye(`You said: ${SAID[said]}`), now.label.note && el('p', {}, now.label.note), now.suggested && el('p', {class: 'earlier ' + (now.suggested.verdict === said ? 'same' : 'other')}, el('b', {}, `Claude said ${SAID[now.suggested.verdict]}. `), now.suggested.reason),
      h(3, 'Keep it as an example?'), el('p', {class: 'soft'}, 'The eval asks this question again later and compares the new answer with what you write here.'), form(c.expected || '', set), el('div', {class: 'do'}, keep, el('button', {disabled: busy, on: () => act('skip', {case: c.id})}, 'Do not keep it'), el('button', {disabled: busy, on: () => act('reopen', {case: c.id})}, 'Change my verdict')), fails());
    set();
  }
  const tags = [fromTag(c.source), c.source === 'production' && el('span', {class: 'tag'}, PLACE[c.pool]), c.date && el('span', {class: 'tag'}, c.date.slice(0, 10)), (c.signals || []).map(s => el('span', {class: 'tag high'}, s.replaceAll('_', ' ')))];
  return [chips, el('div', {class: 'work wideside'}, el('aside', {class: 'side stack'}, box, side), el('div', {class: 'rest', style: 'grid-row:1/3'}, reader(c, tags)))];
}

/* ---- all data: look through it and correct it ---- */
const SIDES = {all: ['Examples', () => true], test: ['Test', e => e.split === 'test'], tuning: ['Tuning', e => e.split === 'tuning'], bad: ['Bad answers', e => e.verdict === 'fail'], llm: ['LLM-generated', e => e.source === 'llm'], real: ['From real users', e => e.source === 'production'], people: ['Added by people', e => ['person', 'existing'].includes(e.source)], beta: ['Not checked by a person', e => e.checked === 'claude'], aside: ['Judged, not kept', () => false]};
let side = 'all', looked = '';
function examplesView() {
  const f = feature(where.id) || data.features[0], act = (act, more) => send({feature: f.id, act, ...more}), has = e => !looked || [e.input, e.output, e.expected, e.why, e.note].some(t => (t || '').toLowerCase().includes(looked.toLowerCase()));
  if (!f.approved.length && !f.aside.length) return [el('section', {class: 'dark glow'}, eye('All data'), h(1, 'Nothing ', dim('is judged yet')), el('p', {}, 'Label some answers first. They appear here, and you can correct each one.'), main('Label', () => toData(f.id, 'review')))];
  const wipe = key => () => { if (!error) { delete draft[key]; save(); draw(); } };
  const one = e => {
    const key = 'example' + e.id + e.checked, d = drafted(key), own = ['llm', 'person'].includes(e.source), bare = e.answer === 'none', clean = el('input', {type: 'checkbox', id: 'clean' + e.id});
    d.v ??= e.verdict; d.why ??= e.why || ''; clean.checked = own || !!d.clean;
    const keep = main('Save the correction', () => act('review', {case: e.id, verdict: bare ? 'pass' : d.v, note: d.why, example: {input: d.input, context: d.context, output: d.output, expected: d.expected, clean: true}}).then(wipe(key))), gone = el('button', {on: () => act('remove', {case: e.id, note: d.reason}).then(wipe(key))}, 'Take it out');
    const set = () => { keep.disabled = busy || !clean.checked || d.v === 'fail' && !(d.why || '').trim(); gone.disabled = busy || !(d.reason || '').trim(); };
    clean.addEventListener('change', () => { d.clean = clean.checked; save(); set(); });
    const box = el('details', {}, el('summary', {}, el('span', {class: 'row'}, el('span', {}, e.input.slice(0, 140)), el('span', {}, el('span', {class: 'tag ' + ({pass: 'pass', fail: 'high'}[e.verdict] || '')}, SAID[e.verdict]), ' ', el('span', {class: 'tag'}, e.split), ' ', fromTag(e.source), ' ', el('span', {class: 'by ' + e.checked}, {claude: 'not checked by a person', developer: 'checked by a developer', specialist: 'checked by a specialist ✓'}[e.checked])), el('span', {class: 'soft'}, 'A good answer: ' + e.expected.slice(0, 160)))),
      el('div', {class: 'form', style: 'padding-bottom:18px'}, el('p', {class: 'soft'}, e.label + '.', e.answer === 'llm' && ' The LLM also wrote the answer itself.'), reader(e), !bare && el('div', {}, el('b', {}, 'The verdict'), el('div', {class: 'chips', style: 'margin-top:6px', role: 'group', 'aria-label': 'The verdict'}, ['pass', 'fail'].map(v => el('button', {'aria-pressed': String(d.v === v), on: () => { d.v = v; save(); draw(); }}, big(SAID[v]))))),
        field(key, 'why', d.v === 'fail' ? 'What is wrong with the answer' : 'Remark (optional)', e.why, set), field(key, 'expected', 'What a good answer says', e.expected, set), el('details', {}, el('summary', {}, 'Correct the texts'), el('div', {class: 'form', style: 'padding-bottom:14px'}, field(key, 'input', 'Question', e.input, set), field(key, 'context', 'What the model was given', e.context, set), field(key, 'output', 'The answer', e.output, set))),
        !own && el('label', {class: 'check'}, clean, 'No name or other personal data is left. This text goes into git.'), e.checked === 'specialist' && data.role !== 'specialist' && el('p', {class: 'err'}, 'A specialist checked this one. If you change it, they have to check it again.'), el('div', {class: 'do', style: 'margin:0'}, keep),
        el('details', {}, el('summary', {}, 'Take it out of the dataset'), field(key, 'reason', 'Why?', '', set), el('div', {class: 'do', style: 'margin-bottom:12px'}, gone))));
    set();
    return box;
  };
  const rest = c => el('details', {}, el('summary', {}, el('span', {class: 'row'}, el('span', {}, c.input.slice(0, 140)), el('span', {}, el('span', {class: 'tag'}, SAID[c.verdict]), ' ', el('span', {class: 'by ' + c.by}, c.by)), c.note && el('span', {class: 'soft'}, c.note))), el('div', {class: 'form', style: 'padding-bottom:18px'}, reader(c), el('div', {class: 'do', style: 'margin:0'}, el('button', {disabled: busy, on: () => act('reopen', {case: c.id}).then(() => error || toData(f.id, 'review'))}, 'Judge it again'))));
  const shown = side === 'aside' ? f.aside.filter(has) : f.approved.filter(SIDES[side][1]).filter(has), find = el('input', {type: 'search', id: 'find', placeholder: 'Find a word', 'aria-label': 'Find a word'});
  find.value = looked; find.addEventListener('input', () => { looked = find.value; draw(); });
  return [el('div', {class: 'auditbar'}, el('div', {class: 'chips', role: 'group', 'aria-label': 'Which ones'}, Object.entries(SIDES).filter(([k, [, test]]) => ['all', side].includes(k) || (k === 'aside' ? f.aside.length : f.approved.some(test))).map(([k, [name, test]]) => el('button', {'aria-pressed': String(side === k), on: () => { side = k; draw(); }}, `${name} ${k === 'aside' ? f.aside.length : f.approved.filter(test).length}`))), find),
    el('section', {}, el('div', {class: 'card'}, shown.length ? shown.map(side === 'aside' ? rest : one) : el('p', {}, 'None.'), fails()), el('p', {class: 'soft', style: 'margin-top:10px'}, 'Open one to read it and correct it. Whether an example tests or tunes is drawn by lot, so that nobody can pick it.', f.removed > 0 && ` ${plural(f.removed, 'example')} taken out so far.`)), laterCard(f.id, 'review', f.levels)];
}
/* ---- add: by hand, from real users, from a dataset that exists, or generated ---- */
function addView() {
  const f = feature(where.id) || data.features[0], key = 'add' + f.id, d = drafted(key), act = (act, more) => send({feature: f.id, act, ...more}), at = f.taken?.at;
  const clean = el('input', {type: 'checkbox', id: 'addclean', on: () => { d.clean = clean.checked; save(); set(); }}); clean.checked = !!d.clean;
  const add = main('Add this example', () => act('add', {example: {input: d.input, expected: d.expected, context: d.context, output: d.output, verdict: d.v || '', why: d.why, clean: true}}).then(() => { if (!error) { draft[key] = {note: '', added: (d.added || 0) + 1}; save(); draw(); } }));
  const set = () => { const has = k => !!(d[k] || '').trim(); add.disabled = busy || !clean.checked || !has('input') || !has('expected') || has('output') && (!d.v || d.v === 'fail' && !has('why')); };
  const ask = (name, title, text, label, button, on) => { const k = `${key} ${name}`; return el('div', {class: 'card'}, fromTag(name), h(3, title), el('p', {}, text), field(k, 'note', label, ''), el('div', {class: 'do'}, el('button', {disabled: busy, on: () => on((drafted(k).note || '').trim()).then(() => { if (!error) { delete draft[k]; save(); toData(f.id, 'review'); } })}, button))); };
  const out = [el('div', {class: 'work wideside'}, el('div', {class: 'rest', style: 'grid-row:1/3'}, el('section', {class: 'card'}, fromTag('person'), h(2, 'Write one yourself'), el('p', {}, 'A case you know from your work: what somebody asks, and what a good answer does. Whether it tests or tunes is drawn by lot.'),
        d.added > 0 && el('p', {class: 'earlier same', role: 'status'}, `${plural(d.added, 'example')} added. Write the next one.`),
        el('div', {class: 'form'}, field(key, 'input', 'What does the user ask?', '', set), field(key, 'expected', 'What does a good answer say?', '', set), reuse(f.goals, t => { d.expected = t; save(); draw(); }, 'Use again:'),
          el('details', {}, el('summary', {}, 'More: what the model is given, or an answer it gave (optional)'), el('div', {class: 'form', style: 'padding-bottom:14px'}, field(key, 'context', 'What the model is given besides the question', '', set), field(key, 'output', 'An answer that your software gave', '', set),
            el('div', {}, el('b', {}, 'If you gave an answer: was it good?'), el('div', {class: 'chips', style: 'margin-top:6px', role: 'group', 'aria-label': 'Was the answer good?'}, ['pass', 'fail'].map(v => el('button', {'aria-pressed': String(d.v === v), on: () => { d.v = v; save(); draw(); }}, big(SAID[v]))))), d.v === 'fail' && field(key, 'why', 'What is wrong with it?', '', set))),
          el('label', {class: 'check'}, clean, 'No name or other personal data is in it. This text goes into git.'), el('div', {class: 'do', style: 'margin:0'}, add)), fails())),
      el('aside', {class: 'side stack'},
        ask('production', 'Bring in real user interactions', `Claude writes a script that reads your recorded answers, and you run it. Then you judge them under “Check and label”. ${at ? `Last time: ${new Date(at * 1000).toLocaleDateString('en', {day: 'numeric', month: 'long'})}.` : 'These say the most about quality.'}`, 'Which period or which cases? (optional)', 'Collect real answers', note => act('collect', {from: 'production', note})),
        f.script && !f.made && el('div', {class: 'card'}, h(3, 'Same script, newer answers'), el('div', {class: 'do'}, el('button', {disabled: busy, on: () => act('more').then(() => error || toData(f.id, 'review'))}, 'Show me the script again'))),
        ask('existing', 'Use a dataset you already have', 'Claude brings your examples into this format, and people check them here like any other.', 'Where is it?', 'Bring it in', note => act('collect', {from: 'existing', note})),
        ask('llm', 'Let an LLM generate more', 'Useful for rare cases that no user asked yet. They stay marked as LLM-generated. This calls your model.', 'What is missing? For example: questions it should refuse', 'Generate more', note => act('generate', {note}))))];
  set();
  return out;
}
function validateView() {
  const f = feature(where.id) || data.features[0], errors = f.report.filter(r => r.level === 'error').length, n = f.approved.length, unread = f.approved.filter(e => !e.clean);
  const cases = r => r.cases.map(id => f.approved.find(e => e.id === id)).filter(Boolean);
  return [el('section', {class: 'dark glow', style: 'margin-bottom:18px'}, eye('To fix'), n ? errors ? h(1, plural(errors, 'thing'), ' ', dim('to correct')) : h(1, 'This dataset ', dim('can be used')) : h(1, 'Nothing ', dim('to check yet')), el('p', {}, n ? 'Checked again after every change: missing texts, personal data, copies between the two sides, copies inside the test, size and balance. It does not check if the verdicts are right: only people can.' : 'Label some answers first.')),
    unread.length > 0 && el('section', {class: 'card', style: 'margin-bottom:18px'}, h(3, 'Read these for names and addresses'), el('p', {}, `An LLM labelled ${plural(unread.length, 'example')} from answers of real users. These texts go into git, so a person has to read them first. Correct a text under “All data”.`), unread.map(e => el('details', {}, el('summary', {}, e.input.slice(0, 120)), reader(e))), el('div', {class: 'do'}, el('button', {disabled: busy, on: () => send({feature: f.id, act: 'clean'})}, 'I read them all: no personal data is left')), fails()),
    n > 0 && el('section', {class: 'card'}, el('ul', {class: 'finds'}, f.report.map(r => el('li', {}, el('span', {class: 'level ' + r.level, role: 'img', 'aria-label': r.level === 'error' ? 'to correct' : 'good to know'}, r.level === 'error' ? '✕' : '!'), el('div', {style: 'flex:1'}, r.text + '.', cases(r).length > 0 && el('details', {style: 'border:0'}, el('summary', {}, 'Which ones'), cases(r).map(e => el('p', {class: 'case'}, `${e.split}: ${e.input.slice(0, 200)}`)))))),
        !f.report.length && el('li', {}, el('span', {class: 'level fine', 'aria-hidden': 'true'}, '✓'), 'Nothing to correct.')), errors > 0 && el('div', {class: 'do'}, el('button', {on: () => toData(f.id, 'examples')}, 'Correct them'))), laterCard(f.id, 'review', f.levels)];
}

/* ---- a list that Claude wrote, checked row by row ---- */
const RIGHT = {pass: 'Right', fail: 'Wrong', unsure: 'Not sure'};
function listView(l) {
  const role = data.role, seen = m => m && (role !== 'specialist' || m.by === 'specialist'), rows = l.rows, done = rows.filter(r => seen(r.mark)).length, wrong = rows.filter(r => seen(r.mark) && r.mark.verdict === 'fail').length, fixing = l.state === 'correcting', at = partFor(l.id, 'list'), turn = at && mineNow(at.s) === at.x;
  const mark = (r, verdict, note) => send({list: l.id, act: 'mark', row: r.id, verdict, note});
  const one = (r, i) => {
    const key = `row ${l.id} ${r.id} ${l.since}`, d = drafted(key), m = seen(r.mark) ? r.mark : null, name = k => `row-${i}-${k}`;
    const title = el('div', {class: 'rowtop'}, el('h3', {}, `${i + 1}. ${r.title}`), m && el('span', {class: 'tag ' + {pass: 'pass', fail: 'high', unsure: ''}[m.verdict]}, RIGHT[m.verdict]), m && el('span', {class: 'by ' + m.by}, m.by));
    if (m && !d.again) { title.append(...(fixing ? [] : [el('button', {class: 'link', id: name('again'), 'aria-label': `Open row ${i + 1} again`, on: () => { d.again = true; d.note = m.note || ''; save(); draw(); }}, 'Open again')])); return el('li', {class: 'card entry said'}, title, m.note && el('p', {class: 'soft'}, m.note)); }
    const say = v => { if (v === 'fail' && !(d.note || '').trim()) { d.wrong = true; save(); draw(); $(key + ' note')?.focus(); return; } const note = v === 'pass' ? '' : d.note; delete draft[key]; mark(r, v, note); };
    return el('li', {class: 'card entry'}, title, r.was && el('details', {class: 'was'}, el('summary', {}, 'Claude corrected this row. What it said before'), pretty(r.was)), el('dl', {class: 'pairs'}, Object.entries(r.show).map(([k, v]) => el('div', {}, el('dt', {}, k), el('dd', {}, reading(v))))),
      r.link && el('p', {}, el('a', {href: r.link, target: '_blank', rel: 'noopener noreferrer'}, 'Open the source ↗')), !m && r.mark && el('p', {class: 'soft'}, `${big(BY[r.mark.by])} checked it before. You see that after your own verdict.`), (d.wrong || d.again) && field(key, 'note', 'What is wrong, or what should it say?', ''),
      !fixing && el('div', {class: 'do verdicts'}, Object.entries(RIGHT).map(([v, text]) => el('button', {id: name(v), class: 'verdict ' + v, disabled: busy, on: () => say(v)}, v === 'fail' && d.wrong ? 'Save as wrong' : text))));
  };
  const own = turn ? at.x.checks.filter(c => c.by === 'you' && !green(c)) : [], all = done === rows.length;
  const panel = el('aside', {class: 'side stack'}, el('div', {class: 'card'}, eye('Progress'), h(3, `${done} of ${rows.length} checked`), el('div', {class: 'meter'}, el('span', {style: `width:${done / rows.length * 100}%`})),
      fixing ? el('p', {}, spinner(), ` Claude is correcting ${plural(wrong, 'row')}. Then you check only what changed.`) : !all ? el('p', {}, 'Answer the question for each row. You can stop and come back: every verdict is saved.')
        : wrong ? [el('p', {}, `${plural(wrong, 'row')} to correct. Claude changes the file, and you check the changed rows again.`), el('div', {class: 'do'}, main(`Send ${plural(wrong, 'correction')} to Claude`, () => send({list: l.id, act: 'correct'}), {disabled: busy}))]
        : [el('p', {}, el('b', {}, 'Every row has a verdict, and none is wrong. '), !turn && role === 'specialist' && 'Thank you.'), !own.length && building() && el('div', {class: 'do'}, el('button', {on: () => go({tab: 'plan'})}, 'Back to the plan')), own.map(c => el('div', {class: 'do'}, main('Done: ' + c.label, () => tick(at.s, `${at.x.path}/${c.id}`, c).then(() => error || go({tab: 'plan', step: at.s.id})), {disabled: busy})))], fails()),
    turn && role !== 'specialist' && (l.count.open > 0 || l.draft) && !fixing && el('div', {class: 'card'}, eye('Faster'), h(3, l.draft ? 'Claude is checking the rows' : 'Let Claude check them first'), el('p', {}, l.draft ? 'You can go on with yours.' : 'Good enough to go on with the plan. Claude also wrote this list, so its own check finds less than yours. It stays marked as not checked by a person.'), !l.draft && el('button', {disabled: busy, on: () => send({list: l.id, act: 'draft'})}, 'Let Claude check them')),
    laterCard(l.id, 'list', l.levels, rows.length));
  return [el('section', {class: 'dark glow end', style: 'margin-bottom:18px'}, el('div', {}, eye('For each row'), h(1, l.question), el('p', {class: 'soft'}, `${l.title}. The data is in `, el('code', {}, l.file), ' ', fromTag('llm'), levelTag(l.levels, rows.length)))), el('div', {class: 'work'}, panel, el('ol', {class: 'entries', style: 'grid-row:1/3'}, rows.map(one)))];
}

/* ---- the recorded calls, read from Phoenix on this computer ---- */
let recorded = null, fetching = false, shownCall = '';
async function loadCalls() {
  fetching = true;
  try { const r = await fetch('/calls', {headers: {'X-Key': KEY}}); recorded = r.ok ? await r.json() : {problem: 'The calls could not be read.', calls: []}; } catch { recorded = {problem: 'The page could not reach its own server.', calls: []}; }
  fetching = false; draw();
}
function callsView() {
  if (!recorded && !fetching) loadCalls();
  const again = el('button', {disabled: fetching, on: () => { recorded = null; draw(); }}, 'Look again'), open = el('a', {class: 'button', href: data.plan.viewer, target: '_blank', rel: 'noopener noreferrer'}, 'Open Phoenix ↗');
  const at = partFor('', 'calls'), own = at && mineNow(at.s) === at.x ? at.x.checks.filter(c => c.by === 'you' && !green(c)) : [], list = recorded?.calls || [], c = list.find(x => x.id === shownCall) || list[0], first = x => (x.input.findLast(m => m.role === 'user') || x.input.at(-1))?.text || '(no question)';
  const head = el('section', {class: 'dark glow end', style: 'margin-bottom:18px'}, el('div', {}, eye('Recorded calls'), h(1, 'What your software asked ', dim('and what the AI answered')), el('p', {}, `The newest calls of ${data.plan.project}, read from Phoenix on this computer. Claude does not see them.`)), el('div', {class: 'do', style: 'margin:0'}, again, open));
  if (!recorded) return [head, el('p', {}, spinner(), ' Reading')];
  if (!c) return [head, el('section', {class: 'card'}, h(3, recorded.problem ? 'The calls cannot be shown' : 'No call is recorded yet'), el('p', {}, recorded.problem || 'Use your software once, so that it makes an AI call, then press “Look again”.'))];
  return [head, el('div', {class: 'work callwork'}, el('aside', {class: 'side stack'}, own.map(k => el('div', {class: 'card'}, eye('Your turn'), h(3, 'Can you read it?'), at.x.guide?.see && el('ul', {class: 'seen'}, at.x.guide.see.map(t => el('li', {}, t))), el('div', {class: 'do'}, main('Yes: ' + k.label, () => tick(at.s, `${at.x.path}/${k.id}`, k).then(() => error || go({tab: 'plan', step: at.s.id})), {disabled: busy})), fails())),
      el('div', {class: 'card'}, eye(`${list.length} newest`), el('div', {class: 'callist'}, list.map(x => el('button', {'aria-pressed': String(x === c), on: () => { shownCall = x.id; draw(); }}, el('small', {}, new Date(x.at).toLocaleString('en', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false}), x.error && el('b', {class: 'err'}, ' failed')), first(x).slice(0, 90)))))),
    el('div', {class: 'rest', style: 'grid-row:1/3'}, el('div', {class: 'card'}, eye(c.name || 'AI call'), factsOf(c.facts, c.link), c.error && el('p', {class: 'err'}, 'It failed: ' + c.error), eye('What the model was given'), c.input.length ? talk(c.input.map(m => ({role: m.role || 'input', text: m.text}))) : el('p', {class: 'soft'}, 'Nothing was recorded.')),
      el('div', {class: 'card', id: 'answer'}, eye('The answer'), c.output.length ? c.output.map(m => reading(m.text)) : el('p', {class: 'soft'}, 'Nothing was recorded.'))))];
}
