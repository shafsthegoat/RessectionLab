/** Frozen-state studio only (the page carries `data-frozen-state`): source-surface worker results persist
 * across renderer reloads in IndexedDB, so a renderer-only edit does not re-mesh unchanged anatomy.
 *
 * Each result is keyed by the worker script URL and a SHA-256 of the complete request content. The production
 * bundle names the script by a content hash, so a change to the worker or anything it imports misses.
 * The engine partition reference, which the renderer sends once per worker and then names by a
 * session-local key, is hashed by content. A miss runs the real worker unchanged. In the dev server the
 * script URL carries no content hash, so the cache is off there. Ordinary app sessions never use it. */
const DB = 'rl-frozen-surface-cache', STORE = 'results', VERSION = 1;

export const surfaceCacheEnabled = (scriptUrl: string) =>
  typeof document !== 'undefined' && document.documentElement.dataset.frozenState !== undefined && /-[A-Za-z0-9_-]{8,}\.js($|\?)/.test(scriptUrl)
  && typeof indexedDB !== 'undefined' && typeof crypto?.subtle?.digest === 'function';

let database: Promise<IDBDatabase> | null = null;
function open() {
  database ??= new Promise((resolve, reject) => {
    const request = indexedDB.open(DB, VERSION);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  return database;
}
async function get(key: string): Promise<unknown> {
  const db = await open();
  return new Promise((resolve, reject) => { const r = db.transaction(STORE).objectStore(STORE).get(key); r.onsuccess = () => resolve(r.result); r.onerror = () => reject(r.error); });
}
async function put(key: string, value: unknown) {
  const db = await open();
  return new Promise<void>((resolve, reject) => { const t = db.transaction(STORE, 'readwrite'); t.objectStore(STORE).put(value, key); t.oncomplete = () => resolve(); t.onerror = () => reject(t.error); });
}

/** Content digest of a structured request: typed arrays by their bytes, everything else as sorted JSON. */
export async function requestDigest(value: unknown, scriptUrl: string): Promise<string> {
  const parts: Uint8Array[] = [new TextEncoder().encode(scriptUrl)];
  const describe = (v: unknown): unknown => {
    if (ArrayBuffer.isView(v)) { parts.push(new Uint8Array(v.buffer, v.byteOffset, v.byteLength)); return {array: v.constructor.name, n: v.byteLength}; }
    if (Array.isArray(v)) return v.map(describe);
    if (v && typeof v === 'object') return Object.fromEntries(Object.keys(v).sort().map(k => [k, describe((v as Record<string, unknown>)[k])]));
    return v;
  };
  parts.push(new TextEncoder().encode(JSON.stringify(describe(value))));
  const total = parts.reduce((n, p) => n + p.byteLength, 0), joined = new Uint8Array(total);
  let at = 0;
  for (const p of parts) { joined.set(p, at); at += p.byteLength; }
  return [...new Uint8Array(await crypto.subtle.digest('SHA-256', joined))].map(b => b.toString(16).padStart(2, '0')).join('');
}

/** Where results persist (IndexedDB in the app; a map in tests). */
export interface ResultStore {get(key: string): Promise<unknown>; put(key: string, value: unknown): Promise<void>}
const indexedStore: ResultStore = {get, put};

type Message = {name: string; requestGeneration?: number; partition?: {key?: string; reference?: unknown} | undefined; [k: string]: unknown};

/** A Worker stand-in that answers repeated requests from the persistent cache and forwards the rest. */
export class CachedSurfaceWorker {
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: ErrorEvent) => void) | null = null;
  readonly hits: string[] = [];
  private readonly references = new Map<string, {payload: unknown; digest: Promise<string>}>();
  private readonly sentReferences = new Set<string>();
  private readonly pending = new Map<string, string>();
  private readonly worker: Worker; private readonly scriptUrl: string; private readonly store: ResultStore;
  constructor(worker: Worker, scriptUrl: string, store: ResultStore = indexedStore) {
    this.worker = worker; this.scriptUrl = scriptUrl; this.store = store;
    worker.onmessage = event => {
      const data = event.data as Message, slot = `${data.name}/${data.requestGeneration ?? ''}`, key = this.pending.get(slot);
      if (key !== undefined) { this.pending.delete(slot); if (!data.error) void this.store.put(key, data).catch(() => {}); }
      this.onmessage?.(event);
    };
    worker.onerror = event => this.onerror?.(event);
  }
  postMessage(message: Message) {
    void this.answer(message).catch(() => this.forward(message, null));
  }
  terminate() { this.worker.terminate(); }
  private partitionDigest(message: Message) {
    const partition = message.partition;
    if (!partition?.key) return Promise.resolve(null);
    if (partition.reference !== undefined) this.references.set(partition.key, {payload: partition.reference, digest: requestDigest(partition.reference, 'reference')});
    return this.references.get(partition.key)?.digest ?? Promise.resolve('unknown-reference:' + partition.key);
  }
  private async answer(message: Message) {
    const referenceDigest = await this.partitionDigest(message);
    const {reference: _reference, key: _key, ...partition} = message.partition ?? {};
    const key = await requestDigest({...message, requestGeneration: undefined, partition: message.partition ? {...partition, reference: referenceDigest} : undefined}, this.scriptUrl);
    const cached = await this.store.get(key) as Message | undefined;
    if (cached) {
      this.hits.push(message.name);
      this.onmessage?.(new MessageEvent('message', {data: {...cached, name: message.name, requestGeneration: message.requestGeneration}}));
      return;
    }
    this.forward(message, key);
  }
  private forward(message: Message, key: string | null) {
    const partitionKey = message.partition?.key;
    // The real worker needs the partition reference once: attach it if an earlier hit carried it.
    if (partitionKey && message.partition?.reference === undefined && !this.sentReferences.has(partitionKey) && this.references.has(partitionKey))
      message = {...message, partition: {...message.partition, reference: this.references.get(partitionKey)!.payload}};
    if (partitionKey && message.partition?.reference !== undefined) this.sentReferences.add(partitionKey);
    if (key !== null) this.pending.set(`${message.name}/${message.requestGeneration ?? ''}`, key);
    this.worker.postMessage(message);
  }
}

