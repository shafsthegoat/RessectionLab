'use strict';
// Frozen recorded display state: the exact bridge replies a renderer consumed for one recorded surgical
// state, stored so the production renderer can draw that state again with no replay and no engine.
//
// Bundle layout (schema below):
//   manifest.json   identity (caseHash, sceneId, stateId, position, branchId, implementation fingerprint),
//                   provenance, and `replies`: [{key, op, args, events}] where `events` are the bridge's own
//                   JSON-line messages for that request without their `id` ('started', 'progress', terminal).
//   assets/<sha256> binary transfer arrays named by content hash. In a reply a transfer descriptor
//                   {path, dtype, shape, byteLength, sha256, ...} is stored with `path` replaced by
//                   {"$frozenAsset": <sha256>}; the stand-in bridge writes the file back into its own transfer
//                   directory and restores `path` before replying.
//   case.ressectionlab  a stub so the app's "open case" path exists; it holds no case data.
// A frozen state is NOT replay-verified: it proves nothing about changed physics or engine code.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

const SCHEMA = 'resectionlab.frozen-display-state.v1';
const LABEL = 'Frozen recorded state · not replay-verified';
// Request fields that name a local file or a transport detail, not the state asked for.
// `viewBase` names the view a live client already holds (a delta base); a frozen state always answers the full view.
const VOLATILE_ARGS = new Set(['path', 'casePath', 'requestId', 'workingRoot', 'viewBase']);
// Commands and operations that would change the engine state: a frozen state refuses them.
const MUTATING_COMMANDS = new Set(['step', 'preview', 'undo', 'redo', 'practice', 'commit', 'save', 'selectScene', 'generatePreparations',
  'importSurgicalScene', 'createSurgicalFixture', 'prepareSurgicalEnvironment', 'branch', 'selectBranch', 'reset', 'abandon']);
const MUTATING_OPERATIONS = new Set(['saveCase', 'anatomyCreate', 'anatomyEdit', 'anatomyRegister', 'anatomyReconstruct', 'anatomyPrepare',
  'anatomySavePackage', 'anatomySaveView', 'anatomyImport', 'anatomyImportBatch', 'importNifti', 'importDisplaySeries', 'importDiagnosticLayer',
  'importStructuralEvidence', 'trainPatient', 'nativeTraining', 'exportCandidate', 'createRehearsal', 'stepRehearsal',
  'executeDevelopmentEpisode', 'executePersistentPassiveEpisode', 'executePublicContactFamilyEpisode', 'executePublicSurfaceContactEpisode']);

function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === 'object') return Object.fromEntries(Object.keys(value).sort().map(k => [k, canonical(value[k])]));
  return value;
}

/** The lookup key of a request: its operation and arguments without volatile fields, keys sorted. */
function requestKey(op, args = {}) {
  const kept = Object.fromEntries(Object.entries(args ?? {}).filter(([k]) => !VOLATILE_ARGS.has(k)));
  return JSON.stringify([op, canonical(kept)]);
}

function isDescriptor(value) {
  return !!value && typeof value === 'object' && !Array.isArray(value) && typeof value.path === 'string' && 'dtype' in value && 'byteLength' in value;
}

/** Deep copy `value`, replacing each transfer descriptor's path by its content hash (`store(path) -> sha256`). */
function freezeValue(value, store) {
  if (Array.isArray(value)) return value.map(v => freezeValue(v, store));
  if (isDescriptor(value)) {
    const {path: file, ...rest} = value;
    return {...rest, path: {$frozenAsset: store(file)}};
  }
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, freezeValue(v, store)]));
  return value;
}

/** Deep copy `value`, restoring each frozen descriptor's path (`restore(sha256) -> path`). */
function thawValue(value, restore) {
  if (Array.isArray(value)) return value.map(v => thawValue(v, restore));
  if (value && typeof value === 'object') {
    if (value.path && typeof value.path === 'object' && typeof value.path.$frozenAsset === 'string')
      return {...Object.fromEntries(Object.entries(value).map(([k, v]) => [k, k === 'path' ? v : thawValue(v, restore)])), path: restore(value.path.$frozenAsset)};
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, thawValue(v, restore)]));
  }
  return value;
}

/** Copy a transfer file into the bundle's asset store by content hash; returns the hash. */
function storeAsset(bundle, file) {
  const bytes = fs.readFileSync(file);
  const sha = crypto.createHash('sha256').update(bytes).digest('hex');
  const target = path.join(bundle, 'assets', sha);
  if (!fs.existsSync(target)) { fs.mkdirSync(path.dirname(target), {recursive: true}); fs.writeFileSync(target, bytes); }
  return sha;
}

function readManifest(bundle) {
  const manifest = JSON.parse(fs.readFileSync(path.join(bundle, 'manifest.json'), 'utf8'));
  if (manifest.schema !== SCHEMA) throw new Error(`Not a frozen display state (${manifest.schema})`);
  for (const key of ['caseHash', 'stateId', 'position', 'provenance', 'replies']) if (manifest[key] === undefined) throw new Error('Frozen state lacks ' + key);
  return manifest;
}

/** Write a bundle from recorded replies ({op, args, events}); events still carry live transfer paths. */
function writeBundle(bundle, identity, replies) {
  fs.mkdirSync(bundle, {recursive: true});
  const byKey = new Map();
  for (const reply of replies) {
    // Progress events belong to the recorded replay, not to the state: only the outcome is kept.
    const events = reply.events.filter(e => e.event !== 'progress').map(({id: _id, ...event}) => freezeValue(event, file => storeAsset(bundle, file)));
    // A later identical request (same key) replaces an earlier one: the renderer sees the latest answer.
    byKey.set(requestKey(reply.op, reply.args), {key: requestKey(reply.op, reply.args), op: reply.op, args: canonical(reply.args), events});
  }
  const manifest = {schema: SCHEMA, label: LABEL, ...identity, replies: [...byKey.values()]};
  fs.writeFileSync(path.join(bundle, 'manifest.json'), JSON.stringify(manifest) + '\n');
  fs.writeFileSync(path.join(bundle, 'case.ressectionlab'), 'frozen display state stub; see manifest.json\n');
  return manifest;
}

/** Whether a request would change engine state (refused by a frozen state). */
function mutates(op, args = {}) {
  if (MUTATING_OPERATIONS.has(op)) return true;
  return op === 'surgicalRehearsal' && MUTATING_COMMANDS.has(args?.command ?? 'inspect');
}

module.exports = {SCHEMA, LABEL, VOLATILE_ARGS, requestKey, freezeValue, thawValue, storeAsset, readManifest, writeBundle, mutates, canonical};
