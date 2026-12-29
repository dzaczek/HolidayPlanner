import { getTemplatesForPerson, getHolidaysForYear, getAllPersons } from '../db/store.js';
import { getLang } from '../i18n/i18n.js';
import { expandDates } from '../utils.js';

/**
 * Build a holiday map for rendering: date -> [{ personName, color, source, label }]
 */
export async function buildHolidayMap(year) {
  const persons = await getAllPersons(year);
  const allHolidays = await getHolidaysForYear(year);

  const personMap = {};
  for (const p of persons) {
    personMap[p.id] = p;
  }

  const map = {};

  for (const h of allHolidays) {
    const person = personMap[h.personId];
    if (!person) continue;

    if (!map[h.date]) map[h.date] = [];
    map[h.date].push({
      id: h.id,
      personId: h.personId,
      personName: person.name,
      color: person.color,
      source: h.source,
      label: h.label,
      style: h.style || (h.source === 'manual' ? 'striped' : 'solid'),
      portion: h.portion || 100,
    });
  }

  return map;
}

/**
 * Get available holiday templates for a person (based on category + gemeinde).
 */
export async function getAvailableTemplates(person, year) {
  const templates = await getTemplatesForPerson(person, year);

  const lang = getLang();
  return templates.map(t => ({
    ...t,
    displayName: typeof t.name === 'object' ? (t.name[lang] || t.name.de || '') : t.name,
  }));
}

/**
 * Expand a template into individual date entries.
 */
export function expandTemplateToDates(template) {
  return expandDates(template.startDate, template.endDate);
}
