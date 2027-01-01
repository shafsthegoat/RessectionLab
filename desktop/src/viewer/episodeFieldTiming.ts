/** Spans for the hidden episode harness (`fieldStages`), on the clock of its frames and long tasks. */
export type EpisodeFieldSpan = {
  episodeId?: string;
  revision?: number;
  family?: string | number;
  rows?: number;
  changedTiles?: number;
  patchVertices?: number;
  bytes?: number;
  serial?: number;
  gpuBusy?: boolean;
  rendering?: boolean;
  queuedRaf?: boolean;
  workerMs?: number;
  probePath?: string;
  candidates?: number;
  sampleRevision?: number;
  /** Rows whose value differs from the prior unit's (deformation overlay, A12). */
  changed?: number;
};

// Only the hidden scheduler trace enables the extra callback and ray samples.
export function tracingPage() {
  return (globalThis as {__tracePageOccupancy?: boolean}).__tracePageOccupancy === true;
}

export function episodeFieldTimingEnabled() {
  return globalThis.document?.documentElement?.dataset?.episodeHarness !== undefined;
}

export function measureEpisodeField(stage: string, start: number, detail: EpisodeFieldSpan = {}) {
  if (!episodeFieldTimingEnabled()) return;
  (globalThis as {__episodeHarness?: {fieldStages: object[]}}).__episodeHarness?.fieldStages.push({stage, at: start, ms: performance.now() - start, ...detail});
}

/** Time driver submission of uploads in the hidden verifier using the same clock as its frame and task spans. */
export function traceEpisodeUploads(gl: WebGLRenderingContext, detail: () => EpisodeFieldSpan) {
  const restore: Array<() => void> = [];
  for (const name of ['bufferData', 'bufferSubData', 'texImage2D', 'texSubImage2D', 'texImage3D', 'texSubImage3D']) {
    const original = Reflect.get(gl, name);
    if (typeof original !== 'function') continue;
    const own = Object.getOwnPropertyDescriptor(gl, name);
    const tracked = (...args: unknown[]) => {
      const started = performance.now();
      const value = Reflect.apply(original, gl, args);
      if (performance.now() - started >= .1) measureEpisodeField('gl-' + name, started, detail());
      return value;
    };
    if (Reflect.set(gl, name, tracked)) restore.push(() => {
      if (own) Object.defineProperty(gl, name, own);
      else Reflect.deleteProperty(gl, name);
    });
  }
  return () => { for (const reset of restore) reset(); };
}
