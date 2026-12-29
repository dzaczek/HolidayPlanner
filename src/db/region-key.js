/**
 * Keys of the holiday templates in IndexedDB.
 * Region codes repeat between countries (BE = Bern and Berlin), so the country is part of the key.
 */
export function regionKey(country, region, language) {
  const key = `${(country || '').toUpperCase()}:${region}`;
  return language ? `${key}:${language}` : key;
}

/**
 * Template keys for a person. `own` is tried in order, the first key with data wins.
 * The municipality record is preferred: the copy saved on the person may be outdated.
 */
export function templateKeysFor(person, gemeinde) {
  const country = gemeinde?.country || person.country;
  const region = gemeinde?.canton || person.canton;
  const worker = regionKey(country, region);

  if (person.category === 'student') return { own: [person.gemeinde], worker };
  if (person.category !== 'school') return { own: [], worker };
  // Bilingual cantons (BE, VS) have a separate school calendar per language
  const own = gemeinde?.language ? [regionKey(country, region, gemeinde.language), worker] : [worker];
  return { own, worker };
}
