'use strict';
// What a hand card's line says of a stop, for the hidden Sandbox drivers, which go by the card's words. A stop whose force the engine does not
// resolve is a stop: it is never read as zero, and it is no number either.

/** `{kind: 'force', n}` (N, as written; "<0.001 N" is its bound), `{kind: 'unresolved'}`, or `{kind: 'none'}` where the line says no stop. */
function cardStop(text) {
  const stop = /stopped on [^·]*(?:· (?:<?([\d.]+) N|(force unknown)))?/i.exec(text ?? '');
  if (!stop) return {kind: 'none'};
  return stop[1] === undefined ? {kind: 'unresolved'} : {kind: 'force', n: Number(stop[1])};
}
/** Whether the card says a stop to act on: by at least `n` newtons, or by a force it cannot give. */
const stopsAt = (text, n) => { const stop = cardStop(text); return stop.kind === 'unresolved' || stop.kind === 'force' && stop.n >= n; };

module.exports = {cardStop, stopsAt};
