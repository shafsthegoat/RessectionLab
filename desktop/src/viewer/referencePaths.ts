/** Paths that are read at each use and keep nothing of what they drew. A hidden measurement may change them while it runs
 * (`scripts/realtime_compare.py`); every other path is fixed at launch. */
export const SWITCHABLE = ['native-draw-hidden', 'native-draw-order', 'native-late-flush', 'native-full-redraw', 'native-unit-redraw',
  'native-timer-only', 'native-fence-timer', 'native-request-again', 'native-draw-before-input', 'native-exact-view'] as const;
let switched: readonly string[] | undefined;
export function switchReferencePaths(names: readonly string[]) {
  const fixed = names.filter(name => !(SWITCHABLE as readonly string[]).includes(name));
  if (fixed.length) throw new Error('Fixed at launch: ' + fixed.join());
  switched = names.length ? [...names] : undefined;
}

/** Node viewer tests have no preload. */
export function useReference(name: string): boolean {
  if (switched?.includes(name)) return true;
  if (typeof window !== 'undefined') return !!window.resectionApi?.viewerReferencePaths?.includes(name);
  const node = globalThis as { process?: { env?: Record<string, string | undefined> } };
  return !!node.process?.env?.RESECTIONLAB_REFERENCE_PATHS?.split(',').some(path => path.trim() === name);
}

export function nativeFirstSurface(): boolean {
  return useReference('native-first-surface') && !useReference('native-worker-first');
}
