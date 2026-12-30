import type {ViewerVolume} from './contracts';

type Layer = ViewerVolume['compartments'][number];
interface Snapshot {
  readonly id: number;
  readonly owner: Uint16Array;
  readonly changes: ReadonlyMap<number, number>;
  dense?: Uint8Array;
  /** A dense mask of an earlier state and the cells that differ from it: copied instead of read from every owner. */
  seed?: {mask: Uint8Array; cells: readonly number[]};
}
const masks = new WeakMap<Layer, Snapshot>();

/** An immutable overlay that shares its large base with the states before it. */
export class LayeredChanges implements ReadonlyMap<number, number> {
  private readonly base: ReadonlyMap<number, number>;
  readonly extra: ReadonlyMap<number, number>;
  readonly size: number;
  /** `extra` holds only keys the base does not. */
  constructor(base: ReadonlyMap<number, number>, extra: ReadonlyMap<number, number>) {
    this.base = base; this.extra = extra; this.size = base.size + extra.size;
  }
  static add(changes: ReadonlyMap<number, number>, added: readonly (readonly [number, number])[]) {
    if (!added.length && changes instanceof LayeredChanges) return changes;
    const base = changes instanceof LayeredChanges ? changes.base : changes;
    const extra = new Map(changes instanceof LayeredChanges ? changes.extra : undefined);
    for (const [key, value] of added) extra.set(key, value);
    return new LayeredChanges(base, extra);
  }
  get(key: number) { return this.extra.get(key) ?? this.base.get(key); }
  has(key: number) { return this.extra.has(key) || this.base.has(key); }
  *entries(): Generator<[number, number], undefined> { yield* this.base; yield* this.extra; return undefined; }
  *keys(): Generator<number, undefined> { yield* this.base.keys(); yield* this.extra.keys(); return undefined; }
  *values(): Generator<number, undefined> { yield* this.base.values(); yield* this.extra.values(); return undefined; }
  [Symbol.iterator]() { return this.entries(); }
  forEach(visit: (value: number, key: number, map: ReadonlyMap<number, number>) => void) { for (const [key, value] of this) visit(value, key, this); }
}

/** A native field unit supplies the complete overlay on the original owner
 * grid. Do not retain a predecessor layer, or allocate a patient-sized raster
 * just to update a few texels. Dense consumers still receive one private
 * Uint8Array per changed mask, independent of cache eviction or later edits. */
export function nativeMask(layer: Layer, id: number, owner: Uint16Array, changes: ReadonlyMap<number, number>,
  follows?: {layer: Layer; cells: readonly number[]}): Layer {
  const prior = follows && masks.get(follows.layer);
  const seed = !follows ? undefined : !prior ? {mask: follows.layer.mask, cells: follows.cells} :
    prior.dense ? {mask: prior.dense, cells: follows.cells} :
    prior.seed && {mask: prior.seed.mask, cells: [...prior.seed.cells, ...follows.cells]};
  const snapshot: Snapshot = {id, owner, changes, seed};
  masks.set(layer, snapshot);
  Object.defineProperty(layer, 'mask', {
    enumerable: true, configurable: true,
    get() {
      if (!snapshot.dense) {
        const mask = snapshot.seed?.mask.slice() ?? new Uint8Array(owner.length);
        if (snapshot.seed) for (const index of snapshot.seed.cells) mask[index] = Number((changes.get(index) ?? owner[index]) === id);
        else {
          for (let i = 0; i < mask.length; i++) mask[i] = Number(owner[i] === id);
          for (const [index, value] of changes) mask[index] = Number(value === id);
        }
        snapshot.dense = mask;
        snapshot.seed = undefined;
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
