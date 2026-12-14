/**
 * Pairs each item with a React key derived from its content instead of its array index.
 * Items that share a base key get an occurrence suffix ("#1", "#2", ...), so keys stay unique
 * and an item keeps its key when other items are filtered out.
 */
export function withStableKeys<T>(
  items: readonly T[],
  baseKey: (item: T) => string,
): { item: T; key: string }[] {
  const seen = new Map<string, number>();
  return items.map((item) => {
    const base = baseKey(item);
    const n = seen.get(base) ?? 0;
    seen.set(base, n + 1);
    return { item, key: n === 0 ? base : `${base}#${n}` };
  });
}
