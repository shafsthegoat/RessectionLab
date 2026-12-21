/** Desktop differential paths are fixed at launch. Node viewer tests have no preload. */
export function useReference(name: string): boolean {
  if (typeof window !== 'undefined') return !!window.resectionApi?.viewerReferencePaths?.includes(name);
  const node = globalThis as { process?: { env?: Record<string, string | undefined> } };
  return !!node.process?.env?.RESECTIONLAB_REFERENCE_PATHS?.split(',').some(path => path.trim() === name);
}

export function nativeFirstSurface(): boolean {
  return useReference('native-first-surface') && !useReference('native-worker-first');
}
