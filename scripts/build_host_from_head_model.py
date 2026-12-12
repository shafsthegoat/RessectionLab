#!/usr/bin/env python3
"""Build a host study for the host rehearsal from a SuperSynth head model and the case's own source layers.

  build_host_from_head_model.py SPEC.json OUTPUT_DIR

SPEC.json (paths relative to the spec's folder unless absolute)::

  {"caseId": "...", "patientId": "...", "displayLabel": "...", "classification": "...",
   "license": "...", "sourceUrl": "...", "spacingMm": 1.2, "limitations": [...], "missingAnatomy": [...],
   "t1": "t1.nii.gz", "headLabels": "labels_1mm.nii.gz", "colourTable": "FreeSurferColorLUT.txt",
   "sourceLayers": [{"name": "lesion", "path": "lesion.nii.gz", "kind": "tumor",
                     "label": "Lesion · MODEL ESTIMATE (...)", "provenance": "...",
                     "sourceProvenance": "estimated" | "observed", "reviewStatus": "unreviewed",
                     "toHost": "flair-to-t1.json" | [[4x4]] | null, "threshold": null}]}

A ``toHost`` file holds ``{"matrix": 4x4, "direction": "source-RAS-mm-to-reference-RAS-mm"}``. The head model
and the T1 share one physical frame (SuperSynth runs on that T1). Writes OUTPUT_DIR/host.ressectionlab,
OUTPUT_DIR/host-conversion.json and OUTPUT_DIR/host-sources.json (for
``build_operative_source_surfaces.py --sources``). Then build the rehearsal scene with
``build_host_glioma_rehearsal.py OUTPUT_DIR/host.ressectionlab DIR``.

An unreviewed binary vesselFM estimate can declare ``"selection": "eden2020-intracranial-v1"``
to use the same protected intracranial estimate as the EDEN2020 CTRL host build.

A layer of a kind no rule covers is named in a HOST_CONVERSION_UNCLASSIFIED_LAYER refusal. Missing sources stay
missing: they are listed in the case's unknowns and missing anatomy, never filled in.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from resectionlab.imaging import save_case
from resectionlab.host_conversion import convert, host_sources


def _resolve(base, value):
    path = Path(value)
    return path if path.is_absolute() else base / path


def _matrix(base, value):
    if value is None:
        return None
    if isinstance(value, str):
        record = json.loads(_resolve(base, value).read_text())
        direction = record.get('direction', 'source-RAS-mm-to-reference-RAS-mm')
        if direction != 'source-RAS-mm-to-reference-RAS-mm':
            raise SystemExit(f'HOST_CONVERSION_TRANSFORM_DIRECTION: {value} declares {direction!r}')
        value = record['matrix']
    matrix = np.asarray(value, float)
    if matrix.shape != (4, 4) or not np.allclose(matrix[3], [0, 0, 0, 1]):
        raise SystemExit('HOST_CONVERSION_TRANSFORM_INVALID: toHost must be a 4x4 affine')
    return matrix


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('spec', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    base = args.spec.resolve().parent
    spec = json.loads(args.spec.read_text())
    if (args.output / 'host.ressectionlab').exists():
        parser.error(f'{args.output / "host.ressectionlab"} exists')
    layers = [{**row, 'path': _resolve(base, row['path']), 'toHost': _matrix(base, row.get('toHost')),
               **({'probabilityPath': _resolve(base, row['probabilityPath'])} if row.get('probabilityPath') else {}),
               **({'streamlinePath': _resolve(base, row['streamlinePath'])} if row.get('streamlinePath') else {})}
              for row in spec.get('sourceLayers', [])]
    started = time.perf_counter()
    case, receipt = convert(_resolve(base, spec['t1']), _resolve(base, spec['headLabels']),
                            _resolve(base, spec['colourTable']), case_id=spec['caseId'], source_layers=layers,
                            spacing_mm=float(spec.get('spacingMm', 1.2)), license=spec.get('license'),
                            source_url=spec.get('sourceUrl'), classification=spec['classification'],
                            display_label=spec['displayLabel'], limitations=spec.get('limitations', ()),
                            missing_anatomy=spec.get('missingAnatomy', ()), patient_id=spec.get('patientId'),
                            modality=spec.get('modality', 'T1'))
    args.output.mkdir(parents=True, exist_ok=True)
    host = save_case(case, args.output / 'host.ressectionlab')
    receipt['caseHash'] = case.semantic_hash
    receipt['seconds'] = round(time.perf_counter() - started, 1)
    (args.output / 'host-conversion.json').write_text(json.dumps(receipt, indent=1))
    sources = host_sources(receipt, host, args.output)
    print(json.dumps({'host': str(host), 'caseHash': case.semantic_hash, 'sources': str(sources),
                      'seconds': receipt['seconds'], 'shape': receipt['grid']['shape'],
                      'sourceLayers': [{k: row[k] for k in ('name', 'kind', 'provenance', 'hostVolumeMm3')}
                                       for row in receipt['sourceLayers']],
                      'missingAnatomy': receipt['missingAnatomy']}))


if __name__ == '__main__':
    main()
