'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

// A hidden driver may choose only a place a user could see: every surface pick it makes along a view ray first asks what is drawn over the pixel
// (the app's 'cover' probe, viewer/drawnCover.ts). Rays that are not view rays choose no place: along a tool's shaft, or asking what hides a point.
const NOT_A_VIEW_PICK = {'live-sandbox-session.cjs': ['(${q(origins)}).map'], 'live-sandbox-access.cjs': ['const alongRay ='], 'live-sandbox-bring.cjs': [], 'live-sandbox-two-hand.cjs': [], 'live-sandbox-sweep.cjs': []};

test('every view pick in the Sandbox drivers asks what covers the pixel before it takes the surface', () => {
  for (const [file, exempt] of Object.entries(NOT_A_VIEW_PICK)) {
    const source = fs.readFileSync(path.join(__dirname, file), 'utf8');
    for (const match of source.matchAll(/kind:'(under|along)'/g)) {
      const before = source.slice(Math.max(0, match.index - 750), match.index);
      if (exempt.some(mark => before.slice(-320).includes(mark))) continue;
      assert.ok(/kind:'cover'|coverAt\(/.test(before), `${file}:${source.slice(0, match.index).split('\n').length} picks without asking what covers the pixel`);
    }
  }
});
