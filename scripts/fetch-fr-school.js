#!/usr/bin/env node
/**
 * fetch-fr-school.js
 * Fetches French school zone calendars (A, B, C) from the Ministry of Education
 * API and writes src/db/seed/holidays/fr/school_YEAR.json
 *
 * Usage:
 *   node scripts/fetch-fr-school.js 2028     # academic year 2028-2029 → school_2028.json
 *   node scripts/fetch-fr-school.js 2028 2029
 *
 * Breaks the ministry has not published yet are estimated and marked "provisional".
 *
 * NOTE: The API provides data for the academic year YEAR/YEAR+1.
 *       The output file is named school_YEAR.json and covers the CALENDAR year YEAR
 *       (Christmas ending in Jan YEAR through Christmas starting in Dec YEAR).
 *
 * Source:
 *   https://data.education.gouv.fr/api/explore/v2.1/catalog/datasets/fr-en-calendrier-scolaire/records
 */

import { writeFileSync, mkdirSync } from 'fs';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const OUT_DIR = join(__dirname, '../src/db/seed/holidays/fr');

const API_BASE = 'https://data.education.gouv.fr/api/explore/v2.1/catalog/datasets/fr-en-calendrier-scolaire/records';

// Map API description → our i18n name object
const VACATION_NAMES = {
  "Vacances de la Toussaint": { fr: 'Vacances de la Toussaint', de: 'Herbstferien',       en: "All Saints' holidays" },
  "Vacances de Noël":         { fr: 'Vacances de Noël',         de: 'Weihnachtsferien',   en: 'Christmas holidays' },
  "Vacances d'Hiver":         { fr: "Vacances d'Hiver",         de: 'Winterferien',       en: 'Winter holidays' },
  "Vacances d'hiver":         { fr: "Vacances d'Hiver",         de: 'Winterferien',       en: 'Winter holidays' },
  "Vacances de Printemps":    { fr: 'Vacances de Printemps',    de: 'Frühlingsferien',    en: 'Spring holidays' },
  "Vacances de printemps":    { fr: 'Vacances de Printemps',    de: 'Frühlingsferien',    en: 'Spring holidays' },
  "Pont de l'Ascension":      { fr: "Pont de l'Ascension",      de: 'Brückentag Himmelfahrt', en: 'Ascension bridge' },
  "Vacances d'Été":           { fr: "Vacances d'Été",           de: 'Sommerferien',       en: 'Summer holidays' },
  "Vacances d'été":           { fr: "Vacances d'Été",           de: 'Sommerferien',       en: 'Summer holidays' },
  "Début des vacances d'été": { fr: "Vacances d'Été",           de: 'Sommerferien',       en: 'Summer holidays' },
  "Début des Vacances d'Été": { fr: "Vacances d'Été",           de: 'Sommerferien',       en: 'Summer holidays' },
};

// The API returns Paris midnight as UTC, e.g. "2026-02-06T23:00:00+00:00" = 2026-02-07
const parisDate = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Paris' });

