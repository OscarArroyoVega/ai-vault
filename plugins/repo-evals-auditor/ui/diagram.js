/* The diagrams that explain a plan, drawn from its pieces and links on the map of the software.
   They use the helpers of guide.html and plan.js, which draw them once a plan has them. */
const PIECE = {record: 'Recording', viewer: 'Recording', test: 'Tests', data: 'Data and evals', eval: 'Data and evals', other: 'Also added'};
const LAYER = {record: 'trace', viewer: 'trace', test: 'test', data: 'data', eval: 'data', other: 'other'};
const VIEWS = {map: ['Where it acts', 'Your systems. Each number is a part of the plan that acts there, and its colour says what it adds.'],
  trace: ['Recording', 'How a call to the model gets recorded, and where you read it.'],
  test: ['Tests', 'Which part of your software each test checks.'],
  data: ['Data and evals', 'How answers become examples, and how a score comes from them.']};
let shownView = 'map';
const picture = () => data.plan.diagram;
const pieceOf = id => picture().pieces.find(x => x.id === id);
const nameOf = id => pieceOf(id)?.name || systems().find(s => s.id === id)?.name || id;
// Examples and evals say the most about a link, then tests, then recording.
const layerOf = link => { const own = [link.from, link.to].map(pieceOf).filter(Boolean).map(x => LAYER[x.kind]); return ['data', 'test', 'trace', 'other'].find(k => own.includes(k)); };
function partOf(path) {
  const [step, sub] = (path || '').split('/'), s = steps().find(x => x.id === step), i = s ? s.substeps.findIndex(x => x.id === sub) : -1;
  return i < 0 ? null : {s, x: s.substeps[i], number: `${s.number}.${i + 1}`};
}
// Finished, being made now, or still to come.
function stageOf(path) {
  const p = partOf(path);
  if (!p) return 'done';
  if (p.s.state === 'skipped') return 'gone';
  return p.x.ready || p.s.state === 'done' ? 'done' : atWork(p.s) === p.x ? 'now' : 'plan';
}
const STAGE = {done: 'finished', now: 'Claude is making it now', plan: 'planned', gone: 'skipped'};

