import test from 'node:test';
import assert from 'node:assert/strict';
import { regionKey, templateKeysFor } from '../../src/db/region-key.js';
import { rankMatches } from '../../src/persons/gemeinde-search.js';
import { expandDates } from '../../src/utils.js';

test('same region code in two countries gives two keys', () => {
  assert.notEqual(regionKey('CH', 'BE'), regionKey('DE', 'BE'));
  assert.equal(regionKey('ch', 'BE'), regionKey('CH', 'BE'));
});

test('municipality data wins over what was saved on the person', () => {
  const person = { category: 'worker', gemeinde: 'x', canton: 'OS', country: 'SI' };
  assert.deepEqual(templateKeysFor(person, { country: 'SI', canton: 'JV' }).worker, 'SI:JV');
  assert.deepEqual(templateKeysFor(person, undefined).worker, 'SI:OS');
});

test('pupils try the calendar of their language first, students use the university', () => {
  const g = { country: 'CH', canton: 'BE', language: 'fr' };
  assert.deepEqual(templateKeysFor({ category: 'school', gemeinde: '1' }, g).own, ['CH:BE:fr', 'CH:BE']);
  assert.deepEqual(templateKeysFor({ category: 'student', gemeinde: 'ch-uni-uzh' }, g).own, ['ch-uni-uzh']);
  assert.deepEqual(templateKeysFor({ category: 'worker', gemeinde: '1' }, g).own, []);
});

test('ranges across the end of daylight saving time keep their last day', () => {
  const days = expandDates('2027-10-23', '2027-11-07');
  assert.equal(days.length, 16);
  assert.equal(days.at(-1), '2027-11-07');
});

test('search puts exact names first and ignores accents', () => {
  const list = [
    { name: 'Nisdorf', country: 'DE', plz: [] },
    { name: 'Tennis', country: 'DE', plz: [] },
    { name: 'Niš', country: 'RS', plz: ['18000'] },
  ];
  assert.equal(rankMatches(list, 'nis', 30)[0].name, 'Niš');
  assert.equal(rankMatches(list, '180', 30)[0].name, 'Niš');
  assert.equal(rankMatches(list, '', 2).length, 2);
});
