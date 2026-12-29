const fold = str => str.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/gi, 'd').replace(/ł/gi, 'l').replace(/ß/g, 'ss')
  .replace(/[-'’]/g, ' ').toLowerCase();

/** Municipalities matching the query: exact names first, then names starting with it, then the rest. */
export function rankMatches(gemeinden, query, limit) {
  const q = fold(query.trim());
  if (!q) return gemeinden.slice(0, limit);

  const ranked = [[], [], []];
  for (const g of gemeinden) {
    const name = fold(g.name);
    if (name === q) ranked[0].push(g);
    else if (name.startsWith(q)) ranked[1].push(g);
    else if (
      name.includes(q) ||
      fold(g.canton || '').includes(q) ||
      g.country?.toLowerCase().includes(q) ||
      g.plz?.some(p => p.startsWith(query.trim()))
    ) ranked[2].push(g);
  }
  return ranked.flat().slice(0, limit);
}
