import type {ViewerVolume} from './contracts';

type Layer = ViewerVolume['compartments'][number];
interface Snapshot {
  readonly id: number;
  readonly owner: Uint16Array;
  readonly changes: ReadonlyMap<number, number>;
  dense?: Uint8Array;
}
const masks = new WeakMap<Layer, Snapshot>();

/** A native field unit supplies the complete overlay on the original owner
 * grid. Do not retain a predecessor layer, or allocate a patient-sized raster
 * just to update a few texels. Dense consumers still receive one private
 * Uint8Array per changed mask, independent of cache eviction or later edits. */
export function nativeMask(layer: Layer, id: number, owner: Uint16Array, changes: ReadonlyMap<number, number>): Layer {
  const snapshot: Snapshot = {id, owner, changes};
  masks.set(layer, snapshot);
  Object.defineProperty(layer, 'mask', {
    enumerable: true, configurable: true,
    get() {
      if (!snapshot.dense) {
        const mask = new Uint8Array(owner.length);
        for (let i = 0; i < mask.length; i++) mask[i] = Number(owner[i] === id);
        for (const [index, value] of changes) mask[index] = Number(value === id);
        snapshot.dense = mask;
      }
      return snapshot.dense;
    },
  });
  return layer;
}

export function maskCell(layer: Layer, index: number): number {
  const row = masks.get(layer);
  if (!row) return layer.mask[index];
  if (row.dense) return row.dense[index];
  return Number((row.changes.get(index) ?? row.owner[index]) === row.id);
}

/** Metadata changes do not read a lazy mask or break its identity. */
export function withLayerFields(layer: Layer, fields: Partial<Omit<Layer, 'mask'>>): Layer {
  const row = masks.get(layer);
  if (!row) return {...layer, ...fields};
  const next = Object.defineProperties({}, Object.getOwnPropertyDescriptors(layer)) as Layer;
  Object.assign(next, fields);
  masks.set(next, row);
  return next;
}
