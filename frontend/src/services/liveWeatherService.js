// =====================================================================
// liveWeatherService – current weather for ANY place, called straight from
// the browser (no LUVIA backend involved, no API keys).
//
//   * Weather:   Open-Meteo forecast API   (same provider the backend uses)
//   * Search:    Open-Meteo geocoding API  (place name -> lat/lon)
//   * Reverse:   BigDataCloud client API   (browser lat/lon -> place name);
//                Open-Meteo has no reverse geocoding.
// All three are free, keyless and send CORS headers.
// =====================================================================

const FORECAST_URL = 'https://api.open-meteo.com/v1/forecast';
const GEOCODE_URL = 'https://geocoding-api.open-meteo.com/v1/search';
const REVERSE_URL = 'https://api.bigdatacloud.net/data/reverse-geocode-client';

const CURRENT_FIELDS = [
  'temperature_2m', 'apparent_temperature', 'relative_humidity_2m', 'precipitation',
  'weather_code', 'cloud_cover', 'pressure_msl', 'wind_speed_10m', 'wind_direction_10m',
  'wind_gusts_10m', 'uv_index', 'is_day'
];
const HOURLY_FIELDS = ['temperature_2m', 'precipitation_probability', 'weather_code', 'is_day'];
const DAILY_FIELDS = [
  'temperature_2m_max', 'temperature_2m_min', 'sunrise', 'sunset',
  'precipitation_sum', 'precipitation_probability_max'
];

async function getJson(url, signal) {
  const response = await fetch(url, { signal, headers: { Accept: 'application/json' } });
  if (!response.ok) throw new Error(`Weather service returned ${response.status}`);
  return response.json();
}

/** WMO weather code -> label + icon key (icon keys are mapped in the card). */
export function describeWeatherCode(code, isDay = true) {
  const c = Number(code);
  if (c === 0) return { label: isDay ? 'Clear sky' : 'Clear night', icon: isDay ? 'sun' : 'moon' };
  if (c === 1) return { label: 'Mainly clear', icon: isDay ? 'sun' : 'moon' };
  if (c === 2) return { label: 'Partly cloudy', icon: isDay ? 'cloud-sun' : 'cloud-moon' };
  if (c === 3) return { label: 'Overcast', icon: 'cloud' };
  if (c === 45 || c === 48) return { label: 'Fog', icon: 'fog' };
  if (c >= 51 && c <= 57) return { label: 'Drizzle', icon: 'drizzle' };
  if (c === 61 || c === 80) return { label: 'Light rain', icon: 'rain' };
  if (c === 63 || c === 81) return { label: 'Moderate rain', icon: 'rain' };
  if (c === 65 || c === 82) return { label: 'Heavy rain', icon: 'rain' };
  if (c === 66 || c === 67) return { label: 'Freezing rain', icon: 'rain' };
  if ((c >= 71 && c <= 77) || c === 85 || c === 86) return { label: 'Snow', icon: 'snow' };
  if (c === 95) return { label: 'Thunderstorm', icon: 'storm' };
  if (c === 96 || c === 99) return { label: 'Thunderstorm with hail', icon: 'storm' };
  return { label: 'Unknown conditions', icon: 'cloud' };
}

export function compassPoint(degrees) {
  if (!Number.isFinite(Number(degrees))) return '';
  const points = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
  return points[Math.round(Number(degrees) / 45) % 8];
}

