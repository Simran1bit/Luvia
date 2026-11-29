// =====================================================================
// One place = one entry.
//
// Live ingestion stores a new reading for every city every 15 minutes, so the
// loaded 48 h window holds ~190 readings per city. The map, the "Recent
// incidents" list and the state tiles all show ONE entry per location: the
// most important reading there (severity, then verification status, then an
// IMD alert), newest first on ties. Using the same rule everywhere means a map
// dot and its list row always point at the same reading.
// =====================================================================
import { VERIFICATION, normalizeVerification, severityRank } from '../constants/severity';

/** Higher = more important. */
export const importance = (e) =>
  severityRank(e.severity) * 100 +
  (VERIFICATION[normalizeVerification(e.verification_status)]?.rank ?? 0) * 10 +
  (e.imd_alert ? 5 : 0);

const time = (e) => Date.parse(e.timestamp) || 0;

function locationKey(e) {
  const lat = Number(e.latitude);
  const lon = Number(e.longitude);
  if (e.latitude != null && e.longitude != null && Number.isFinite(lat) && Number.isFinite(lon)) {
    return { key: `${lat.toFixed(3)},${lon.toFixed(3)}`, lat, lon, hasCoords: true };
  }
  const name = `${e.city ?? ''}|${e.state ?? ''}`.toLowerCase();
  return { key: name === '|' ? `id:${e.id}` : `name:${name}`, lat: null, lon: null, hasCoords: false };
}

/**
 * Group events by location.
 * Returns [{ key, lat, lon, hasCoords, top, count, latest }], unsorted.
 *   top    - the reading shown for this place
 *   count  - how many readings this place has in `events`
 *   latest - the newest reading at this place
 */
export function groupByLocation(events) {
  const groups = new Map();
  for (const e of events) {
    const loc = locationKey(e);
    const g = groups.get(loc.key);
    if (!g) {
      groups.set(loc.key, { ...loc, top: e, latest: e, count: 1 });
      continue;
    }
    g.count += 1;
    const diff = importance(e) - importance(g.top);
    if (diff > 0 || (diff === 0 && time(e) > time(g.top))) g.top = e;
    if (time(e) > time(g.latest)) g.latest = e;
  }
  return [...groups.values()];
}
