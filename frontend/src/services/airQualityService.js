import { request } from './apiClient';

// India's National AQI (CPCB) categories, Good -> Severe.
// Colours: a semantic "heat" ramp in CPCB's order (green -> maroon) whose lightness
// steps down monotonically, so the order still reads for colour-blind users
// (checked with the dataviz palette validator, --ordinal). Always shown with the
// category name and number, never colour alone.
export const AQI_CATEGORIES = [
  { name: 'Good', max: 50, color: '#7cc876', advice: 'Air is fine for everyone.' },
  { name: 'Satisfactory', max: 100, color: '#b89e22', advice: 'Sensitive people may feel minor breathing discomfort.' },
  { name: 'Moderate', max: 200, color: '#c27420', advice: 'People with lung or heart disease, children and older adults may feel discomfort.' },
  { name: 'Poor', max: 300, color: '#b94d1e', advice: 'Most people may feel breathing discomfort on long exposure.' },
  { name: 'Very Poor', max: 400, color: '#9c2428', advice: 'Long exposure may cause respiratory illness. Limit time outdoors.' },
  { name: 'Severe', max: 500, color: '#6a1430', advice: 'Affects healthy people too. Avoid outdoor activity.' }
];

export const aqiCategory = (name) => AQI_CATEGORIES.find((c) => c.name === name) ?? null;

/** Newest CPCB AQI per city: { cities: [...], source }. */
export async function getAirQuality() {
  const payload = await request('/air-quality');
  if (!payload || !Array.isArray(payload.cities)) throw new Error('Air-quality API returned an unexpected response.');
  return { cities: payload.cities, source: payload.source };
}

/** The air-quality row for a city name (case-insensitive), or null. */
export function airForCity(cities, city) {
  const key = String(city ?? '').trim().toLowerCase();
  return (cities || []).find((c) => String(c.city).toLowerCase() === key) ?? null;
}
