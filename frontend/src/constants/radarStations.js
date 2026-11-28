// IMD Doppler radar stations with a public "latest image" (MAX_Z composite).
// Same list as backend/app/ingestion/radar_stations.py - keep the two in sync.
// Image: https://mausam.imd.gov.in/Radar/caz_<code>.gif (updated about every 10 min).
export const RADAR_STATIONS = [
  ['agt', 'Agartala', 23.89, 91.25], ['bhp', 'Bhopal', 23.24, 77.42], ['delhi', 'Delhi', 28.59, 77.22],
  ['goa', 'Goa', 15.49, 73.83], ['hyd', 'Hyderabad', 17.45, 78.47], ['jpr', 'Jaipur', 26.82, 75.81],
  ['kkl', 'Karaikal', 10.91, 79.84], ['mbr', 'Mohanbari', 27.48, 95.02], ['ngp', 'Nagpur', 21.10, 79.05],
  ['pdp', 'Paradip', 20.26, 86.67], ['ptl', 'Patiala', 30.34, 76.39], ['ptn', 'Patna', 25.60, 85.09],
  ['mum', 'Mumbai', 18.90, 72.81], ['vrv', 'Mumbai (Veravali)', 19.13, 72.85], ['kol', 'Kolkata', 22.57, 88.35],
  ['lkn', 'Lucknow', 26.76, 80.88], ['bhj', 'Bhuj', 23.24, 69.67], ['koc', 'Kochi', 9.95, 76.27],
  ['tvm', 'Thiruvananthapuram', 8.53, 76.87], ['vsk', 'Visakhapatnam', 17.72, 83.32], ['shr', 'Sriharikota', 13.66, 80.23],
  ['gop', 'Gopalpur', 19.27, 84.88], ['cpj', 'Sohra (Cherrapunji)', 25.27, 91.73], ['srn', 'Srinagar', 34.08, 74.80],
  ['jmu', 'Jammu', 32.69, 74.84], ['kuf', 'Kufri', 31.10, 77.27], ['mur', 'Murari Devi', 31.62, 76.90],
  ['jot', 'Jot', 32.48, 76.06], ['mks', 'Mukteshwar', 29.47, 79.65], ['sur', 'Surkanda Devi', 30.41, 78.29],
  ['bnh', 'Banihal', 33.43, 75.19]
].map(([code, name, latitude, longitude]) => ({
  code, name, latitude, longitude, imageUrl: `https://mausam.imd.gov.in/Radar/caz_${code}.gif`
}));

function distanceKm(lat1, lon1, lat2, lon2) {
  const r = Math.PI / 180;
  const a = Math.sin(((lat2 - lat1) * r) / 2) ** 2
    + Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin(((lon2 - lon1) * r) / 2) ** 2;
  return 6371 * 2 * Math.asin(Math.sqrt(a));
}

/** Closest radar within maxKm as { station, distanceKm }, or null. */
export function nearestRadar(lat, lon, maxKm = 200) {
  let best = null;
  for (const station of RADAR_STATIONS) {
    const d = distanceKm(lat, lon, station.latitude, station.longitude);
    if (d <= maxKm && (!best || d < best.distanceKm)) best = { station, distanceKm: d };
  }
  return best;
}
