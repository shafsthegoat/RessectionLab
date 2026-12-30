'use strict';
// The worlds of one Sandbox patient: sibling prepared starts found through their `prepared-start.json` receipts
// (docs/desktop-workflow.md, Sandbox › World). Nothing is scanned beyond the open start's parent folder.
const path = require('node:path');
const fs = require('node:fs/promises');

const RECEIPT = 'prepared-start.json';
const readReceipt = async dir => {
  try { const receipt = JSON.parse(await fs.readFile(path.join(dir, RECEIPT), 'utf8')); return receipt && receipt.schema === 'resectionlab.prepared-start.v1' ? receipt : null; }
  catch { return null; }
};
/** The world a receipt describes: the intact head (`kind: intact`) or the prepared exposure. */
const worldOf = receipt => receipt.kind === 'intact' || receipt.stage === 'intact_opening_planned' ? 'intact' : 'prepared';
/** The same patient and plan: one patient prefix in the folder name and one configuration digest (or the receipt's own `patientId`). */
const samePatient = (a, aDir, b, bDir) =>
  (a.patientId && b.patientId ? a.patientId === b.patientId : path.basename(aDir).split('-')[0] === path.basename(bDir).split('-')[0]) &&
  !!a.configurationDigest && a.configurationDigest === b.configurationDigest;
/** The start file of a folder: the receipt's `startFile`, else `intact-start` for an intact receipt, else the newest start that is not the editable one. */
async function startFile(dir, receipt) {
  const names = await fs.readdir(dir);
  const named = receipt.startFile || (worldOf(receipt) === 'intact' ? 'intact-start.ressectionlab' : null);
  if (named) return names.includes(named) ? path.join(dir, named) : null;
  const starts = [];
  for (const name of names.filter(n => n.endsWith('.ressectionlab') && !n.startsWith('editable-')))
    starts.push({name, at: (await fs.stat(path.join(dir, name))).mtimeMs});
  starts.sort((x, y) => y.at - x.at);
  return starts.length ? path.join(dir, starts[0].name) : null;
}
/** `{current, siblings: [{world, path}]}` for an open start file, or null when its folder has no receipt. */
async function findWorlds(openPath) {
  const dir = path.dirname(openPath), own = await readReceipt(dir);
  if (!own) return null;
  const found = [], parent = path.dirname(dir);
  for (const entry of await fs.readdir(parent, {withFileTypes: true})) {
    const other = path.join(parent, entry.name);
    if (!entry.isDirectory() || other === dir) continue;
    const receipt = await readReceipt(other);
    if (!receipt || !samePatient(own, dir, receipt, other) || worldOf(receipt) === worldOf(own)) continue;
    const file = await startFile(other, receipt);
    if (file) found.push({world: worldOf(receipt), path: file, sameCase: !!own.caseHash && receipt.caseHash === own.caseHash});
  }
  // Several builds of one patient may lie side by side: the caller keeps the last of each world, so the one made on this very case comes last.
  found.sort((a, b) => a.sameCase - b.sameCase);
  return {current: worldOf(own), siblings: found.map(({world, path: file}) => ({world, path: file}))};
}
module.exports = {findWorlds, worldOf};
