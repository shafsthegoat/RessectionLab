'use strict';
// What a hand card's line says of a stop and of what is touched, for the hidden Sandbox drivers, which go by the card's words. A stop whose force
// the engine does not resolve is a stop: it is never read as zero, and it is no number either.

/** `{kind: 'force', n}` (N, as written; "<0.001 N" is its bound), `{kind: 'unresolved'}`, or `{kind: 'none'}` where the line says no stop. */
function cardStop(text) {
  const stop = /stopped on [^·]*(?:· (?:<?([\d.]+) N|(force unknown)))?/i.exec(text ?? '');
  if (!stop) return {kind: 'none'};
  return stop[1] === undefined ? {kind: 'unresolved'} : {kind: 'force', n: Number(stop[1])};
}
/** Whether the card says a stop to act on: by at least `n` newtons, or by a force it cannot give. */
const stopsAt = (text, n) => { const stop = cardStop(text); return stop.kind === 'unresolved' || stop.kind === 'force' && stop.n >= n; };

/** The word the card has for a contact of the touching query: an instrument by the query's kind, a stiff body by its class. */
const contactWord = c => c.kind === 'tool' ? /instrument/ : /vein|artery|angiography|vessel/i.test(c.what) ? new RegExp(`${/vein|artery/i.exec(c.what)?.[0] ?? 'vein|artery'}|vessel`, 'i')
  : /bone|diploe/i.test(c.what) ? /bone/ : /dura/i.test(c.what) ? /dura/ : /scalp|galea|subcutaneous|head tissue/i.test(c.what) ? /scalp/ : /stiff tissue/;

/** Whether a card's contact line (the hand's depth or touching line, no other) names one of `contacts` at its own end, tip or shaft. The card
 * names instruments and stiff bodies from the tick and no soft tissue: with only soft contacts there is nothing it could name (null). */
function cardNamesContact(line, contacts) {
  const observable = (contacts ?? []).filter(c => c.kind !== 'soft' && (c.part === 'tip' || c.part === 'shaft'));
  if (!observable.length) return null;
  const said = {tip: [], shaft: []};
  for (const [, sentence] of String(line ?? '').matchAll(/(?:touching|stopped on) ([^·]*)/gi)) for (const phrase of sentence.split(', ')) {
    const [, what, where] = /^(.*?) (at the tip and against the shaft|at the tip|against the shaft)$/.exec(phrase.trim()) ?? [];
    if (where?.includes('tip')) said.tip.push(what);
    if (where?.includes('shaft')) said.shaft.push(what);
  }
  return observable.some(c => said[c.part].some(what => contactWord(c).test(what)));
}

module.exports = {cardStop, stopsAt, cardNamesContact};
