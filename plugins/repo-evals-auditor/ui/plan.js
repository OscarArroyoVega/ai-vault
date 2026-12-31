/* The implementation: the plan in the left column, and the tabs Audit, Plan and Data.
   It uses the helpers and views of guide.html, which loads this file first and draws with it once a plan was started. */
const building = () => !!(data && data.plan);
const DATA_TABS = {review: 'Annotate', examples: 'Examples', validate: 'Validation', evals: 'Score'};
const PHASES = {before: 'After the audit', audit: 'Read the audit', asking: 'Your decisions', planning: 'Claude is writing it', approve: 'A draft for you', work: '', done: 'Finished'};
const PSTATE = {draft: ['Draft', ''], todo: ['Later', 'off'], ready: ['Ready to start', 'you'], replanning: ['Being changed', 'busy'], doing: ['Claude is working', 'busy'],
  undoing: ['Being undone', 'busy'], stuck: ['Question for you', 'you'], review: ['Check the result', 'you'], done: ['Done', 'good'], skipped: ['Skipped', 'off']};
const MARK = {ok: ['✓', 'passed'], failed: ['✕', 'failed'], waived: ['–', 'skipped by you'], open: ['', 'open']};
const steps = () => data.plan.steps;
const active = () => steps().find(s => !['todo', 'done', 'skipped', 'draft'].includes(s.state));
const chosen = () => steps().find(s => s.id === where.step) || active() || steps()[0];
const green = c => c.state === 'ok' || c.state === 'waived';
const onYou = p => p.who === 'you' && !p.ready;
// The part that Claude is busy with now, and since when.
const atWork = s => s && s.state === 'doing' && !mineNow(s) ? s.substeps.find(x => !x.ready) : null;
const startedAt = s => Math.max(s.since || 0, ...s.substeps.map(x => x.ready || x.note ? x.since || 0 : 0));
const tell = (plan, more = {}) => send({plan, ...more});
const plural = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`;
const callName = id => data.plan.names[id] || id;
// The part of the data that needs the person first: answers to judge, then faults to correct.
const dataTab = id => !feature(id)?.now && feature(id)?.report.some(r => r.level === 'error') ? 'validate' : 'review';
const toData = (id, tab = dataTab(id)) => go({tab, id});

/* ---- the column on the left, always there ---- */
const unfolded = new Map();
const pcheck = (c, ...more) => el('li', {class: 'pcheck ' + c.state}, el('i', {role: 'img', 'aria-label': MARK[c.state][1]}, MARK[c.state][0]), el('span', {}, c.label, c.value && el('span', {class: 'soft'}, ` (${c.value})`)), more);
function planColumn() {
  if (data.plan.phase === 'before') return auditColumn();
  const p = data.plan, all = steps().flatMap(s => s.substeps.flatMap(x => x.checks)), ok = all.filter(c => c.state === 'ok').length, now = active();
  const head = [el('div', {class: 'phead'}, eye('Plan'), all.length > 0 && el('span', {class: 'soft'}, p.phase === 'approve' ? 'draft' : `${ok} of ${plural(all.length, 'check')}`)),
    el('div', {class: 'meter', role: 'img', 'aria-label': `${ok} of ${all.length} checks are green`}, el('span', {style: `width:${all.length ? ok / all.length * 100 : 0}%`}))];
  const writing = p.phase === 'planning' || p.phase === 'asking' && !p.asked;
  if (!all.length) return [...head, el('div', {class: 'pempty' + (writing ? ' writing' : '')}, writing && el('span', {class: 'here'}, spinner(), 'Claude is working here'), el('b', {}, PHASES[p.phase]), el('p', {class: 'soft'}, 'Empty for now. Your plan is written here after you have made the decisions, and its checks turn green as the work is done.'), [1, 2, 3, 4, 5].map(() => el('i')))];
  const current = where.tab === 'plan' && (p.phase !== 'done' || where.step) && chosen();
  return [...head, el('ol', {class: 'psteps'}, steps().map(s => {
      const checks = s.substeps.flatMap(x => x.checks), good = checks.filter(green).length, open = unfolded.get(s.id) ?? (p.phase === 'approve' ? false : s === (now || current));
      const busy = s === now && PSTATE[s.state][1] === 'busy' && !mineNow(s), mine = s === now && !busy, doing = atWork(s);
      const kind = s.state === 'draft' ? 'draft' : s === now ? 'cur ' + (busy ? 'busy' : 'you') : s.state;
      return el('li', {class: kind}, el('button', {class: 'pline', 'aria-current': s === current && 'step', 'aria-expanded': String(!!open), on: () => { unfolded.set(s.id, where.tab === 'plan' && s === current ? !open : true); go({tab: 'plan', step: s.id}); }},
          el('span', {class: 'pnum'}, s.state === 'done' ? '✓' : s.number, busy && spinner()), el('span', {}, s.title, el('small', {}, s.state === 'done' || s.state === 'skipped' ? PSTATE[s.state][0] : `${good} of ${plural(checks.length, 'check')}`, busy && ' · Claude is working', mine && ' · your turn'))),
        open && el('ol', {class: 'psubs'}, s.substeps.map((x, i) => el('li', {class: 'psub' + (x === doing ? ' busy' : s === now && x === mineNow(s) ? ' you' : '')}, x === doing ? el('span', {class: 'here'}, spinner(), 'Claude is working here') : s === now && x === mineNow(s) && el('span', {class: 'here'}, 'Your turn'), el('b', {}, `${s.number}.${i + 1} ${x.title}`, x.who === 'you' && el('span', {class: 'soft'}, ' (you)')), el('ul', {class: 'pchecks'}, x.checks.map(c => pcheck(c)))))));
    })),
    p.diagram && p.phase !== 'approve' && el('div', {class: 'pfoot'}, el('button', {class: 'link', on: () => go({tab: 'plan', step: 'picture'})}, 'See the plan in your system')),
    p.viewer && p.phase !== 'approve' && el('div', {class: 'pfoot'}, el('a', {href: p.viewer, target: '_blank', rel: 'noopener noreferrer'}, 'Open Phoenix')),
    p.phase !== 'approve' && el('div', {class: 'pfoot soft'}, 'Also as a list in ', el('code', {}, '.repo-audit/plan.md'))];
}

/* ---- audit: asking for one, reading it, asking for another ---- */
// How far the audit is, in the column where the plan comes later.
function auditColumn() {
  const {state} = data, at = state.phase !== 'map' ? state.asked ? 0 : -1 : state.waiting ? 1 : data.mapped ? 2 : 0;
  return [el('div', {class: 'phead'}, eye('Audit')), el('ol', {class: 'psteps'}, [['Read the code', 'Claude draws a map of your software'], ['Check the map', 'You say if it is right'], ['Look for gaps', 'Each one is checked a second time']].map(([name, text], i) => {
      const busy = i === at && i !== 1;
      return el('li', {class: i < at ? 'done' : i === at ? 'cur ' + (busy ? 'busy' : 'you') : 'todo'}, el('div', {class: 'pline'}, el('span', {class: 'pnum'}, i < at ? '✓' : i + 1), el('span', {}, name, el('small', {}, text))),
        i === at && el('div', {class: 'psub ' + (busy ? 'busy' : 'you')}, el('span', {class: 'here', style: 'margin:0'}, busy ? [spinner(), 'Claude is working here'] : 'Your turn')));
    })), el('div', {class: 'phead', style: 'margin-top:22px'}, eye('Plan')), el('div', {class: 'pempty'}, el('b', {}, PHASES.before), el('p', {class: 'soft'}, 'Empty for now. The plan closes the gaps that the audit finds.'), [1, 2, 3].map(() => el('i')))];
}
// The audit tab while there is nothing to read yet, or while a new audit begins. Otherwise null.
function noAudit() {
  const {state} = data, key = 'audit note', facts = [['A map of your software', 'Its systems, and which one uses which. You check it before Claude goes on.'], ['A list of gaps', 'What is missing in tests, evals, data and recording, in order of priority, with the evidence in the code. A second reader tries to disprove each one.'], ['An improvement report', 'Bugs and missing safeguards, each with a suggested fix. You decide what to do with them.']];
  if (state.asked) return [el('section', {class: 'dark glow atwork'}, spinner('big'), eye('Audit'), h(1, state.asked.taken ? 'Claude is starting the audit' : 'The audit is about to start'), el('p', {}, 'First comes a map of your software. You check it here.'), el('p', {class: 'soft'}, 'If nothing happens, write "continue the audit" in Claude Code.'),
    !state.asked.taken && el('div', {class: 'do'}, el('button', {disabled: busy, on: () => send({audit: 'cancel'})}, 'Do not run it'))), fails()];
  if (state.phase === 'map') return checkMap();
  if (state.phase !== 'none') return null;
  return [el('section', {class: 'dark glow', style: 'margin-bottom:18px'}, eye('Audit'), h(1, 'No audit ', dim('yet')), el('p', {}, 'The audit reads your repository and shows what its tests, evals, data and recording miss. It also lists bugs and missing safeguards. It only reads: nothing in your code changes.')),
    el('div', {class: 'work'}, el('div', {class: 'rest', style: 'grid-row:1/3'}, el('div', {class: 'card'}, eye('What you get'), facts.map(([title, text]) => el('div', {class: 'stage'}, h(3, title), el('p', {}, text))))),
      el('aside', {class: 'card side'}, eye('Start here'), h(3, 'Run the audit'), noteBox(key, 'Only one part of it? Anything Claude should know? (optional)', () => {}), el('div', {class: 'do'}, main('Run the audit', () => send({audit: 'run', note: drafted(key).note}).then(() => { if (!error) { delete draft[key]; save(); } }), {disabled: busy})),
        el('p', {class: 'soft', style: 'margin:14px 0 0'}, 'Claude Code does the work, so it counts toward your Claude usage. A large repository takes longer.'), fails()))];
}
const canAsk = () => data.page >= 4; // a server that was started by an older version cannot start an audit
const day = at => new Date(at * 1000).toLocaleString('en', {day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false});
const auditLine = () => canAsk() && el('div', {class: 'auditline'}, data.audited > 0 && el('span', {class: 'soft'}, 'Audit of ' + day(data.audited)), el('button', {on: () => go({tab: 'again'})}, 'Run the audit again'));
function againView() {
  const p = data.plan, key = 'audit note', d = drafted(key), under = p?.phase === 'work', now = p && active();
  const start = main('Run the audit again', () => send({audit: 'run', note: d.note, drop: !!d.drop}).then(() => { if (!error) { delete draft[key]; save(); go({}); } }));
  const set = () => { start.disabled = busy || under && !d.drop; };
  const drop = el('input', {type: 'checkbox', id: 'drop', on: () => { d.drop = drop.checked; save(); set(); }}); drop.checked = !!d.drop;
  const out = [el('section', {class: 'dark glow', style: 'margin-bottom:18px'}, eye('Audit'), h(1, 'Run it ', dim('again?')), el('p', {}, 'Claude reads the whole repository again, as it is now. That is useful after larger changes.')),
    el('div', {class: 'work'}, el('div', {class: 'rest', style: 'grid-row:1/3'}, el('div', {class: 'card'}, eye('What happens to this one'), el('ul', {class: 'does'}, el('li', {}, 'The present report goes to the folder ', el('code', {}, '.repo-audit/earlier'), '. This page then shows the new audit.'), el('li', {}, 'What you called "not a problem" is remembered, with your reason.'), el('li', {}, 'Answers you judged and examples you approved stay.'),
        p && p.phase !== 'audit' && el('li', {}, under ? 'Your plan stops, and its list goes to the same folder. What it already built stays in your repository.' : p.phase === 'done' ? 'Your finished plan goes to the same folder. What it built stays.' : 'The plan you began is put aside. You make a new one after the audit.')))),
      el('aside', {class: 'card side'}, eye('Your decision'), h(3, 'A new audit'), under && [el('p', {class: 'err'}, `A plan is under way${now ? `, at step ${now.number} of ${steps().length}: ${now.title}` : ''}.`), el('label', {class: 'check', style: 'margin-bottom:14px'}, drop, 'Put this plan aside')],
        noteBox(key, 'Only one part of it? Anything Claude should know? (optional)', () => {}), el('div', {class: 'do'}, start, el('button', {on: () => go({})}, 'Keep the present audit')), fails()))];
  set();
  return out;
}

/* ---- the report as a document ---- */
// Only what report.md uses: titles, paragraphs, lists, tables, bold and code. Everything is set as text, never as HTML.
const words = text => text.split(/(`` .+? ``|`[^`]+`|\*\*.+?\*\*)/g).map((t, i) => i % 2 ? t.startsWith('**') ? el('b', {}, t.slice(2, -2)) : el('code', {}, t.replace(/^`+ ?| ?`+$/g, '')) : t.replaceAll('\\|', '|'));
function documentOf(text) {
  const out = [], rows = text.split('\n'), cells = r => r.slice(1, -1).split(/(?<!\\)\|/).map(c => c.trim());
  for (let i = 0; i < rows.length; i++) {
    const r = rows[i], title = r.match(/^(#{1,4}) (.+)/);
    if (!r.trim()) continue;
    if (r.startsWith('```')) { const from = i + 1; while (++i < rows.length && !rows[i].startsWith('```')); out.push(r.startsWith('```mermaid') ? el('div', {class: 'dark'}, diagram(null, () => {})) : el('pre', {}, rows.slice(from, i).join('\n'))); }
    else if (title) { const f = title[1].length === 3 && problems().find(x => title[2] === `${x.number}. ${x.title}`); out.push(el('h' + title[1].length, {}, f ? el('button', {class: 'link', on: () => go({id: f.id})}, title[2]) : words(title[2]))); }
    else if (r.startsWith('|')) { const from = i; while (rows[i + 1]?.startsWith('|')) i++; const [head, , ...body] = rows.slice(from, i + 1).map(cells), row = (tag, list) => el('tr', {}, list.map(c => el(tag, {}, words(c)))); out.push(el('div', {class: 'scroll'}, el('table', {}, el('thead', {}, row('th', head)), el('tbody', {}, body.map(b => row('td', b)))))); }
    else if (r.startsWith('- ')) { const from = i; while (rows[i + 1]?.startsWith('- ')) i++; out.push(el('ul', {}, rows.slice(from, i + 1).map(x => el('li', {}, words(x.slice(2)))))); }
    else out.push(el('p', {}, words(r)));
  }
  return out;
}
const reportView = () => [el('section', {class: 'card doc'}, el('div', {class: 'docbar'}, el('p', {class: 'soft'}, 'Also as a file: ', el('code', {}, '.repo-audit/report.md')), copyButton('Copy the report', data.report)), documentOf(data.report))];

/* ---- audit: what was found, and the way into the plan ---- */
function planStrip() {
  const p = data.plan, now = active();
  const [title, text, label] = {audit: ['Read the audit, then plan the work', 'Together we choose what the plan covers, and turn it into steps.', 'Start the plan'], asking: ['Your decisions are next', 'A few short questions, one at a time.', 'Go to the questions'],
    planning: ['Claude is writing the plan', 'You approve it before anything changes.', 'Go to the plan'], approve: ['The plan is ready for you', 'Read it, change it or approve it.', 'Read the plan'],
    done: ['The plan is finished', 'Everything it added is in your repository.', 'See the summary']}[p.phase] || [now ? `Step ${now.number}: ${now.title}` : 'The plan', now ? mineNow(now) ? 'Your turn: ' + mineNow(now).title : PSTATE[now.state][0] : '', 'Go to the plan'];
  return el('div', {class: 'strip'}, el('div', {}, el('h3', {}, title), el('p', {class: 'soft'}, text)), main(label, () => go({tab: 'plan'})));
}
const auditChips = () => el('div', {class: 'auditbar'}, el('div', {class: 'chips', role: 'group', 'aria-label': 'Part of the audit'}, [['', 'What was found'], ...(data.report ? [['report', 'The report']] : []), ['observe', 'What is recorded'], ['improve', `Improvement report (${Object.keys(data.improve?.each || {}).length})`]].map(([k, name]) => el('button', {'aria-pressed': String((where.tab || '') === k), on: () => go(k ? {tab: k} : {})}, name))), auditLine());
// Beside one thing the audit found: where it goes from here. The person can only say that it is wrong.
function foundPanel(f) {
  const it = item(f), key = 'aside ' + f.id, say = (act, note) => send({finding: f.id, act, seen: it.state, note}), no = el('button', {on: () => say('no', drafted(key).note)}, 'Not a problem');
  const set = () => { no.disabled = busy || !drafted(key).note.trim(); }, p = data.plan, early = !p || p.phase === 'audit';
  const at = p ? steps().flatMap(s => s.substeps.filter(x => (x.findings || []).includes(f.id)).map(x => [s, x])) : [], where = at.map(([s, x]) => el('p', {}, el('button', {class: 'link', on: () => go({tab: 'plan', step: s.id})}, `Step ${s.number}, ${x.title}`)));
  const run = el('code', {}, '/repo-evals-auditor:implement');
  const body = it.state === 'no' ? [h(3, 'You said this is not a problem'), el('p', {}, it.note), el('div', {class: 'do'}, el('button', {disabled: busy, on: () => say('back', '')}, 'It is a problem after all'))]
    : f.app ? [h(3, {planned: 'A test will show it', shown: 'A test shows it'}[it.state] || 'It is in the improvement report'), where, el('p', {}, it.state === 'shown' ? 'The test is marked as expected to fail. After your fix, remove that mark: the test has to pass without it.' : 'Neither the audit nor the plan changes what your software does. Fix it when you want, or give this entry to Claude Code.'),
        el('div', {class: 'do'}, copyButton('Copy this entry', data.improve?.each[f.id]), el('button', {on: () => go({tab: 'improve'})}, 'Open the report'))]
    : at.length ? [h(3, it.state === 'solved' ? 'Closed by your plan' : 'Your plan closes this gap'), where]
    : [h(3, it.state === 'later' ? 'Left for later' : early ? 'Your plan can close this gap' : 'Not in the plan'), it.note && el('p', {}, it.note),
        !p ? el('p', {}, 'The audit changes nothing. To close the gaps with a guided plan, run ', run, ' in Claude Code.') : early && [el('p', {}, 'You choose on the Plan tab which gaps the plan closes.'), el('div', {class: 'do'}, main('Go to the plan', () => go({tab: 'plan'})))]];
  const out = el('aside', {class: 'card side', id: 'panel'}, eye(f.app ? 'The software itself' : 'Tests and evals'), body,
    ['open', 'later'].includes(it.state) && (early || f.app) && [el('hr', {style: 'border:0;border-top:1px solid var(--line);margin:18px 0'}), noteBox(key, 'Is it wrong? Say why.', set), el('div', {class: 'do'}, no)], fails());
  set();
  return out;
}

/* ---- the improvement report: what was found in the software itself ---- */
function copyButton(text, what) {
  const b = el('button', {on: async () => { try { await navigator.clipboard.writeText(what); b.textContent = 'Copied'; } catch { b.textContent = 'Copying did not work'; } setTimeout(() => { b.textContent = text; }, 2000); }}, text);
  return b;
}
const KINDS = [['Bugs', f => f.area === 'bug'], ['Missing safeguards', f => f.area === 'guardrail'], ['Other things found', f => f.area !== 'bug' && f.area !== 'guardrail']];
function improveView() {
  const mine = problems().filter(f => data.improve?.each[f.id]), when = f => f.found ? `Found ${f.found}` : 'Found by the audit';
  return [el('section', {class: 'dark glow', style: 'margin-bottom:18px'}, eye('Improvement report'), mine.length ? h(1, `${plural(mine.length, 'thing')} `, dim('to improve in the software itself')) : h(1, 'Nothing found ', dim('in the software itself')),
      el('p', {}, 'Bugs, missing safeguards and other things seen by the audit and while working on the plan. Nothing here was changed: the list is yours to use.'), el('p', {class: 'soft'}, 'Also as a file: ', el('code', {}, '.repo-audit/improve.md')), mine.length > 0 && el('div', {class: 'do'}, copyButton('Copy the whole report', data.improve.text))),
    KINDS.map(([title, of]) => { const list = mine.filter(of); return list.length > 0 && el('section', {}, h(2, title), list.map(f => el('div', {class: 'card better'}, el('header', {}, num(f), el('div', {}, h(3, f.title), el('p', {class: 'soft'}, `${LEVEL[f.severity][0]} priority. ${when(f)}.`)), item(f).state === 'shown' && label(f)),
      el('p', {}, f.why), el('p', {}, el('b', {}, 'Suggested fix: '), f.action), el('p', {class: 'soft'}, f.evidence.map(e => el('div', {}, el('code', {}, `${e.file}:${e.line}`)))),
      el('div', {class: 'do'}, copyButton('Copy this entry', data.improve.each[f.id]), el('button', {on: () => go({id: f.id})}, 'See the evidence'))))); })];
}

/* ---- plan: choose, decide, approve, then step by step ---- */
const waiting = (title, text, ...rest) => [el('section', {class: 'dark glow atwork'}, spinner('big'), eye('Plan'), h(1, title), el('p', {}, text), rest), fails()];
function scopeView() {
  const d = draft.scope ||= {}, free = problems().filter(f => ['open', 'later'].includes(item(f).state)), calls = Object.entries(data.plan.names), key = 'scope note';
  const gaps = free.filter(f => !f.app), app = free.filter(f => f.app);
  d.findings ||= data.plan.scope.length ? data.plan.scope : free.filter(f => item(f).state === 'open' && f.severity !== 'low' && !f.found).map(f => f.id);
  d.calls ||= data.plan.calls.length ? data.plan.calls : calls.slice(0, 1).map(([id]) => id);
  const box = (list, id, ...text) => { const c = el('input', {type: 'checkbox', on: () => { d[list] = c.checked ? [...d[list], id] : d[list].filter(x => x !== id); save(); set(); }}); c.checked = d[list].includes(id); return el('label', {class: 'choose'}, c, el('span', {}, text)); };
  const next = main('Continue to the questions', () => tell('begin', {scope: free.map(f => f.id).filter(id => d.findings.includes(id)), calls: calls.map(([id]) => id).filter(id => d.calls.includes(id)), note: drafted(key).note}));
  const count = el('p', {class: 'soft'}), set = () => { const n = gaps.filter(f => d.findings.includes(f.id)).length, k = app.filter(f => d.findings.includes(f.id)).length, m = d.calls.length; next.disabled = busy || !(n + k + m); count.textContent = `${plural(n, 'gap')} to close, ${plural(k, 'problem')} to show with a test, ${plural(m, 'AI call')}.`; };
  const other = problems().length - free.length;
  const out = [el('section', {class: 'dark glow', style: 'margin-bottom:18px'}, eye('First, the scope'), h(1, 'What should ', dim('this plan cover?')), el('p', {}, 'The plan adds tracing, tests, datasets and evals. It does not change what your software does. After this come a few questions, then Claude writes the plan, and you approve it before anything is installed or edited.')),
    el('div', {class: 'work'}, el('div', {class: 'rest', style: 'grid-row:1/3'},
        el('div', {class: 'card'}, eye('Tests, evals and data'), h(3, 'Which gaps to close'), gaps.map(f => box('findings', f.id, el('span', {class: 'tag ' + f.severity}, LEVEL[f.severity][0]), f.title, el('span', {class: 'soft'}, f.fix || AREAS[f.area][0]))), !gaps.length && el('p', {}, 'No open gap is left.'), other > 0 && el('p', {class: 'soft', style: 'margin-top:12px'}, `${plural(other, 'problem')} already solved, under way or set aside.`)),
        app.length > 0 && el('div', {class: 'card'}, eye('The software itself'), h(3, 'Which problems to show with a test'), el('p', {}, 'These stay in the improvement report, and the plan does not fix them. For each one you tick, it adds a test that shows the problem and is marked as expected to fail. When you fix it later, that test proves it.'), app.map(f => box('findings', f.id, el('span', {class: 'tag ' + f.severity}, LEVEL[f.severity][0]), f.title))),
        calls.length > 0 && el('div', {class: 'card'}, eye('AI calls'), h(3, 'Which ones get tracing, a dataset and an eval'), el('p', {}, 'Start with the one whose mistakes hurt most. One done well teaches you how to do the others.'), calls.map(([id, name]) => box('calls', id, name, el('span', {class: 'soft'}, (data.observe?.calls || []).find(c => c.id === id)?.file || ''))))),
      el('aside', {class: 'card side'}, eye('Your scope'), count, noteBox(key, 'Anything Claude should know? (optional)', () => {}), el('div', {class: 'do'}, next), fails()))];
  set();
  return out;
}
function askView() {
  const p = data.plan, list = p.questions;
  if (!p.asked) return waiting('Claude is preparing ', 'It reads how your project runs, so that it only asks what the code cannot answer.');
  const d = draft['ask' + p.since] ||= {at: Math.max(0, list.findIndex(q => !p.answers[q.id])), answers: {...p.answers}}, at = Math.min(d.at, list.length);
  const done = q => d.answers[q.id] && (d.answers[q.id].option || (d.answers[q.id].note || '').trim()), move = n => { d.at = n; save(); draw(); scrollTo(0, 0); };
  const dots = el('div', {class: 'dots', 'aria-hidden': 'true'}, list.map((q, i) => el('i', {class: i <= at ? 'on' : ''})));
  if (at === list.length) return [el('section', {class: 'dark glow', style: 'margin-bottom:18px'}, dots, eye('Your decisions'), h(1, 'Is this ', dim('what you want?')), el('p', {}, 'Claude writes the plan from these. You read and approve the plan before anything changes.')),
    el('section', {class: 'card asked'}, list.map((q, i) => el('div', {class: 'choose', style: 'cursor:default'}, el('span', {style: 'flex:1'}, el('span', {class: 'soft'}, q.question), el('b', {}, d.answers[q.id]?.option || ''), ' ', d.answers[q.id]?.note || ''), el('button', {class: 'link', on: () => move(i)}, 'Change'))),
      Object.entries(p.skipped).map(([k, why]) => el('p', {class: 'soft', style: 'margin-top:12px'}, `Not asked (${k}): ${why}`)),
      el('div', {class: 'do'}, main('Write the plan', () => tell('answers', {answers: d.answers}), {disabled: busy || !list.every(done)}), el('button', {on: () => tell('scope')}, 'Change the scope')), fails())];
  const q = list[at], a = d.answers[q.id] ||= {option: q.given || '', note: ''};
  const next = main(at === list.length - 1 ? 'See all decisions' : 'Next', () => move(at + 1)), set = () => { next.disabled = !done(q); };
  const note = el('textarea', {id: 'note', on: e => { a.note = e.target.value; save(); set(); }}); note.value = a.note || '';
  set();
  return [el('section', {class: 'dark glow', style: 'margin-bottom:18px'}, dots, eye(`Question ${at + 1} of ${list.length}`), h(1, q.question), el('p', {}, q.why)),
    el('section', {class: 'card asked'}, el('div', {class: 'pick', role: 'group', 'aria-label': 'Options'}, q.options.map((o, i) => el('button', {'aria-pressed': String(a.option === o.label), on: () => { a.option = a.option === o.label ? '' : o.label; save(); draw(); }}, el('b', {}, o.label + (i === q.recommended ? ' (recommended)' : '')), o.effect))),
      el('label', {for: 'note'}, 'Something else, or a remark'), note, el('div', {class: 'do'}, next, at > 0 && el('button', {on: () => move(at - 1)}, 'Back')), fails())];
}
const does = (title, list, code) => list.length > 0 && [el('b', {}, title), el('ul', {class: 'does', style: 'margin:4px 0 14px'}, list.map(x => el('li', {}, code ? el('code', {}, x) : x)))];
const all = (s, key) => [...new Set(s.substeps.flatMap(x => x[key] || []))];
const titles = x => (x.findings || []).map(problem).filter(Boolean);
const listed = (text, list) => list.length > 0 && el('p', {class: 'soft'}, text, list.map((f, i) => [i > 0 && ', ', el('button', {class: 'link', on: () => go({id: f.id})}, f.title)]));
const solves = x => [listed('Closes ', titles(x).filter(f => !f.app)), listed('Shows with a test, without fixing it: ', titles(x).filter(f => f.app))];
// The only files of the software that a substep may touch, each with the reason why the software still does the same.
const touches = x => Object.keys(x.app || {}).length > 0 && el('div', {class: 'touch'}, el('b', {}, 'Touches files of your software'), Object.entries(x.app).map(([f, why]) => el('p', {}, el('code', {}, f), ' ', why)));
function draftView() {
  const p = data.plan, key = 'plan' + p.since, revise = el('button', {on: () => tell('revise', {note: drafted(key).note})}, 'Ask for changes'), set = () => { revise.disabled = busy || !drafted(key).note.trim(); };
  const left = Object.entries(p.left_out), installs = steps().flatMap(s => all(s, 'installs')), touched = [...new Set(steps().flatMap(s => s.substeps.flatMap(x => Object.keys(x.app || {}))))];
  const out = [el('section', {class: 'dark glow', style: 'margin-bottom:18px'}, eye('A draft'), h(1, `${plural(steps().length, 'step')} `, dim('to approve')), el('p', {}, p.summary)),
    planPicture(),
    el('div', {class: 'work'}, el('aside', {class: 'card side'}, eye('Your approval'), h(3, 'Is this the right plan?'), el('p', {}, 'Approving starts nothing yet. Each step asks again before it begins, and shows its result before the next one.'), p.app_checked ? el('p', {}, touched.length ? `It does not change what your software does. It touches ${plural(touched.length, 'file')} of it, and says why in the steps marked “touches your software”.` : 'It changes no file of your software.') : el('div', {class: 'touch'}, el('b', {}, 'This draft is from an older version'), el('p', {}, 'It may change what your software does. Ask for changes below, so that Claude writes it again.')),
        does('It would install', installs, true), noteBox(key, 'Want something different? Say what.', set), el('div', {class: 'do'}, main('Approve the plan', () => tell('approve'), {disabled: busy || !p.app_checked}), revise, el('button', {on: () => tell('rethink')}, 'Change my decisions')), fails()),
      el('div', {class: 'rest', style: 'grid-row:1/3'}, steps().map(s => el('div', {class: 'card', id: 'step-' + s.id, style: 'scroll-margin-top:130px'}, eye(`Step ${s.number}`), h(2, s.title), el('p', {}, s.goal), stepPicture(s, true), s.substeps.map((x, i) => el('details', {}, el('summary', {}, `${s.number}.${i + 1} ${x.title}`, x.who === 'you' && el('span', {class: 'tag'}, 'you'), Object.keys(x.app || {}).length > 0 && el('span', {class: 'tag medium'}, 'touches your software')), el('p', {}, x.what), solves(x), touches(x), does('Files', x.files || [], true), does('Installs', x.installs || [], true), does('Commands', x.commands || [], true), does('Checks', x.checks.map(c => c.label)))))),
        left.length > 0 && el('div', {class: 'card'}, eye('Left out'), left.map(([k, why]) => el('p', {}, el('b', {}, (problem(k)?.title || callName(k)) + ': '), why)))))];
  set();
  return out;
}
const tick = (s, path, c) => tell('tick', {step: s.id, check: path, ticked: c.state !== 'ok'});
// The person's own substep whose turn it is, if any.
const mineNow = s => s.state === 'doing' && s.substeps.find((x, i) => onYou(x) && s.substeps.slice(0, i).every(y => y.ready));
function subBox(s, x, i) {
  const live = ['doing', 'review', 'stuck'].includes(s.state), key = `sub ${x.path} ${x.since || 0}`, d = drafted(key), turn = live && onYou(x) && s.substeps.slice(0, i).every(y => y.ready);
  const line = c => { const path = `${x.path}/${c.id}`;
    return [pcheck(c, live && c.by === 'you' && el('button', {disabled: busy, on: () => tick(s, path, c)}, c.state === 'ok' ? 'Untick' : 'Yes, tick it'), live && !green(c) && el('button', {on: () => { d.skip = d.skip === c.id ? '' : c.id; save(); draw(); }}, 'Skip')),
      live && d.skip === c.id && !green(c) && el('li', {style: 'margin:8px 0 0 28px'}, field(key, 'reason', 'Why is this check skipped?', ''), el('div', {class: 'do'}, el('button', {disabled: busy, on: () => { if ((d.reason || '').trim()) tell('waive', {step: s.id, check: path, note: d.reason}); }}, 'Skip this check'))),
      c.runs?.length > 0 && el('li', {}, el('details', {class: 'runs'}, el('summary', {}, `What was run for: ${c.label}`), c.runs.map(r => [el('p', {}, el('span', {class: 'tag ' + (!r.code === !r.should_fail ? 'pass' : 'high')}, r.code ? r.should_fail ? 'Failed, as it should' : 'Failed' : r.should_fail ? 'Passed, but should have failed' : 'Passed'), el('code', {}, r.command)), el('pre', {class: 'diff', tabindex: 0}, r.output || '(no output)')])))]; };
  const redo = s.state === 'review' && x.who === 'claude', ask = redo && el('button', {on: () => tell('redo', {step: s.id, substep: x.id, seen: 'review', note: d.note})}, 'Ask for changes'), set = () => { if (ask) ask.disabled = busy || !d.note.trim(); };
  set();
  return el('div', {class: 'card sub' + (x === atWork(s) ? ' live' : s.state === 'doing' && !x.ready && !turn ? ' wait' : ''), id: 'sub-' + x.id}, el('header', {}, el('div', {}, eye(`${s.number}.${i + 1}${x.who === 'you' ? ', your part' : ''}`), h(3, x.title)), live && el('span', {class: 'state ' + (x.ready ? 'good' : turn ? 'you' : x === atWork(s) ? 'busy' : 'off')}, x.ready ? x.who === 'you' ? 'Done' : 'Built' : turn ? 'Your turn' : x === atWork(s) ? 'Claude is working here' : 'Waiting')),
    el('p', {}, x.summary || x.what), solves(x), touches(x), x.change?.unplanned.length > 0 && el('p', {class: 'err'}, 'Also changed, though not in the plan: ' + x.change.unplanned.join(', ')),
    x.feature && live && x.who === 'you' && el('div', {class: 'do', style: 'margin-bottom:12px'}, main(`Open the data of ${callName(x.feature)}`, () => toData(x.feature))),
    el('ul', {class: 'pchecks'}, x.checks.map(line)),
    x.change && el('details', {style: 'margin-top:14px'}, el('summary', {}, 'What changed'), el('p', {class: 'soft'}, 'From git, commit ', el('code', {}, x.change.commit.slice(0, 10))), el('pre', {class: 'diff', tabindex: 0}, diffLines(x.change.diff)), x.change.cut && el('p', {}, 'The rest is too long to show. See it with git show.')),
    redo && el('details', {style: x.change ? '' : 'margin-top:14px'}, el('summary', {}, 'Something wrong with it?'), field(key, 'note', 'Say what should be different', '', set), el('div', {class: 'do', style: 'margin-bottom:12px'}, ask)));
}
const noteFor = (key, name, text, label, act, then) => { const b = el('button', {on: () => act(drafted(key)[name])}, label), set = () => { b.disabled = busy || !(drafted(key)[name] || '').trim(); }; const box = field(key, name, text, '', set); set(); return el('details', {}, el('summary', {}, then), box, el('div', {class: 'do', style: 'margin-bottom:12px'}, b)); };
function stepPanel(s) {
  const key = `step ${s.id} ${s.state} ${s.since}`, act = (a, more = {}) => tell(a, {step: s.id, seen: s.state, ...more}), next = steps()[s.number], last = !steps().slice(s.number).some(x => ['todo', 'ready'].includes(x.state));
  const panel = (title, ...body) => el('aside', {class: 'card side', id: 'panel'}, eye(`Step ${s.number} of ${steps().length}`), h(3, title), body, fails());
  const undo = noteFor(key, 'undo', 'Why? (Claude reverts the commits and removes what was installed)', 'Undo this step', note => act('undo', {note}), 'Undo this step');
  if (s.state === 'ready') return panel('Start this step?', does('Installs', all(s, 'installs'), true), does('Runs', all(s, 'commands'), true), all(s, 'files').length > 0 ? el('details', {class: 'cut'}, el('summary', {}, `Changes ${plural(all(s, 'files').length, 'file')}`), el('ul', {class: 'does'}, all(s, 'files').map(x => el('li', {}, el('code', {}, x))))) : !all(s, 'installs').length && el('p', {}, 'It installs nothing and changes no file.'),
    noteBox(key, 'A note for Claude (optional)', () => {}), el('div', {class: 'do', style: 'margin-bottom:16px'}, main(`Start: ${s.title}`, () => act('start', {note: drafted(key).note}), {disabled: busy})),
    noteFor(key, 'change', 'What should be different?', 'Have it changed', note => act('change', {note}), 'Change this step first'), noteFor(key, 'skip', 'Why is it not needed now?', 'Skip this step', note => act('skip', {note}), 'Skip this step'));
  if (s.state === 'stuck') { const from = s.question ? s : s.substeps.find(x => x.question), set = () => { b.disabled = busy || !drafted(key).note.trim(); }, b = main('Send the answer', () => act('reply', {note: drafted(key).note})), box = noteBox(key, 'Your answer', set); set(); return panel('Claude needs an answer', el('p', {}, from.question), box, el('div', {class: 'do'}, b)); }
  if (s.state === 'review') { const open = s.substeps.flatMap(x => x.checks).filter(c => !green(c));
    return panel(open.length ? `${plural(open.length, 'check')} still open` : 'Every check is green', open.length ? el('ul', {class: 'pchecks', style: 'margin-bottom:14px'}, open.map(c => pcheck(c))) : el('p', {}, 'Look at what changed, then go on.'),
      el('div', {class: 'do', style: 'margin-bottom:16px'}, main(last ? 'Keep it and finish' : `Keep it, go on to step ${s.number + 1}`, () => tell('keep', {step: s.id, seen: s.state}).then(() => error || go({tab: 'plan'})), {disabled: busy || open.length > 0})), !last && next && el('p', {class: 'soft'}, `Next: ${next.title}. It asks before it starts.`), undo); }
  if (s.state === 'done') return panel('This step is done', el('p', {}, 'Its commits are on their own branch. Nothing was pushed.'), !steps().slice(s.number).some(x => !['todo', 'ready', 'skipped'].includes(x.state)) && undo);
  if (s.state === 'skipped') return panel('You skipped this step', el('p', {}, s.note), el('div', {class: 'do'}, el('button', {disabled: busy, on: () => act('reopen')}, 'Do it after all')));
  if (s.state === 'todo') return panel('Not yet', el('p', {}, active() ? `First comes step ${active().number}, ${active().title}.` : ''), active() && el('div', {class: 'do'}, el('button', {on: () => go({tab: 'plan', step: active().id})}, `Go to step ${active().number}`)));
  const mine = mineNow(s);
  if (mine) return panel(mine.title, el('p', {}, mine.what), mine.feature && el('div', {class: 'do'}, main('Open its data', () => toData(mine.feature))),
    mine.checks.filter(c => c.by === 'you' && !green(c)).map(c => el('div', {class: 'do'}, main(c.label, () => tick(s, `${mine.path}/${c.id}`, c), {disabled: busy}))), el('p', {class: 'soft', style: 'margin-top:12px'}, 'Claude goes on by itself once the checks of this part are green.'));
  return panel(PSTATE[s.state][0], el('div', {class: 'live-now'}, spinner('big'), el('div', {}, el('b', {}, atWork(s)?.title || s.title), el('p', {class: 'soft'}, data.state.message || 'The checks turn green one by one.'))), el('p', {}, 'You have nothing to do now. This page says so when it is your turn.'), s.note && el('p', {}, el('b', {}, 'You said: '), s.note), el('p', {class: 'soft'}, 'If nothing moves for a long time, write "continue the plan" in Claude Code.'));
}
function stepView(ask) {
  const s = chosen(), at = steps().indexOf(s), working = PSTATE[s.state][1] === 'busy' && !mineNow(s), move = n => steps()[at + n], [text, kind] = mineNow(s) ? ['Your turn', 'you'] : PSTATE[s.state];
  return [ask && planPicture(), el('div', {class: 'crumb'}, el('span', {class: 'soft'}, `Step ${s.number} of ${steps().length}`), el('div', {}, move(-1) && el('button', {on: () => go({tab: 'plan', step: move(-1).id})}, `← ${move(-1).title}`), move(1) && el('button', {on: () => go({tab: 'plan', step: move(1).id})}, `${move(1).title} →`))),
    el('section', {class: 'dark glow end', style: 'margin-bottom:18px'}, el('div', {}, eye(`Step ${s.number}`), h(1, s.title), el('p', {}, s.goal)), el('span', {class: 'state ' + (working ? 'busy' : kind), style: kind ? '' : 'color:var(--ink)'}, text)),
    el('div', {class: 'work'}, stepPanel(s), el('div', {style: 'grid-row:1/3'}, data.plan.diagram && el('div', {class: 'card', style: 'margin-bottom:14px'}, stepPicture(s, s.state === 'ready')), s.substeps.map((x, i) => subBox(s, x, i))))];
}
function doneView() {
  const p = data.plan, skipped = steps().filter(s => s.state === 'skipped'), waived = steps().flatMap(s => s.substeps.flatMap(x => x.checks)).filter(c => c.state === 'waived');
  return [el('section', {class: 'dark glow'}, eye('Finished'), h(1, 'Your repository now has ', dim('what this plan set out to add')), el('p', {class: 'case'}, p.closing || 'Claude is writing the summary.'), p.viewer && el('p', {}, el('a', {href: p.viewer, target: '_blank', rel: 'noopener noreferrer', style: 'color:var(--salmon)'}, 'Open Phoenix'))),
    el('section', {class: 'facts'}, el('div', {}, eye('Done'), steps().filter(s => s.state === 'done').map(s => el('p', {}, el('button', {class: 'link', on: () => go({tab: 'plan', step: s.id})}, `${s.number}. ${s.title}`)))),
      el('div', {}, eye('Still open'), Object.keys(data.improve?.each || {}).length > 0 && el('p', {}, el('button', {class: 'link', on: () => go({tab: 'improve'})}, `${plural(Object.keys(data.improve.each).length, 'thing')} to improve in the software itself`)), skipped.map(s => el('p', {}, el('b', {}, s.title + ': '), s.note)), waived.map(c => el('p', {}, el('b', {}, c.label + ': '), c.value)), Object.entries(p.left_out).map(([k, why]) => el('p', {}, el('b', {}, (problem(k)?.title || callName(k)) + ': '), why)), !skipped.length && !waived.length && !Object.keys(p.left_out).length && !Object.keys(data.improve?.each || {}).length && el('p', {}, 'Nothing.')))];
}
function planView() {
  const {phase, since} = data.plan;
  if (phase === 'before') return [el('section', {class: 'dark glow end'}, el('div', {}, eye('Plan'), h(1, 'First ', dim('the audit')), el('p', {}, 'The plan closes the gaps that the audit finds. You choose which ones, and approve every step.')), main('Go to the audit', () => go({})))];
  if (phase === 'audit') return scopeView();
  if (phase === 'asking') return askView();
  if (phase === 'planning') return waiting('Claude is writing the plan', 'It reads the code each step touches and looks up current versions. This usually takes a few minutes, and nothing is changed.', data.plan.note && el('p', {class: 'soft'}, 'You asked: ', data.plan.note));
  if (phase === 'approve') return draftView();
  if (where.step === 'picture') return [planPicture(), el('div', {class: 'do'}, el('button', {on: () => go({tab: 'plan'})}, 'Back to the plan'))];
  return phase === 'done' && !where.step ? [...doneView(), planPicture()] : stepView(!data.plan.diagram);
}

/* ---- data: annotate, look through, validate and score ---- */
function dataView() {
  const ids = [...new Set([...data.plan.calls, ...(data.features || []).map(f => f.id)])];
  if (!ids.length) return [el('section', {class: 'dark glow'}, eye('Data'), h(1, 'No data ', dim('to look at yet')), el('p', {}, 'This is where you read answers, approve examples and check datasets. ' + (data.plan.phase === 'before' ? 'It begins after the audit and the plan.' : 'Choose an AI call for the plan first.')))];
  const id = ids.includes(where.id) ? where.id : ids.find(i => feature(i)?.now) || ids[0], f = feature(id), tab = DATA_TABS[where.tab] ? where.tab : 'review';
  where.id = id;
  const chips = [ids.length > 1 && el('div', {class: 'chips', role: 'group', 'aria-label': 'AI call', style: 'margin-bottom:10px'}, ids.map(x => el('button', {'aria-pressed': String(x === id), on: () => toData(x, tab)}, callName(x)))),
    f && el('div', {class: 'chips', role: 'group', 'aria-label': 'Part of the data', style: 'margin-bottom:16px'}, Object.entries(DATA_TABS).map(([k, name]) => el('button', {'aria-pressed': String(k === tab), on: () => toData(id, k)}, name, k === 'validate' && f.report.some(r => r.level === 'error') && ' ●')))];
  if (!f) return [chips, startBox(id)];
  return [chips, ...({review: reviewView, examples: examplesView, validate: validateView, evals: evalsView})[tab]().flat(9)];
}
function startBox(id) {
  const c = (data.observe?.calls || []).find(x => x.id === id), key = 'call' + id, d = drafted(key), open = ['work', 'done'].includes(data.plan.phase);
  if (!c || !open) return el('section', {class: 'dark glow'}, eye('Data'), h(1, callName(id)), el('p', {}, 'Its answers are collected when the plan reaches the step for this data.'));
  const start = main('Collect its answers', () => send({feature: id, act: 'start', good: d.good, made: !!d.made})), set = () => { start.disabled = busy || !(d.good || '').trim(); };
  const made = el('input', {type: 'checkbox', id: 'made', on: () => { d.made = made.checked; save(); }}); made.checked = !!d.made;
  const out = [el('section', {class: 'dark glow', style: 'margin-bottom:18px'}, eye('Data'), h(1, callName(id)), el('p', {}, 'A dataset starts with one question: what is a good answer? You will judge every answer by what you write here.')),
    el('section', {class: 'card asked'}, field(key, 'good', 'A good answer', '', set), el('label', {class: 'check', style: 'margin:14px 0'}, made, 'It has no users yet, so invent the questions'), el('p', {class: 'soft'}, 'Claude then writes a script that only reads. You see it and run it yourself.'), el('div', {class: 'do'}, start), fails())];
  set();
  return out;
}
const SIDES = {all: ['All', () => true], test: ['Test', e => e.split === 'test'], tuning: ['Tuning', e => e.split === 'tuning'], bad: ['Bad answers', e => e.verdict === 'fail']};
let side = 'all';
function examplesView() {
  const f = feature(where.id), shown = f.approved.filter(SIDES[side][1]);
  if (!f.approved.length) return [el('section', {class: 'dark glow'}, eye('Examples'), h(1, 'No example ', dim('is approved yet')), el('p', {}, 'Annotate some answers first. The ones you approve appear here.'), main('Annotate', () => toData(f.id, 'review')))];
  const one = e => {
    const key = 'example' + e.id, d = drafted(key), clean = el('input', {type: 'checkbox', id: 'clean' + e.id}), keep = el('button', {on: () => send({feature: f.id, act: 'edit', case: e.id, example: {input: d.input, context: d.context, output: d.output, expected: d.expected, clean: true}}).then(() => { if (!error) { delete draft[key]; save(); draw(); } })}, 'Save the changes');
    const gone = el('button', {on: () => send({feature: f.id, act: 'remove', case: e.id, note: d.reason}).then(() => { if (!error) { delete draft[key]; save(); } })}, 'Take it out');
    const set = () => { keep.disabled = busy || !d.clean; gone.disabled = busy || !(d.reason || '').trim(); };
    clean.checked = !!d.clean; clean.addEventListener('change', () => { d.clean = clean.checked; save(); set(); });
    const box = el('details', {}, el('summary', {}, el('span', {class: 'row'}, el('span', {}, e.input.slice(0, 140)), el('span', {}, el('span', {class: 'tag ' + (e.verdict === 'pass' ? 'pass' : 'high')}, e.verdict === 'pass' ? 'good' : 'bad'), ' ', el('span', {class: 'tag'}, e.split)), el('span', {class: 'soft'}, 'Expected: ' + e.expected.slice(0, 160)))),
      el('div', {class: 'form', style: 'padding-bottom:16px'}, field(key, 'expected', 'What a good answer does', e.expected, set), field(key, 'input', 'Question', e.input, set), field(key, 'output', 'Answer', e.output, set), e.context && field(key, 'context', 'What the model was given', e.context, set),
        e.why && el('p', {class: 'soft'}, 'You said: ' + e.why), el('label', {class: 'check'}, clean, 'No name or other personal data is left. This text goes into git.'), el('div', {class: 'do', style: 'margin:0'}, keep), field(key, 'reason', 'Or take it out of the dataset. Why?', '', set), el('div', {class: 'do', style: 'margin:0'}, gone)));
    set();
    return box;
  };
  return [el('section', {}, h(2, `${plural(f.approved.length, 'approved example')} `, dim(callName(f.id))), el('p', {}, 'Correct what is not right. Whether an example tests or tunes is drawn by lot, so that nobody can pick it.'),
    el('div', {class: 'chips', role: 'group', 'aria-label': 'Which examples', style: 'margin-bottom:14px'}, Object.entries(SIDES).map(([k, [name, test]]) => el('button', {'aria-pressed': String(side === k), on: () => { side = k; draw(); }}, `${name} ${f.approved.filter(test).length}`))),
    el('div', {class: 'card'}, shown.length ? shown.map(one) : el('p', {}, 'None.'), fails()), f.removed > 0 && el('p', {class: 'soft', style: 'margin-top:10px'}, `${plural(f.removed, 'example')} taken out so far.`))];
}
function validateView() {
  const f = feature(where.id), errors = f.report.filter(r => r.level === 'error').length, n = f.approved.length;
  const cases = r => r.cases.map(id => f.approved.find(e => e.id === id)).filter(Boolean);
  return [el('section', {class: 'dark glow', style: 'margin-bottom:18px'}, eye('Validation'), n ? errors ? h(1, plural(errors, 'thing'), ' ', dim('to correct')) : h(1, 'This dataset ', dim('can be used')) : h(1, 'Nothing ', dim('to check yet')), el('p', {}, n ? 'Checked again after every change: missing texts, personal data, copies between the two sides, copies inside the test, size and balance.' : 'Approve some examples first.')),
    n > 0 && el('section', {class: 'card'}, el('ul', {class: 'finds'}, f.report.map(r => el('li', {}, el('span', {class: 'level ' + r.level, role: 'img', 'aria-label': r.level === 'error' ? 'to correct' : 'good to know'}, r.level === 'error' ? '✕' : '!'), el('div', {style: 'flex:1'}, r.text + '.', cases(r).length > 0 && el('details', {style: 'border:0'}, el('summary', {}, 'Which ones'), cases(r).map(e => el('p', {class: 'case'}, `${e.split}: ${e.input.slice(0, 200)}`)))))),
        !f.report.length && el('li', {}, el('span', {class: 'level fine', 'aria-hidden': 'true'}, '✓'), 'Nothing to correct, and nothing that limits what a score means.')), errors > 0 && el('div', {class: 'do'}, el('button', {on: () => toData(f.id, 'examples')}, 'Correct the examples')))];
}

/* ---- the frame ---- */
const place = () => where.tab === 'plan' ? 'plan' : DATA_TABS[where.tab] || where.tab === 'data' ? 'data' : 'audit';
function planBody() {
  if (place() === 'plan') return planView();
  if (place() === 'data') return dataView();
  const none = noAudit(), f = where.id && problem(where.id);
  if (none) return none;
  if (where.tab === 'again') return againView();
  return [planStrip(), ...(f ? problemView(f) : [auditChips(), ...(where.tab === 'report' && data.report ? reportView() : where.tab === 'observe' ? observeView() : where.tab === 'improve' ? improveView() : homeView())])];
}
function planTabs() {
  const p = data.plan, now = active(), you = {audit: true, asking: p.asked, approve: true}[p.phase] || now && (PSTATE[now.state][1] === 'you' || !!mineNow(now)), wants = (data.features || []).some(f => ['script', 'stuck'].includes(f.state)) || !!(now && mineNow(now)?.feature);
  $('tabs').hidden = false;
  $('tabs').replaceChildren(...[['audit', 'Audit', {}, p.phase === 'before' && (data.state.waiting || data.state.phase === 'none' && !data.state.asked)], ['plan', 'Plan', {tab: 'plan'}, you], ['data', 'Data', {tab: 'data'}, wants]].map(([k, name, to, dot]) => el('button', {'aria-current': place() === k && 'page', on: () => go(to)}, name, dot && place() !== k && el('i', {role: 'img', 'aria-label': 'needs you'}, '●'))));
}
// Whose turn it is, for the bar at the top: how it looks, what it says, and where it leads.
function planStatus() {
  const p = data.plan, now = active(), f = (data.features || []).find(x => ['script', 'stuck'].includes(x.state)), work = (data.features || []).find(x => x.state === 'collecting' || x.suggest || x.evaluate), said = data.state.message;
  if (f) return ['you', `look at the data of ${f.name}`, {tab: 'review', id: f.id}];
  if (work) return ['busy', work.state === 'collecting' ? 'writing the export script' : work.suggest ? 'judging the cases' : 'running the eval'];
  if (p.phase === 'audit') return ['you', 'read the audit. If you want, start a plan afterwards', {tab: 'plan'}];
  if (p.phase === 'asking') return p.asked ? ['you', 'a few decisions', {tab: 'plan'}] : ['busy', 'preparing the questions', null, p.since];
  if (p.phase === 'planning') return ['busy', said || 'writing the plan', null, p.since];
  if (p.draw) return ['busy', 'drawing the diagrams of the plan'];
  if (p.phase === 'approve') return ['you', 'read the plan and approve it', {tab: 'plan'}];
  if (p.phase === 'done') return p.closing ? ['', 'The plan is finished'] : ['busy', 'writing the summary'];
  if (!now) return ['', ''];
  const mine = mineNow(now), x = atWork(now);
  if (mine) return ['you', mine.title, mine.feature ? {tab: dataTab(mine.feature), id: mine.feature} : {tab: 'plan', step: now.id}];
  if (PSTATE[now.state][1] === 'you') return ['you', `step ${now.number}, ${now.title}: ${PSTATE[now.state][0].toLowerCase()}`, {tab: 'plan', step: now.id}];
  return ['busy', x ? `${now.number}.${now.substeps.indexOf(x) + 1} ${x.title}${said ? '. ' + said : ''}` : `step ${now.number}, ${now.title}: ${said || PSTATE[now.state][0].toLowerCase()}`, null, startedAt(now)];
}