function addDays(isoDate, n) {
  const d = new Date(`${isoDate}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
const dayBefore = isoDate => addDays(isoDate, -1);
const dayAfter = isoDate => addDays(isoDate, 1);

async function fetchZone(academicYear, zone) {
  const where = `annee_scolaire="${academicYear}" AND zones="Zone ${zone}"`;
  const records = [];
  // One record per académie and period, more than one page per zone
  for (let offset = 0, total = 1; offset < total; offset += 100) {
    const url = `${API_BASE}?limit=100&offset=${offset}&where=${encodeURIComponent(where)}&order_by=start_date`;
    const res = await fetch(url);
    if (!res.ok) throw new Error(`HTTP ${res.status} fetching Zone ${zone} for ${academicYear}`);
    const json = await res.json();
    total = json.total_count;
    records.push(...json.results);
  }
  return records;
}

function recordsToHolidays(records) {
  const holidays = new Map();

  for (const r of records) {
    if (r.population === 'Enseignants') continue; // teachers go back a day earlier than pupils
    const desc = r.description?.trim() ?? '';
    const name = VACATION_NAMES[desc] ?? { fr: desc, de: desc, en: desc };
    const isPont = desc.toLowerCase().includes('ascension');
    const start = parisDate.format(new Date(r.start_date));
    const resume = parisDate.format(new Date(r.end_date));

    const holiday = { name, start, end: dayBefore(resume), type: isPont ? 'bridge_day' : 'vacation' };
    if (resume === start) {
      // Single-day record: a one-day bridge, or the last school day before a summer whose end
      // is not published yet
      if (isPont) {
        holiday.end = start;
      } else {
        holiday.start = dayAfter(start);
        holiday.end = `${start.slice(0, 4)}-08-31`;
        holiday.provisional = true;
      }
    }
    holidays.set(`${desc}|${start}`, holiday);
  }

  return [...holidays.values()].sort((a, b) => a.start.localeCompare(b.start));
}

// Autumn and Christmas breaks last 16 days from the last Saturday on or before the 23rd.
// Used only while the ministry has not published the next academic year.
function estimatedBreak(year, month, desc) {
  const start = new Date(Date.UTC(year, month - 1, 23));
  while (start.getUTCDay() !== 6) start.setUTCDate(start.getUTCDate() - 1);
  const end = new Date(start.getTime() + 15 * 86400000);
  const iso = d => d.toISOString().slice(0, 10);
  return { name: VACATION_NAMES[desc], start: iso(start), end: iso(end), type: 'vacation', provisional: true };
}

async function fetchYear(calendarYear) {
  // Academic year YEAR-1/YEAR covers Jan-Aug YEAR (winter, spring, summer)
  // Academic year YEAR/YEAR+1 covers Oct-Dec YEAR (Toussaint, Christmas)
  const prevAcademic = `${calendarYear - 1}-${calendarYear}`;
  const currAcademic = `${calendarYear}-${calendarYear + 1}`;

  console.log(`Fetching school year ${calendarYear}…`);
  console.log(`  Academic years: ${prevAcademic} + ${currAcademic}`);

  const zones = ['A', 'B', 'C'];
  const entries = [];

  for (const zone of zones) {
    // Combine records from both academic years
    const [prevRecords, currRecords] = await Promise.all([
      fetchZone(prevAcademic, zone),
      fetchZone(currAcademic, zone),
    ]);

    const allRecords = [...prevRecords, ...currRecords];
    // Filter to only records relevant to calendar year YEAR
    const relevant = allRecords.filter(r => {
      const start = new Date(r.start_date);
      // Include if start is in Dec of previous year (Christmas spilling into YEAR)
      // or if start is within YEAR
      const startYear = start.getUTCFullYear();
      const startMonth = start.getUTCMonth(); // 0-indexed
      return (startYear === calendarYear - 1 && startMonth === 11) || startYear === calendarYear;
    });

    const holidays = recordsToHolidays(relevant);
    if (currRecords.length === 0) {
      holidays.push(
        estimatedBreak(calendarYear, 10, 'Vacances de la Toussaint'),
        estimatedBreak(calendarYear, 12, 'Vacances de Noël'),
      );
    }
    const canton = `Zone-${zone}`;
    entries.push({ canton, year: calendarYear, category: 'school', holidays });

    // Zone-B-AM gets same school holidays as Zone-B
    if (zone === 'B') {
      entries.push({ canton: 'Zone-B-AM', year: calendarYear, category: 'school', holidays: [...holidays] });
    }
  }

  // Reorder: Zone-A, Zone-B, Zone-B-AM, Zone-C
  const ordered = ['Zone-A', 'Zone-B', 'Zone-B-AM', 'Zone-C'].map(c => entries.find(e => e.canton === c)).filter(Boolean);

  mkdirSync(OUT_DIR, { recursive: true });
  const outFile = join(OUT_DIR, `school_${calendarYear}.json`);
  writeFileSync(outFile, JSON.stringify(ordered, null, 2));
  console.log(`  ✓ Written: ${outFile} (${ordered.reduce((s, e) => s + e.holidays.length, 0)} total holiday entries)`);
}

const years = process.argv.slice(2).map(Number).filter(y => y > 2020 && y < 2100);
if (years.length === 0) {
  console.error('Usage: node scripts/fetch-fr-school.js <year> [year2] ...');
  console.error('Example: node scripts/fetch-fr-school.js 2029 2030');
  console.error('Note: data for year N requires academic year N/N+1 to be published by the Ministry.');
  process.exit(1);
}

for (const year of years) await fetchYear(year);
console.log('Done. Remember to bump SEED_VERSION in src/db/store.js after adding new data!');
