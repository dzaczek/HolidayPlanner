import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { regionKey, templateKeysFor } from '../../src/db/region-key.js';
import { rankMatches } from '../../src/persons/gemeinde-search.js';
import { expandDates } from '../../src/utils.js';

const SEED = new URL('../../src/db/seed/', import.meta.url);
const readJson = path => JSON.parse(readFileSync(new URL(path, SEED), 'utf8'));
const gemeinden = readJson('gemeinden.json');

// The time zone is fixed when node starts, so each one needs its own process.
function expandIn(tz, start, end) {
  const utils = new URL('../../src/utils.js', import.meta.url).href;
  const code = `import { expandDates } from ${JSON.stringify(utils)};
    process.stdout.write(JSON.stringify(expandDates('${start}', '${end}')));`;
  const env = { ...process.env, TZ: tz };
  return JSON.parse(execFileSync(process.execPath, ['--input-type=module', '-e', code], { env }));
}

for (const tz of ['UTC', 'Europe/Zurich', 'America/New_York', 'Pacific/Auckland']) {
  test(`a whole year expands to every day once in ${tz}`, () => {
    const days = expandIn(tz, '2028-01-01', '2028-12-31');
    assert.equal(days.length, 366);
    assert.equal(new Set(days).size, 366);
    assert.equal(days.at(-1), '2028-12-31');
  });
}

// Clocks go forward at midnight there, so 00:00 does not exist on one day of the range.
test('last day survives a clock change at midnight', () => {
  assert.equal(expandIn('America/Santiago', '2027-09-01', '2027-09-10').length, 10);
});

test('leap day', () => {
  assert.deepEqual(expandDates('2028-02-28', '2028-03-01'), ['2028-02-28', '2028-02-29', '2028-03-01']);
  assert.deepEqual(expandDates('2027-02-28', '2027-03-01'), ['2027-02-28', '2027-03-01']);
});

test('one-day and reversed ranges', () => {
  assert.deepEqual(expandDates('2027-05-01', '2027-05-01'), ['2027-05-01']);
  assert.deepEqual(expandDates('2027-05-02', '2027-05-01'), []);
});

/** Region keys that have holidays, the way loader.js builds them. */
function regionsWithData(kind, year) {
  const keys = new Set();
  for (const country of new Set(gemeinden.map(g => g.country))) {
    const file = `holidays/${country.toLowerCase()}/${kind}_${year}.json`;
    if (!existsSync(new URL(file, SEED))) continue;
    for (const e of readJson(file)) if (e.holidays.length) keys.add(regionKey(country, e.canton, e.language));
  }
  return keys;
}

function unresolved(list, year) {
  const school = regionsWithData('school', year);
  const workers = regionsWithData('workers', year);
  return list.filter(g => {
    // Only the municipality id is known, as for a person from a share link
    const { own, worker } = templateKeysFor({ category: 'school', gemeinde: g.id }, g);
    return !workers.has(worker) || !own.some(key => school.has(key));
  }).map(g => `${g.country} ${g.canton} ${g.name}`);
}

for (const year of [2027, 2028]) {
  test(`every municipality finds school and public holidays in ${year}`, () => {
    // GALAXY is demo data for 2026 only
    assert.deepEqual(unresolved(gemeinden.filter(g => g.country !== 'GALAXY'), year), []);
  });
}

test('Liechtenstein municipalities use its own calendar, not a canton', () => {
  const li = gemeinden.filter(g => g.country === 'CH' && g.canton === 'FL').map(g => g.name).sort();
  assert.deepEqual(li, ['Balzers', 'Eschen', 'Gamprin', 'Mauren', 'Planken', 'Ruggell', 'Schaan', 'Schellenberg', 'Triesen', 'Triesenberg', 'Vaduz']);
});

test('bilingual municipalities get the calendar of the canton', () => {
  const biel = gemeinden.find(g => g.country === 'CH' && g.canton === 'BE' && g.language === 'multiple');
  assert.ok(biel);
  const school = regionsWithData('school', 2027);
  const { own } = templateKeysFor({ category: 'school', gemeinde: biel.id }, biel);
  assert.equal(own.find(key => school.has(key)), 'CH:BE');
});

test('a deleted municipality falls back to the region saved on the person', () => {
  const person = { category: 'school', gemeinde: 'gone', canton: 'ZH', country: 'CH' };
  assert.deepEqual(templateKeysFor(person, undefined), { own: ['CH:ZH'], worker: 'CH:ZH' });
});

test('a person without any region does not match real data', () => {
  const { worker } = templateKeysFor({ category: 'worker', gemeinde: 'gone' }, undefined);
  assert.equal(regionsWithData('workers', 2027).has(worker), false);
});

test('search ignores accents, case and spaces around the query', () => {
  for (const [query, name] of [['zurich', 'Zürich'], ['  GENEVE ', 'Genève'], ['lodz', 'Łódź'], ['delemont', 'Delémont'], ['kocevje', 'Kočevje']]) {
    assert.equal(rankMatches(gemeinden, query, 30)[0]?.name, name, query);
  }
});

test('search finds hyphenated names when the hyphen is typed', () => {
  assert.equal(rankMatches(gemeinden, 'la chaux-de-fonds', 30)[0]?.name, 'La Chaux-de-Fonds');
});

test('search finds hyphenated names and ß typed the simple way', () => {
  assert.equal(rankMatches(gemeinden, 'la chaux de fonds', 30)[0]?.name, 'La Chaux-de-Fonds');
  assert.ok(rankMatches(gemeinden, 'giessen', 30).some(g => g.name.startsWith('Gießen')));
});
