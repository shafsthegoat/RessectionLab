'use strict';

// G19. Only query the visible operative triangles. Do not change layers, pose a
// tool, move the camera or rely on the name of an object that had no pick.
function sample(points, origin) {
  function probe(query) {
    let answer = null;
    document.dispatchEvent(new CustomEvent('operative-surface-probe', {detail: {...query, reply: v => { answer = v; }}}));
    return answer;
  }
  return points.map(row => {
    if (!origin) return probe({kind: 'along', origin: row.origin, direction: row.direction});
    const [x, y] = row;
    const point = probe({kind: 'under', x, y});
    if (!point) return {pixel: row, ras: null, hit: null};
    const v = point.map((p, i) => p - origin[i]), d = Math.hypot(...v);
    const hit = probe({kind: 'along', origin, direction: v.map(p => p / d)});
    return {pixel: row, ras: point, hit};
  });
}

async function agreement(a) {
  const {rays} = a.options;
  if (!Array.isArray(rays) || !rays.length) throw Error('Agreement needs registered RAS+ rays');
  const field = await a.field(), camera = await a.camera(), n = 88;
  const pixels = Array.from({length: n * n}, (_, k) => [
    Math.round(field.left + field.w * (k % n + .5) / n),
    Math.round(field.top + field.h * (Math.floor(k / n) + .5) / n)
  ]);
  await a.step('Working view before the probes', {field, camera, n}, 'agreement-start');
  const read = async (rows, origin) => {
    const results = [];
    for (let i = 0; i < rows.length; i += 128) {
      const got = await a.js(`(${sample})(${a.q(rows.slice(i, i + 128))},${a.q(origin)})`);
      results.push(...got);
    }
    return results;
  };
  const registered = await read(rays, null);
  const grid = await read(pixels, camera.position);
  const end = await a.camera();
  for (const k of ['position', 'target', 'right', 'up', 'forward', 'fov', 'rect']) {
    // Repeated normalizations of a fixed basis accumulate round-off.
    // Allow floating-point drift only (1e-9 mm at the camera).
    if (camera[k] === undefined && end[k] === undefined) continue;
    const start = [camera[k]].flat(), finish = [end[k]].flat();
    if (start.length !== finish.length || !start.every((v, i) =>
      Math.abs(v - finish[i]) <= 1e-9)) {
      throw Error('Camera moved during agreement probes (' + k + ' ' + start + ' to ' + finish + ')');
    }
  }
  a.out.agreement = {field, camera, n, grid, registered};
}

module.exports = {agreement, sample};