/* ---- one drawing, from left to right, or downwards where a long chain has little room ---- */
function drawing(links, alone, title, narrow) {
  const ids = [...new Set([...links.flatMap(l => [l.from, l.to]), ...alone])], ranks = (list, pairs) => layout(list.map(id => ({id, depends_on: pairs.filter(p => p[0] === id).map(p => p[1])})), 99);
  const first = ranks(ids, links.map(l => [l.from, l.to])), rowOf = id => first.findIndex(r => r.includes(id));
  // A link that passes a row of boxes gets a place of its own there. Otherwise it would seem to belong to a box that it only passes.
  const ways = new Map(), bends = [], pairs = [];
  links.forEach((l, i) => {
    const from = rowOf(l.from), to = rowOf(l.to), on = to > from, way = [l.from];
    for (let r = from + (on ? 1 : -1); on ? r < to : r > to; r += on ? 1 : -1) { bends.push(`~${i}.${r}`); way.push(`~${i}.${r}`); }
    way.push(l.to); ways.set(l, {way, on});
    for (let k = 1; k < way.length; k++) pairs.push(on ? [way[k - 1], way[k]] : [way[k], way[k - 1]]);
  });
  const rows = ranks([...ids, ...bends], pairs), down = narrow && rows.length > 2 && rows.every(r => r.filter(id => !bends.includes(id)).length <= 3);
  const close = rows.length > 3, W = close ? 184 : 196, far = down ? 98 : close ? 128 : 176, between = down ? 20 : 22, wrap = down ? 17 : close ? 16 : 23;
  // The box is as large as the words of its lines need, so that each line has room for them.
  const said = new Map(links.map(l => { const text = lines(l.what, wrap, 6); return [l, {text, w: Math.max(...text.map(t => t.length)) * 6.1 + 14, h: text.length * 14 + 8}]; }));
  const room = l => down ? said.get(l).w + 6 : said.get(l).h + 6, sum = list => list.reduce((a, l) => a + room(l), 0);
  const after = (l, id) => (l.from === id) === ways.get(l).on, side = (id, far) => links.filter(l => (l.from === id || l.to === id) && after(l, id) === far), need = id => Math.max(sum(side(id, true)), sum(side(id, false)));
  const box = new Map();
  for (const id of ids) {
    const p = pieceOf(id), s = systems().find(x => x.id === id), name = lines(p ? p.name : s.name, (p ? 20 : 24) - (close ? 2 : 0)), about = lines(p ? p.about : KIND[s.kind] || s.kind, close ? 27 : 30, 4);
    const h = 24 + name.length * 17 + about.length * 15;
    box.set(id, {id, p, s, name, about, w: down ? Math.max(W, need(id)) : W, h: down ? h : Math.max(h, need(id))});
  }
  // `m` runs in the direction of the drawing, `c` across it.
  const wide = id => bends.includes(id) ? 18 : down ? box.get(id).w : box.get(id).h, long = r => r.reduce((sum, id) => sum + wide(id) + between, -between), full = Math.max(...rows.map(long)), spot = new Map();
  let m = 6;
  for (const r of rows) {
    const deep = down ? Math.max(...r.map(id => box.get(id)?.h || 0)) : W;
    let c = 14 + (full - long(r)) / 2;
    for (const id of r) { const d = down && box.has(id) ? box.get(id).h : deep; spot.set(id, {m: m + (deep - d) / 2, d, c, s: wide(id)}); c += wide(id) + between; }
    m += deep + far;
  }
  for (const b of box.values()) { const s = spot.get(b.id); Object.assign(b, down ? {x: s.c, y: s.m} : {x: s.m, y: s.c}); }
  const width = down ? full + 28 : m - far + 6, height = down ? m - far + 6 : full + 28, xy = (m, c) => down ? [c, m] : [m, c];
  const pic = svg('svg', {viewBox: `0 0 ${width} ${height}`, class: 'graph', style: `max-width:${width}px;min-width:${Math.round(width * .8)}px`, role: 'img', 'aria-label': title});
  const head = 'head' + Math.random().toString(36).slice(2, 8);
  pic.append(svg('defs', {}, ...['plan', 'done', 'now'].map(k => svg('marker', {id: head + k, class: 'tip ' + k, viewBox: '0 0 8 8', refX: 7, refY: 4, markerWidth: 11, markerHeight: 11, orient: 'auto-start-reverse', markerUnits: 'userSpaceOnUse'}, svg('path', {d: 'M0 .5L7.5 4L0 7.5z'})))));
  // A box has one place for each line that arrives or leaves, so that lines do not end on top of each other.
  const beside = (l, id) => { const {way} = ways.get(l); return l.from === id ? way[1] : way[way.length - 2]; };
  const port = (l, id) => {
    const middle = x => { const s = spot.get(beside(x, id)); return s.c + s.s / 2; }, same = side(id, after(l, id)).sort((x, y) => middle(x) - middle(y)), s = spot.get(id);
    return [s.m + (after(l, id) ? s.d : 0), s.c + s.s * (sum(same.slice(0, same.indexOf(l))) + room(l) / 2) / sum(same)];
  };
  const drawn = links.map(l => {
    const {way, on} = ways.get(l), stops = [port(l, l.from), ...way.slice(1, -1).flatMap(id => { const s = spot.get(id), c = s.c + s.s / 2, ends = [[s.m, c], [s.m + s.d, c]]; return on ? ends : ends.reverse(); }), port(l, l.to)];
    const points = [];
    let d = 'M' + xy(...stops[0]).join(' ');
    for (let k = 1; k < stops.length; k++) {
      const [a, b] = [stops[k - 1], stops[k]], half = (a[0] + b[0]) / 2, u = t => 1 - t;
      d += k % 2 ? 'C' + [xy(half, a[1]), xy(half, b[1]), xy(...b)].flat().join(' ') : 'L' + xy(...b).join(' ');
      for (const t of [.5, .42, .58, .34, .66, .26, .74, .1, .9]) points.push(xy(u(t) ** 3 * a[0] + 3 * u(t) * t * half + t ** 3 * b[0], u(t) ** 2 * (1 + 2 * t) * a[1] + t ** 2 * (3 - 2 * t) * b[1]));
    }
    return {l, d, points, stage: stageOf(l.by)};
  });
  for (const {l, d, stage} of drawn) pic.append(svg('path', {d, class: `wire ${layerOf(l)} ${stage}`, 'marker-end': `url(#${head}${stage === 'gone' ? 'plan' : stage})`}));
  // The words stand on their own line, away from the others if there is room. The list under the drawing has them all.
  const taken = [...box.values()].map(b => [b.x - 3, b.y - 3, b.x + b.w + 3, b.y + b.h + 3]);
  for (const one of drawn) {
    const {text, w, h} = said.get(one.l), others = drawn.filter(x => x !== one).flatMap(x => x.points);
    const free = one.points.map(([x, y]) => [x - w / 2, y - h / 2, x + w / 2, y + h / 2]).filter(r => r[0] > 0 && r[2] < width && r[1] > 0 && r[3] < height && taken.every(o => r[0] > o[2] || r[2] < o[0] || r[1] > o[3] || r[3] < o[1]));
    const r = free.find(r => !others.some(([x, y]) => x > r[0] && x < r[2] && y > r[1] && y < r[3])) || free[0];
    if (!r) continue;
    taken.push(r);
    const g = svg('g', {class: 'note'}, svg('rect', {x: r[0], y: r[1], width: w, height: h, rx: 6}));
    text.forEach((line, i) => { const t = svg('text', {x: r[0] + w / 2, y: r[1] + 15 + i * 14}); t.textContent = line; g.append(t); });
    pic.append(g);
  }
  for (const b of box.values()) {
    const at = b.p && partOf(b.p.by), stage = b.p ? stageOf(b.p.by) : '', g = svg('g', {class: b.p ? `piece ${LAYER[b.p.kind]} ${stage}` : 'piece own'}, svg('rect', {x: b.x, y: b.y, width: b.w, height: b.h, rx: 11}));
    b.name.forEach((line, i) => { const t = svg('text', {x: b.x + 13, y: b.y + 24 + i * 17}); t.textContent = line; g.append(t); });
    b.about.forEach((line, i) => { const t = svg('text', {x: b.x + 13, y: b.y + 24 + b.name.length * 17 + i * 15 - 1, class: 'sub'}); t.textContent = line; g.append(t); });
    if (at) { const t = svg('text', {x: b.x + b.w - 11, y: b.y + 23, class: 'no'}); t.textContent = (stage === 'done' ? '✓ ' : '') + at.number; g.append(t); }
    const tip = svg('title'); tip.textContent = b.p ? `${b.p.name}: ${b.p.about}. ${at ? `Part ${at.number}, ${STAGE[stage]}` : 'It is there already'}` : `${b.s.name}, a part of your software: ${b.s.purpose}`;
    g.append(tip); pic.append(g);
  }
  return el('div', {class: 'scroll'}, pic);
}
const inWords = links => el('details', {class: 'words'}, el('summary', {}, 'The same in words'), el('ul', {class: 'does'}, links.map(l => el('li', {}, el('b', {}, partOf(l.by)?.number || ''), ` ${nameOf(l.from)} → ${nameOf(l.to)}: ${l.what}`))));

