/* Draws every <figure class="chart"> from the JSON inside it. Kinds: plot (line, dot, bar), hbar and calendar.
   Each chart gets a legend, a tooltip that also works with the arrow keys, and a table with the same numbers. */
(() => {
  const NS = 'http://www.w3.org/2000/svg', DAY = 864e5, color = c => `var(--${c})`;
  const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e };
  const sv = (tag, at, parent, text) => { const e = document.createElementNS(NS, tag); for (const k in at) if (at[k] != null) e.setAttribute(k, at[k]); if (text != null) e.textContent = text; parent.append(e); return e };
  const date = (t, o) => new Date(t).toLocaleDateString('en-GB', { timeZone: 'UTC', ...o });
  const clock = s => { s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = String(s % 60).padStart(2, '0'); return h ? `${h}:${String(m).padStart(2, '0')}:${x}` : `${m}:${x}` };
  const secs = s => s < 60 ? s + ' s' : s < 3600 || s % 3600 ? Math.round(s / 60) + ' min' : s / 3600 + ' h';
  const num = v => Math.abs(v) >= 1000 ? Math.round(v).toLocaleString('en-GB') : String(+v.toFixed(2));

  function legend(box, series, band) {
    const all = [...series.map(q => [q.name, q.color, q.kind === 'bar' ? 'bar' : q.ring ? 'ring' : q.kind === 'dot' ? 'dot' : q.dash ? 'dash' : '']), ...(band ? [[band.name, 'band', 'bar']] : [])];
    if (all.length < 2) return;
    const key = el('div', null, 'key');
    all.forEach(([name, c, cls]) => { const s = el('span'), i = el('i', null, cls); i.style.setProperty('--c', color(c)); s.append(i, name); key.append(s) });
    box.append(key);
  }

  function numbers(box, head, rows) {
    const d = el('details', null, 'numbers'); d.append(el('summary', 'Show as table'));
    d.addEventListener('toggle', () => {
      if (d.children.length > 1) return;
      const wrap = el('div', null, 'scroll'), t = el('table'), h = el('tr'), b = el('tbody'), th = el('thead');
      head.forEach(x => h.append(el('th', x))); th.append(h);
      rows().forEach(r => { const tr = el('tr'); r.forEach(x => tr.append(el('td', x ?? '–'))); b.append(tr) });
      t.append(th, b); wrap.append(t); d.append(wrap);
    });
    box.append(d);
  }

  function tooltip(box, W) {
    const tip = el('div', null, 'tip'); box.append(tip);
    return { hide() { tip.style.display = 'none' }, show(x, y, title, rows) {
      tip.textContent = ''; if (title) tip.append(el('div', title, 't'));
      rows.forEach(([v, name, c, note]) => { const r = el('div'); if (c) { const i = el('i'); i.style.background = color(c); r.append(i) } r.append(el('b', v), ' ' + name + (note ? `, ${note}` : '')); tip.append(r) });
      tip.style.display = 'block'; tip.style.top = y + 'px';
      const w = tip.offsetWidth; tip.style.left = Math.max(0, Math.min(x + 12 + w > W ? x - 12 - w : x + 12, W - w)) + 'px';
    } };
  }

  function ticks(lo, hi, n, time) {
    const raw = (hi - lo) / n, mag = 10 ** Math.floor(Math.log10(raw));
    const step = time ? [5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600].find(k => k >= raw) || 7200 : [1, 2, 5, 10].map(k => k * mag).find(k => k >= raw * .999);
    const out = []; for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-6; v += step) out.push(+v.toFixed(6)); return out;
  }

  function plot(box, D, W) {
    const time = D.x === 'time', fy = D.fmt === 'time' ? clock : num, unit = D.unit ? ' ' + D.unit : '';
    const series = D.series.filter(q => q.pts.some(p => p[1] != null)).map(q => ({ ...q, pts: q.pts.map(p => [time ? Date.parse(p[0]) : p[0], p[1], p[2]]) }));
    const band = D.band && D.band.pts.length > 1 ? { ...D.band, pts: D.band.pts.map(p => [Date.parse(p[0]), p[1], p[2]]) } : null, barStep = D.week_bars ? 7 * DAY : DAY;
    legend(box, series, band);
    const holder = el('div'); holder.style.position = 'relative'; box.append(holder);
    const hasBars = series.some(q => q.kind === 'bar'), seen = series.flatMap(q => q.pts.filter(p => p[1] != null));
    let x0 = Math.min(...seen.map(p => p[0]), ...(band ? [band.pts[0][0]] : [])), x1 = Math.max(...seen.map(p => p[0])) + (hasBars ? barStep : 0);
    if (x0 === x1) { x0 -= time ? DAY * 3 : 1; x1 += time ? DAY * 3 : 1 }
    if (!hasBars && D.x !== 'log' && series.every(q => q.kind === 'dot')) { const p = (x1 - x0) * .03; x0 -= p; x1 += p }
    const base = {}, stacks = new Map(); // bars with the same x are stacked in series order
    series.forEach((q, i) => { if (q.kind === 'bar') base[i] = q.pts.map(p => { const b = stacks.get(p[0]) || 0; stacks.set(p[0], b + (p[1] || 0)); return b }) });
    const ys = [...(hasBars ? [0, ...stacks.values()] : []), ...series.filter(q => q.kind !== 'bar').flatMap(q => q.pts.map(p => p[1]).filter(v => v != null)), ...(band ? band.pts.flatMap(p => [p[1], p[2]]) : [])];
    const refs = D.refs || [], spread = Math.max(...ys) - Math.min(...ys) || Math.abs(ys[0]) * .1 || 1;
    // A reference line is only pulled into view when it is reasonably near the data.
    refs.forEach(r => { if (r.v <= Math.max(...ys) + spread * .6 && r.v >= Math.min(...ys) - spread * .6) ys.push(r.v) });
    let lo = Math.min(...ys), hi = Math.max(...ys); const pad = D.pad ?? ((hi - lo) * .08 || Math.abs(hi) * .05 || 1);
    lo = D.y0 ?? (hasBars ? 0 : lo - pad); hi += pad; if (D.whole) hi = Math.ceil(hi);
    const H = box.closest('.wide') ? 260 : 210, T = 10, B = D.xname ? 40 : 24, yt = ticks(lo, hi, 4, D.fmt === 'time').filter(v => !D.whole || Number.isInteger(v));
    const L = 10 + 6.6 * Math.max(...yt.map(v => fy(v).length)), ends = series.filter(q => q.end), R = ends.length ? 16 + 7 * Math.max(...ends.map(q => fy(q.pts.filter(p => p[1] != null).at(-1)[1]).length)) : 10;
    const lx = D.x === 'log' ? Math.log : v => v, X = v => L + (lx(v) - lx(x0)) / (lx(x1) - lx(x0)) * (W - L - R), Y = v => { const f = (v - lo) / (hi - lo); return T + (D.invert ? f : 1 - f) * (H - T - B) };
    const g = sv('svg', { viewBox: `0 0 ${W} ${H}`, height: H, role: 'img', 'aria-label': `${D.title || 'Chart'}. Use the arrow keys to read values.`, tabindex: 0 }, holder);
    yt.forEach(v => { sv('line', { x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: 'var(--grid)' }, g); sv('text', { x: L - 6, y: Y(v) + 4, 'text-anchor': 'end' }, g, fy(v)) });
    if (time) {
      const span = (x1 - x0) / DAY; let at = [];
      if (span > 75) { const d = new Date(x0); for (let m = 1; ; m++) { const t = Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + m, 1); if (t > x1) break; at.push(t) } }
      else for (let t = Math.ceil(x0 / DAY) * DAY; t <= x1; t += Math.max(1, Math.round(span / 6)) * DAY) at.push(t);
      const every = Math.ceil(at.length / Math.max(2, Math.floor((W - L - R) / 52)));
      at.forEach((t, i) => { if (i % every === 0 && X(t) < W - R - 8) { const m = new Date(t).getUTCMonth(); sv('text', { x: X(t), y: H - 7, 'text-anchor': 'middle' }, g, span > 75 ? date(t, m === 0 && !D.months ? { year: 'numeric' } : { month: 'short' }) : date(t, { day: 'numeric', month: 'short' })) } });
    } else {
      const name = D.xfmt === 'secs' ? secs : D.xfmt === 'clock' ? clock : num;
      let at = D.x === 'log' ? [5, 15, 60, 300, 1200, 3600, 7200].filter(v => v >= x0 && v <= x1) : ticks(x0, x1, Math.max(2, Math.floor(W / 110)), D.xfmt === 'clock');
      at.forEach(v => sv('text', { x: X(v), y: T + (H - T - B) + 17, 'text-anchor': 'middle' }, g, name(v)));
      if (D.xname) sv('text', { x: (L + W - R) / 2, y: H - 4, 'text-anchor': 'middle' }, g, D.xname);
    }
    const path = (pts, gap) => { let o = '', pen = false, last = 0; pts.forEach(p => { if (p[1] == null) { pen = false; return } if (gap && p[0] - last > gap * DAY) pen = false; o += (pen ? 'L' : 'M') + X(p[0]).toFixed(1) + ',' + Y(p[1]).toFixed(1); pen = true; last = p[0] }); return o };
    if (band) { let seg = []; const flush = () => { if (seg.length > 1) sv('path', { d: path(seg.map(p => [p[0], p[2]])) + path(seg.map(p => [p[0], p[1]]).reverse()).replace('M', 'L') + 'Z', fill: 'var(--band)' }, g); seg = [] }; band.pts.forEach(p => { if (seg.length && p[0] - seg.at(-1)[0] > DAY * 1.5) flush(); seg.push(p) }); flush() }
    const slot = hasBars ? X(x0 + barStep) - X(x0) : 0, bw = Math.max(1.5, Math.min(24, slot - (slot > 5 ? 2 : .5))), top = new Map(); series.forEach((q, i) => q.kind === 'bar' && q.pts.forEach(p => p[1] && top.set(p[0], i)));
    series.forEach((q, i) => { if (q.kind !== 'bar') return; q.pts.forEach((p, k) => {
      if (!p[1]) return; const b = base[i][k], y1 = Y(b + p[1]), h = Math.max(1, Y(b) - y1 - (b ? 2 : 0)), r = top.get(p[0]) === i ? Math.min(4, bw / 2, h) : 0, x = X(p[0]) + (slot - bw) / 2;
      sv('path', { d: `M${x},${y1 + h}V${y1 + r}Q${x},${y1} ${x + r},${y1}H${x + bw - r}Q${x + bw},${y1} ${x + bw},${y1 + r}V${y1 + h}Z`, fill: color(q.color) }, g);
    }) });
    const drawn = refs.filter(r => r.v >= lo && r.v <= hi);
    drawn.forEach(r => sv('line', { x1: L, x2: W - R, y1: Y(r.v), y2: Y(r.v), stroke: 'var(--ink2)', 'stroke-width': 1.5, 'stroke-dasharray': '6 4' }, g));
    series.forEach(q => {
      if (q.kind === 'line') {
        sv('path', { d: path(q.pts, q.gap), fill: 'none', stroke: color(q.color), 'stroke-width': q.thin ? 1.25 : 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round', 'stroke-dasharray': q.dash ? '5 5' : null }, g);
        if (q.marks || q.pts.filter(p => p[1] != null).length === 1) q.pts.forEach(p => p[1] != null && sv('circle', { cx: X(p[0]), cy: Y(p[1]), r: 4, fill: color(q.color), stroke: 'var(--surface)', 'stroke-width': 2 }, g));
      }
      if (q.kind === 'dot') q.pts.forEach(p => p[1] != null && sv('circle', { cx: X(p[0]), cy: Y(p[1]), r: q.small ? 2 : 4.5, fill: q.ring ? 'var(--surface)' : color(q.color), stroke: q.ring ? color(q.color) : 'var(--surface)', 'stroke-width': q.small ? 0 : q.ring ? 2 : 1.5 }, g));
    });
    drawn.forEach(r => sv('text', { x: L + 4, y: Y(r.v) - 5, class: 'halo' }, g, r.label));
    // End labels, nudged apart when two lines finish close together.
    const marks = ends.map(q => { const p = q.pts.filter(p => p[1] != null).at(-1); return { x: X(p[0]) + 7, y: Y(p[1]) + 4, text: fy(p[1]) } }).sort((a, b) => a.y - b.y);
    marks.forEach((m, i) => { if (i && m.y - marks[i - 1].y < 13) m.y = marks[i - 1].y + 13; sv('text', { x: m.x, y: m.y, class: 'strong' }, g, m.text) });

    const tip = tooltip(holder, W), hair = sv('line', { y1: T, y2: H - B, stroke: 'var(--axis)', visibility: 'hidden' }, g), ring = sv('circle', { r: 7, fill: 'none', stroke: 'var(--ink)', 'stroke-width': 1.5, visibility: 'hidden' }, g);
    const say = x => time ? (D.week_bars ? 'Week of ' : '') + date(x, { weekday: D.week_bars ? undefined : 'short', day: 'numeric', month: 'short', year: D.months ? undefined : 'numeric' }) : D.xfmt === 'secs' ? secs(x) : D.xfmt === 'clock' ? clock(x) : D.xname ? `${D.xname}: ${num(x)}` : num(x);
    const stops = D.nearest ? series.flatMap(q => q.pts.filter(p => p[1] != null).map(p => ({ x: p[0], y: p[1], q, p }))).sort((a, b) => a.x - b.x) : [...new Set(seen.map(p => p[0]))].sort((a, b) => a - b).map(x => ({ x }));
    const off = slot / 2; let at = stops.length - 1;
    const show = () => {
      const s = stops[at], x = X(s.x) + off;
      const rows = s.p ? [[fy(s.y) + unit, s.q.name, s.q.color, s.p[2]]] : series.flatMap(q => q.pts.filter(p => p[0] === s.x && p[1] != null).map(p => [fy(p[1]) + unit, q.name, q.color, p[2]]));
      const b = band && band.pts.find(p => p[0] === s.x); if (b) rows.push([`${fy(b[1])} to ${fy(b[2])}`, band.name.toLowerCase()]);
      if (stacks.size && series.filter(q => q.kind === 'bar').length > 1) rows.unshift([fy(+(stacks.get(s.x) || 0).toFixed(2)), 'in total']);
      if (s.p) { ring.setAttribute('cx', x); ring.setAttribute('cy', Y(s.y)); ring.setAttribute('visibility', 'visible') } else { hair.setAttribute('x1', x); hair.setAttribute('x2', x); hair.setAttribute('visibility', 'visible') }
      tip.show(x, s.p ? Math.max(0, Y(s.y) - 60) : 0, say(s.x), rows);
    };
    const hide = () => { hair.setAttribute('visibility', 'hidden'); ring.setAttribute('visibility', 'hidden'); tip.hide() };
    g.addEventListener('pointermove', e => { const r = g.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top; let best = 1 / 0; stops.forEach((s, i) => { const d = s.p ? Math.hypot(X(s.x) - px, Y(s.y) - py) : Math.abs(X(s.x) + off - px); if (d < best) { best = d; at = i } }); show() });
    g.addEventListener('pointerleave', hide); g.addEventListener('blur', hide); g.addEventListener('focus', () => g.matches(':focus-visible') && show());
    g.addEventListener('keydown', e => { const k = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (k) { e.preventDefault(); at = Math.max(0, Math.min(stops.length - 1, at + k)); show() } });
    if (D.nearest || !time && D.x === 'linear' && !D.xfmt) numbers(box, [D.xname || 'Date', ...['Value', 'Series', 'Note']], () => stops.map(s => s.p ? [say(s.x), fy(s.y), s.q.name, s.p[2] || ''] : [say(s.x)]));
    else numbers(box, [time ? (D.week_bars ? 'Week' : 'Date') : 'At', ...series.map(q => q.name), ...(band ? [band.name] : [])], () => { const maps = series.map(q => new Map(q.pts.map(p => [p[0], p[1]]))), bm = band && new Map(band.pts.map(p => [p[0], p])); return [...stops].reverse().map(s => [say(s.x), ...maps.map(m => m.get(s.x) == null ? null : fy(m.get(s.x))), ...(bm ? [bm.has(s.x) ? `${fy(bm.get(s.x)[1])} to ${fy(bm.get(s.x)[2])}` : null] : [])]) });
  }

  function hbar(box, D, W) {
    const rows = D.rows, L = 8 + 6.8 * Math.max(...rows.map(r => r[0].length)), top = Math.max(...rows.map(r => Math.abs(r[1])), 1e-9), H = rows.length * 30 + 4, R = 70;
    const say = v => `${D.signed && v > 0 ? '+' : ''}${num(v)} ${D.unit}`, zero = D.signed ? L + R + (W - L - 2 * R) / 2 : L, scale = (D.signed ? (W - L - 2 * R) / 2 : W - L - R) / top;
    const g = sv('svg', { viewBox: `0 0 ${W} ${H}`, height: H, role: 'img', 'aria-label': `${D.title}: ` + rows.map(r => `${r[0]} ${say(r[1])}`).join(', ') }, box);
    sv('line', { x1: zero, x2: zero, y1: 0, y2: H, stroke: 'var(--axis)' }, g);
    rows.forEach(([name, v], i) => {
      const w = Math.max(1, Math.abs(v) * scale), y = i * 30 + 8, r = Math.min(4, w), s = v < 0 ? -1 : 1, e = zero + s * w;
      sv('text', { x: L - 8, y: y + 12, 'text-anchor': 'end' }, g, name);
      sv('path', { d: `M${zero},${y}H${e - s * r}Q${e},${y} ${e},${y + r}V${y + 16 - r}Q${e},${y + 16} ${e - s * r},${y + 16}H${zero}Z`, fill: 'var(--s1)' }, g);
      sv('text', { x: e + s * 6, y: y + 12, class: 'strong', 'text-anchor': v < 0 ? 'end' : 'start' }, g, say(v));
    });
  }

  function calendar(box, D, W) {
    const days = D.days.map(d => [Date.parse(d[0]), d[1], d[2], d[3]]), dow = t => (new Date(t).getUTCDay() + 6) % 7, start = days[0][0] - dow(days[0][0]) * DAY, weeks = Math.floor((days.at(-1)[0] - start) / (7 * DAY)) + 1;
    const size = Math.max(11, Math.min(17, (W - 34) / weeks)), width = Math.max(W, 34 + weeks * size), H = 7 * size + 22;
    const sorted = days.map(d => d[1]).filter(Boolean).sort((a, b) => a - b), cut = [.25, .5, .8].map(q => sorted[Math.floor(q * sorted.length)] || 1), shade = v => v ? 1 + cut.filter(c => v > c).length : 0;
    const key = el('div', null, 'key'); [['Rest', 0], [`up to ${cut[0]}`, 1], [`to ${cut[1]}`, 2], [`to ${cut[2]}`, 3], ['more', 4]].forEach(([n, i]) => { const s = el('span'), m = el('i', null, 'bar'); m.style.setProperty('--c', `var(--h${i})`); s.append(m, n); key.append(s) });
    if (days.some(d => d[3])) { const s = el('span'), m = el('i', null, 'bar'); m.style.setProperty('--c', 'var(--s4)'); s.append(m, 'Unknown session'); key.append(s) }
    box.append(key);
    const scroll = el('div', null, 'cal'), holder = el('div'); holder.style.position = 'relative'; holder.append(scroll); box.append(holder);
    const g = sv('svg', { viewBox: `0 0 ${width} ${H}`, width, height: H, role: 'img', 'aria-label': D.title + '. Use the arrow keys to read values.', tabindex: 0 }, scroll);
    ['Mon', 'Wed', 'Fri'].forEach((n, i) => sv('text', { x: 0, y: 18 + (i * 2 + .75) * size }, g, n));
    const cells = days.map(([t, v, , unknown]) => { const w = Math.floor((t - start) / (7 * DAY)); if (new Date(t).getUTCDate() === 1) sv('text', { x: 34 + w * size, y: 11 }, g, date(t, new Date(t).getUTCMonth() ? { month: 'short' } : { year: 'numeric' })); return sv('rect', { x: 34 + w * size, y: 18 + dow(t) * size, width: size - 2, height: size - 2, rx: 2.5, fill: unknown && !v ? 'var(--s4)' : `var(--h${shade(v)})` }, g) });
    scroll.scrollLeft = 1e5; const tip = tooltip(holder, W); let at = days.length - 1, old;
    const show = () => { hide(); const c = cells[at], [t, v, name] = days[at]; old = c; c.setAttribute('stroke', 'var(--ink)'); c.setAttribute('stroke-width', 1.5); tip.show(+c.getAttribute('x') - scroll.scrollLeft, 7 * size + 26, date(t, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }), [[String(v), D.unit, null, name]]) };
    const hide = () => { old && old.removeAttribute('stroke'); tip.hide() };
    cells.forEach((c, i) => c.addEventListener('pointerenter', () => { at = i; show() })); g.addEventListener('pointerleave', hide); g.addEventListener('blur', hide); g.addEventListener('focus', () => g.matches(':focus-visible') && show());
    g.addEventListener('keydown', e => { const k = { ArrowLeft: -7, ArrowRight: 7, ArrowUp: -1, ArrowDown: 1 }[e.key]; if (k) { e.preventDefault(); at = Math.max(0, Math.min(days.length - 1, at + k)); show() } });
    numbers(box, ['Date', 'Load', 'Sessions'], () => days.filter(d => d[1] || d[2]).reverse().map(d => [date(d[0], { day: 'numeric', month: 'short', year: 'numeric' }), String(d[1]), d[2]]));
  }

  const kinds = { plot, hbar, calendar };
  function draw(fig) {
    const src = fig.querySelector('script'), W = fig.clientWidth; if (!src || !W || fig.width === W) return;
    fig.width = W; fig.data ??= JSON.parse(src.textContent); [...fig.children].forEach(c => c !== src && c.remove());
    kinds[fig.data.type](fig, fig.data, W);
  }
  const watch = new ResizeObserver(list => list.forEach(e => draw(e.target)));
  const find = root => root.querySelectorAll('figure.chart').forEach(f => watch.observe(f));
  find(document);
  const here = document.querySelector('.links [aria-current]'), nav = document.querySelector('.side');
  if (here && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = here.offsetLeft - nav.clientWidth / 2 + here.offsetWidth / 2;
  document.addEventListener('htmx:afterSwap', () => find(document));
  document.addEventListener('click', e => document.querySelectorAll('.how[open]').forEach(d => d.contains(e.target) || d.removeAttribute('open')));
})();
