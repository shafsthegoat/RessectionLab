/** User Timing entries consumed by the hidden episode harness. Entry timestamps share the long-task clock. */
export type EpisodeFieldSpan = {
  episodeId?: string;
  revision?: number;
  family?: string | number;
  rows?: number;
  bytes?: number;
};

export function episodeFieldTimingEnabled() {
  return globalThis.document?.documentElement.dataset.episodeHarness !== undefined;
}

export function measureEpisodeField(stage: string, start: number, detail: EpisodeFieldSpan = {}) {
  if (!episodeFieldTimingEnabled()) return;
  const name = 'episode-field:' + stage;
  performance.measure(name, {start, end: performance.now(), detail});
  performance.clearMeasures(name);
}
