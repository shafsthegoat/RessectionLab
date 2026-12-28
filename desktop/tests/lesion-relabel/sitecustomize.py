"""Test only: the same case with another lesion mask on its way to the window.

`verify-live-practice.cjs --lesion-mask emptied|shifted` puts this folder first on the engine's import path. The engine keeps the true labels, so
tissue, motion and contact are those of the real case; only the label arrays sent for display change. Whatever then differs in a picture was drawn
from the lesion label. The union of the brain's labels is the same in all three, as the scan's own window is taken over it.
  emptied  no lesion: its cells take the label of the nearest other brain cell
  shifted  the lesion mask moved eight cells along the first axis within the brain; the cells it leaves take the nearest label
"""
import builtins
import json
import os

MODE = os.environ.get('RESECTIONLAB_TEST_LESION_MASK')


def relabelled(masks, kinds, mode, by=8):
    """`masks` by name (bool), `kinds` by name: 'lesion', 'brain' or None. Returns new masks of the same union."""
    import numpy as np
    from scipy import ndimage
    lesion, brain = [[n for n in masks if kinds.get(n) == k] for k in ('lesion', 'brain')]
    if not lesion or not brain:
        raise ValueError('The case has no lesion label or no other brain label to exchange it with')
    names = brain + lesion
    label = np.zeros(next(iter(masks.values())).shape, np.int16)
    for i, name in enumerate(names):
        label[np.asarray(masks[name], bool)] = i + 1
    ill = label > len(brain)
    healthy = np.where(ill, 0, label)
    nearest = ndimage.distance_transform_edt(healthy == 0, return_distances=False, return_indices=True)
    out = np.where(ill, healthy[tuple(nearest)], label)
    if mode == 'shifted':
        moved = np.zeros_like(label)
        moved[by:] = np.where(ill, label, 0)[:-by]
        out = np.where((moved > 0) & (label > 0), moved, out)
    elif mode != 'emptied':
        raise ValueError('emptied or shifted')
    return {name: out == i + 1 for i, name in enumerate(names)}


def _wrap(session):
    held = session._install_case

    def install(self, case, *args, **options):
        import numpy as np
        reply = held(self, case, *args, **options)
        layers = (case.metadata or {}).get('anatomy_layers') or {}
        def kind(name):
            row = layers.get(name) or {}
            words = f"{row.get('kind', '')} {name}".lower()
            return 'lesion' if 'tumo' in words else 'brain' if any(w in words for w in ('cortex', 'white', 'gray matter', 'grey matter')) else None
        masks = {name: np.asarray(mask, bool) for name, mask in case.compartments.items()}
        new = relabelled(masks, {name: kind(name) for name in masks}, MODE)
        changed = 0
        for row in reply['compartments']:
            if row['name'] in new:
                changed += int((new[row['name']] != masks[row['name']]).sum())
                row['array'] = row['sourceArray'] = self.transfers.array(new[row['name']], 'uint8')
                row['volumeMm3'] = float(np.count_nonzero(new[row['name']]) * case.voxel_volume_mm3)   # the window checks it against the array
        with open(os.environ['RESECTIONLAB_TEST_LESION_MASK_RECEIPT'], 'w') as out:
            json.dump({'mask': MODE, 'labelEntriesChanged': changed}, out)
        return reply

    session._install_case = install


if MODE:
    # The bridge must stay the `-m` entry point it is in the app, so its class is wrapped as it is made.
    _build = builtins.__build_class__

    def build(function, name, *bases, **options):
        made = _build(function, name, *bases, **options)
        if name == 'BridgeSession' and made.__module__ in ('__main__', 'resectionlab.desktop_bridge'):
            _wrap(made)
        return made
    builtins.__build_class__ = build