/* ---- the whole plan on the map of the software ---- */
function planMap() {
  const marks = new Map(systems().map(s => [s.id, []])), files = new Map();
  for (const l of picture().links) for (const id of [l.from, l.to]) {
    const all = marks.get(id), at = partOf(l.by), layer = layerOf(l);
    if (!all || !at) continue;
    const known = all.find(m => m.text === at.number && m.layer === layer);
    if (known) known.title += `; ${l.what}`;
    else all.push({text: at.number, layer, look: `${layer} ${stageOf(l.by)}`, title: `${at.number} ${at.x.title}: ${l.what}`, open: () => data.plan.phase === 'approve' ? $('step-' + at.s.id).scrollIntoView({behavior: 'smooth'}) : go({tab: 'plan', step: at.s.id})});
  }
  for (const s of steps()) for (const x of s.substeps) for (const f of Object.keys(x.app || {})) { const own = systems().find(y => y.files.includes(f)); if (own) files.set(own.id, (files.get(own.id) || new Set()).add(f)); }
  marks.forEach(all => all.sort((a, b) => a.text.localeCompare(b.text, 'en', {numeric: true})));
  return diagram(null, id => { picked = picked === id ? null : id; draw(); }, {marks, files});
}
function added() {
  const by = {};
  for (const p of picture().pieces) (by[PIECE[p.kind]] ||= []).push(p);
  return el('div', {class: 'added'}, Object.entries(by).map(([name, list]) => el('div', {}, el('span', {class: 'key ' + LAYER[list[0].kind]}), el('b', {}, name), el('ul', {}, list.map(p => el('li', {}, p.name, el('span', {class: 'soft'}, ' ', partOf(p.by)?.number || 'there already')))))));
}
function planPicture() {
  const p = data.plan;
  if (!picture()) return ['approve', 'work'].includes(p.phase) && el('section', {class: 'dark glow end', style: 'margin-bottom:18px'}, el('div', {}, h(3, p.draw ? 'Claude is drawing the diagrams' : 'This plan has no diagrams yet'), el('p', {}, 'They show where the plan acts on your software, how calls get recorded, and what the tests check.')),
    p.draw ? spinner() : main('Draw the diagrams', () => tell('draw'), {disabled: busy}));
  const of = k => picture().links.filter(l => layerOf(l) === k), views = Object.keys(VIEWS).filter(k => k === 'map' || of(k).length), view = views.includes(shownView) ? shownView : 'map', s = view === 'map' && systems().find(x => x.id === picked);
  const alone = view === 'trace' ? picture().pieces.filter(x => LAYER[x.kind] === view && !picture().links.some(l => [l.from, l.to].includes(x.id))).map(x => x.id) : [];
  return el('section', {class: 'dark glow picture', style: 'margin-bottom:18px'}, eye('The plan in your system'), el('div', {class: 'chips', role: 'group', 'aria-label': 'Diagram'}, views.map(k => el('button', {'aria-pressed': String(k === view), on: () => { shownView = k; picked = null; draw(); }}, VIEWS[k][0]))),
    el('p', {}, VIEWS[view][1]), view === 'map' ? [planMap(), added(), s && systemBox(s)] : [drawing(of(view), alone, VIEWS[view][0]), inWords(of(view))],
    el('ul', {class: 'legend flat'}, view !== 'map' && el('li', {}, el('span', {class: 'key own'}), 'Your software, as it is today'),
      view === 'map' && steps().some(s => s.substeps.some(x => Object.keys(x.app || {}).length)) && el('li', {}, el('span', {class: 'key edge2'}), 'A file of this system is touched. The steps say why'),
      p.phase === 'approve' ? el('li', {}, 'Dashed: not made yet') : [el('li', {}, el('span', {class: 'key done'}, '✓'), 'Finished'), el('li', {}, el('span', {class: 'key now'}), 'Claude is making it now')]));
}
// The part of the picture that belongs to one step: recording, tests and data each apart, because they are read apart.
function stepPicture(s, open) {
  if (!picture()) return null;
  const mine = x => (x.by || '').split('/')[0] === s.id, links = picture().links.filter(mine), pieces = picture().pieces.filter(mine);
  const groups = [...Object.entries(VIEWS), ['other', ['Also added']]].map(([k, [name]]) => [name, links.filter(l => layerOf(l) === k), pieces.filter(p => LAYER[p.kind] === k && !links.some(l => [l.from, l.to].includes(p.id))).map(p => p.id)]).filter(([, l, p]) => l.length || p.length);
  return groups.length > 0 && el('details', {class: 'stepmap', open}, el('summary', {}, 'This step in your system'),
    groups.map(([name, l, p]) => [groups.length > 1 && el('h4', {}, name), drawing(l, p, `Step ${s.number}: ${name}`, true)]), links.length > 0 && inWords(links));
}