/** Current conditions, next 12 hours and today's summary for one coordinate. */
export async function getLiveWeather(latitude, longitude, signal) {
  const params = new URLSearchParams({
    latitude: String(latitude),
    longitude: String(longitude),
    current: CURRENT_FIELDS.join(','),
    hourly: HOURLY_FIELDS.join(','),
    daily: DAILY_FIELDS.join(','),
    forecast_hours: '13',
    forecast_days: '1',
    timezone: 'auto',
    wind_speed_unit: 'kmh'
  });
  const data = await getJson(`${FORECAST_URL}?${params}`, signal);
  const cur = data.current ?? {};
  const hourly = data.hourly ?? {};
  const daily = data.daily ?? {};

  // Hourly times are local to the place ("2026-11-28T14:00"); skip the hour already in progress.
  const nowHour = String(cur.time ?? '').slice(0, 13);
  const hours = (hourly.time ?? [])
    .map((time, i) => ({
      time,
      hour: time.slice(11, 16),
      temp: hourly.temperature_2m?.[i],
      rainChance: hourly.precipitation_probability?.[i],
      code: hourly.weather_code?.[i],
      isDay: hourly.is_day?.[i] === 1
    }))
    .filter((h) => h.time.slice(0, 13) > nowHour)
    .slice(0, 12);

  return {
    observedAt: cur.time,
    timezone: data.timezone_abbreviation || data.timezone,
    current: {
      temp: cur.temperature_2m,
      feelsLike: cur.apparent_temperature,
      humidity: cur.relative_humidity_2m,
      precipitation: cur.precipitation,
      code: cur.weather_code,
      isDay: cur.is_day === 1,
      cloudCover: cur.cloud_cover,
      pressure: cur.pressure_msl,
      wind: cur.wind_speed_10m,
      windDir: cur.wind_direction_10m,
      gusts: cur.wind_gusts_10m,
      uv: cur.uv_index
    },
    today: {
      max: daily.temperature_2m_max?.[0],
      min: daily.temperature_2m_min?.[0],
      sunrise: daily.sunrise?.[0]?.slice(11, 16),
      sunset: daily.sunset?.[0]?.slice(11, 16),
      rainTotal: daily.precipitation_sum?.[0],
      rainChance: daily.precipitation_probability_max?.[0]
    },
    hours
  };
}

/** Search places by name (worldwide; Indian results first). */
export async function searchPlaces(query, signal) {
  const name = query.trim();
  if (name.length < 2) return [];
  const params = new URLSearchParams({ name, count: '8', language: 'en', format: 'json' });
  const data = await getJson(`${GEOCODE_URL}?${params}`, signal);
  const places = (data.results ?? []).map((r) => ({
    name: r.name,
    district: r.admin2 || null,
    region: r.admin1 || null,
    country: r.country || null,
    countryCode: r.country_code || null,
    latitude: r.latitude,
    longitude: r.longitude
  }));
  // Stable sort keeps the API's relevance order inside each group.
  return places.sort((a, b) => (b.countryCode === 'IN') - (a.countryCode === 'IN'));
}

/** Best-effort place name for browser coordinates; never throws. */
export async function reverseGeocode(latitude, longitude, signal) {
  const fallback = { name: 'Your location', district: null, region: null, country: null, countryCode: null };
  try {
    const params = new URLSearchParams({ latitude: String(latitude), longitude: String(longitude), localityLanguage: 'en' });
    const data = await getJson(`${REVERSE_URL}?${params}`, signal);
    const admin = data.localityInfo?.administrative ?? [];
    // Indian district is usually admin level 5 in BigDataCloud's hierarchy.
    const district = admin.find((a) => a.adminLevel === 5)?.name ?? null;
    return {
      name: data.city || data.locality || district || fallback.name,
      district,
      region: data.principalSubdivision || null,
      country: data.countryName || null,
      countryCode: data.countryCode || null
    };
  } catch (err) {
    if (err?.name === 'AbortError') throw err;
    return fallback;
  }
}

/** Browser geolocation wrapped in a promise. */
export function getBrowserPosition() {
  return new Promise((resolve, reject) => {
    if (!('geolocation' in navigator)) {
      reject(new Error('This browser does not support location access.'));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => resolve({ latitude: pos.coords.latitude, longitude: pos.coords.longitude }),
      (err) => reject(new Error(err.code === err.PERMISSION_DENIED
        ? 'Location access was blocked.'
        : 'Your location could not be determined.')),
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 10 * 60 * 1000 }
    );
  });
}