type Job = {data: Record<string, unknown> & {jobId?: number}; transfer: Transferable[]};

/** The same cache for a stateful one-request-at-a-time worker (the modeled-surface worker keeps resident
 * layers and answers incremental requests against them). Each request is keyed by a chain digest over every
 * request this worker has received, so a key also names the worker's resident state. Hits are answered
 * from the cache. Before the first miss, the requests answered from the cache are replayed to the real
 * worker with their replies discarded, so its resident state matches what the renderer believes. */
export class CachedSequentialWorker {
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: ErrorEvent) => void) | null = null;
  hits = 0; misses = 0;
  private chain: Promise<string>;
  private skipped: Job[] = [];
  private discard = 0;
  private pendingKey: string | null = null;
  private readonly worker: Worker; private readonly store: ResultStore;
  constructor(worker: Worker, scriptUrl: string, store: ResultStore = indexedStore) {
    this.worker = worker; this.store = store;
    this.chain = Promise.resolve(scriptUrl);
    worker.onmessage = event => {
      if (this.discard > 0) { this.discard--; return; }
      const key = this.pendingKey; this.pendingKey = null;
      if (key && !(event.data as {error?: unknown}).error) void this.store.put(key, event.data).catch(() => {});
      this.onmessage?.(event);
    };
    worker.onerror = event => this.onerror?.(event);
  }
  /** Settles when every posted request has been answered from the cache or forwarded (for tests). */
  settled() { return this.chain.then(() => new Promise(resolve => setTimeout(resolve, 0))); }
  postMessage(data: Job['data'], transfer: Transferable[] = []) {
    const job = {data, transfer};
    const {jobId: _jobId, ...content} = data;
    this.chain = this.chain.then(previous => requestDigest({previous, content}, 'chain'));
    void this.chain.then(async key => {
      const cached = await this.store.get(key).catch(() => undefined) as Record<string, unknown> | undefined;
      if (cached) {
        this.hits++; this.skipped.push(job);
        this.onmessage?.(new MessageEvent('message', {data: {...cached, jobId: data.jobId}}));
        return;
      }
      this.misses++;
      for (const skipped of this.skipped) { this.discard++; this.worker.postMessage(skipped.data, skipped.transfer); }
      this.skipped = [];
      this.pendingKey = key;
      this.worker.postMessage(data, transfer);
    });
  }
  terminate() { this.worker.terminate(); }
}
