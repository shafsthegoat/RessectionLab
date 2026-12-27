'use strict';
// Reset memory from the footprint samples of a --reset-cycles session. Each row is one Reset with `lowest`, per process type and `all`, its lightest
// sample at rest; `all` is null when any process of any sample was not read. A missing or partial sample leaves the measure NOT MEASURED: it is never
// counted as zero.

const median = values => { const v = [...values].sort((a, b) => a - b); return (v[(v.length - 1) >> 1] + v[v.length >> 1]) / 2; };
const measured = rows => rows.every(row => Number.isFinite(row.lowest?.all));
const one = value => Math.round(value * 10) / 10;

/** Warm: the footprint has stopped rising, the median of the last five Resets no higher than that of the five before. Fewer than ten Resets are a
 * diagnostic and take one to warm up, and so do Resets whose memory was not read: more of them would not mend it. */
function warmedUp(rows, count) {
  const last = rows.slice(-10);
  if (count < 10 || !measured(last)) return true;
  const all = last.map(row => row.lowest.all);
  return all.length === 10 && median(all.slice(5)) <= median(all.slice(0, 5));
}

/** Growth over ten Resets, from all the counted ones: least squares through each one's lowest at rest, and its standard error. Beside it the largest rise
 * over ten consecutive ones counted from the last warm-up, the last less the warm-up, and the median of the second half less that of the first. On a level
 * footprint a line through only ten Resets reads -55 to +134. */
function growthOf(warm, rows) {
  return Object.fromEntries(Object.keys(warm).map(key => {
    const v = rows.map(row => row.lowest[key]), n = v.length, mid = (n - 1) / 2, mean = v.reduce((a, y) => a + y, 0) / n;
    const spread = v.reduce((a, _, x) => a + (x - mid) ** 2, 0), slope = v.reduce((a, y, x) => a + (x - mid) * y, 0) / spread;
    const error = Math.sqrt(v.reduce((a, y, x) => a + (y - mean - slope * (x - mid)) ** 2, 0) / (n - 2) / spread), series = [warm[key], ...v];
    return [key, Object.fromEntries(Object.entries({perTen: 10 * slope, error: 10 * error,
      worstTen: series.length > 10 ? Math.max(...series.slice(10).map((y, i) => y - series[i])) : NaN, endLessStart: v.at(-1) - warm[key],
      halves: median(v.slice(n >> 1)) - median(v.slice(0, n >> 1))}).map(([name, value]) => [name, one(value)]))];
  }));
}

/** The gate: at most 100 MiB over ten warmed Resets. `rows` are the counted Resets after the warm-up row `warm`. */
function resetMemory(warm, rows) {
  const unread = [warm, ...rows].filter(row => !Number.isFinite(row.lowest?.all)).length;
  if (unread || !rows.length) return {verdict: 'NOT MEASURED', growth: null, unread};
  const growth = growthOf(warm.lowest, rows), {perTen, error, worstTen} = growth.all;
  const verdict = perTen + 2 * error <= 100 && worstTen <= 100 ? 'PASS' : perTen - 2 * error > 100 ? 'FAIL' : 'NOT DECIDED';
  return {verdict, growth, unread};
}

module.exports = {warmedUp, resetMemory};
