/** Incremental admission of accepted engine states (display only).
 *
 * The bridge's field-level delta (`view.changedFields`, the top-level view fields that differ from the
 * previous accepted state of the same branch; unchanged fields kept as the same objects) lets a layer skip
 * work whose inputs did not change. Without `changedFields` (a full reply, a seek, a reopen, tests that mutate
 * a view in place) every layer runs: identity alone is never trusted. */
export function unchangedFields(view: object, fields: readonly string[]) {
  const changed = (view as {changedFields?: unknown}).changedFields;
  return Array.isArray(changed) && fields.every(field => !changed.includes(field));
}
