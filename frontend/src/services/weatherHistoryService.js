// Last 7 days of weather (6 past days + today) for one place, straight from Open-Meteo
// (free, no key): daily max/min temperature, rain, strongest wind gust, and a daily
// CPCB AQI worked out from hourly pollutant levels (CAMS model).
// Today's values include Open-Meteo's forecast for the rest of today.

const WEATHER_URL = 'https://api.open-meteo.com/v1/forecast';
const AIR_URL = 'https://air-quality-api.open-meteo.com/v1/air-quality';
const PAST_DAYS = 6;
const CACHE_MS = 30 * 60 * 1000;
const cache = new Map();

// India's National AQI (CPCB): (concentration upper bound, AQI upper bound) per band.
// ug/m3, CO in mg/m3. Same table as the backend's air_quality_adapter.py.
const CPCB = {
  pm2_5: [[30, 50], [60, 100], [90, 200], [120, 300], [250, 400], [380, 500]],
  pm10: [[50, 50], [100, 100], [250, 200], [350, 300], [430, 400], [510, 500]],
  no2: [[40, 50], [80, 100], [180, 200], [280, 300], [400, 400], [520, 500]],
  so2: [[40, 50], [80, 100], [380, 200], [800, 300], [1600, 400], [2400, 500]],
  o3: [[50, 50], [100, 100], [168, 200], [208, 300], [748, 400], [1000, 500]],
  co: [[1, 50], [2, 100], [10, 200], [17, 300], [34, 400], [50, 500]]
};
const AQI_BANDS = [[50, 'Good'], [100, 'Satisfactory'], [200, 'Moderate'], [300, 'Poor'], [400, 'Very Poor'], [500, 'Severe']];
const NAMES = { pm2_5: 'PM2.5', pm10: 'PM10', no2: 'NO2', so2: 'SO2', o3: 'O3', co: 'CO' };

function subIndex(pollutant, value) {
  if (value == null || value < 0) return null;
  let loC = 0, loI = 0;
  for (const [hiC, hiI] of CPCB[pollutant]) {
    if (value <= hiC) return Math.round(loI + ((hiI - loI) * (value - loC)) / (hiC - loC));
    loC = hiC; loI = hiI;
  }
  return 500;
}

export const aqiBand = (aqi) => (aqi == null ? null : (AQI_BANDS.find(([max]) => aqi <= max) ?? AQI_BANDS[5])[1]);

const mean = (vals, need) => {
  const v = vals.filter((x) => x != null);
  return v.length >= need ? v.reduce((a, b) => a + b, 0) / v.length : null;
};
function max8h(vals) {
  let best = null;
  for (let i = 0; i + 8 <= vals.length; i += 1) {
    const m = mean(vals.slice(i, i + 8), 6);
    if (m != null && (best == null || m > best)) best = m;
  }
  return best;
}

/** CPCB AQI for one calendar day of hourly values (24-h means; O3/CO highest 8-h mean). */
function dailyAqi(h) {
  const subs = {
    pm2_5: subIndex('pm2_5', mean(h.pm2_5, 16)),
    pm10: subIndex('pm10', mean(h.pm10, 16)),
    no2: subIndex('no2', mean(h.nitrogen_dioxide, 16)),
    so2: subIndex('so2', mean(h.sulphur_dioxide, 16)),
    o3: subIndex('o3', max8h(h.ozone)),
    co: subIndex('co', (() => { const m = max8h(h.carbon_monoxide); return m == null ? null : m / 1000; })())
  };
  const valid = Object.entries(subs).filter(([, v]) => v != null);
  // CPCB needs at least 3 pollutants, one of them PM2.5 or PM10.
  if (valid.length < 3 || (subs.pm2_5 == null && subs.pm10 == null)) return { aqi: null };
  const [key, aqi] = valid.reduce((a, b) => (b[1] > a[1] ? b : a));
  return { aqi, category: aqiBand(aqi), dominant: NAMES[key] };
}

function airByDay(hourly) {
  const fields = ['pm2_5', 'pm10', 'nitrogen_dioxide', 'sulphur_dioxide', 'ozone', 'carbon_monoxide'];
  const days = {};
  (hourly?.time || []).forEach((t, i) => {
    const day = t.slice(0, 10);
    days[day] ??= Object.fromEntries(fields.map((f) => [f, []]));
    fields.forEach((f) => days[day][f].push(hourly[f]?.[i] ?? null));
  });
  return Object.fromEntries(Object.entries(days).map(([d, h]) => [d, dailyAqi(h)]));
}

async function getJson(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Open-Meteo answered ${res.status}`);
  return res.json();
}

async function load(lat, lon) {
  const common = `latitude=${lat}&longitude=${lon}&timezone=Asia%2FKolkata&past_days=${PAST_DAYS}&forecast_days=1`;
  const [weather, air] = await Promise.allSettled([
    getJson(`${WEATHER_URL}?${common}&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,wind_gusts_10m_max`),
    getJson(`${AIR_URL}?${common}&hourly=pm2_5,pm10,nitrogen_dioxide,sulphur_dioxide,ozone,carbon_monoxide`)
  ]);
  if (weather.status !== 'fulfilled') throw weather.reason;
  const d = weather.value.daily || {};
  const aqi = air.status === 'fulfilled' ? airByDay(air.value.hourly) : {};
  const today = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });
  const days = (d.time || []).map((date, i) => ({
    date,
    today: date === today,
    tmax: d.temperature_2m_max?.[i] ?? null,
    tmin: d.temperature_2m_min?.[i] ?? null,
    rain: d.precipitation_sum?.[i] ?? null,
    gust: d.wind_gusts_10m_max?.[i] ?? null,
    aqi: aqi[date]?.aqi ?? null,
    aqiCategory: aqi[date]?.category ?? null,
    aqiDominant: aqi[date]?.dominant ?? null
  }));
  return { days, airAvailable: air.status === 'fulfilled' };
}

/** { days: [{date, today, tmax, tmin, rain, gust, aqi, aqiCategory, aqiDominant}], airAvailable } */
export function getWeatherHistory(latitude, longitude) {
  const lat = Number(latitude).toFixed(2);
  const lon = Number(longitude).toFixed(2);
  const key = `${lat},${lon}`;
  const hit = cache.get(key);
  if (hit && Date.now() - hit.at < CACHE_MS) return hit.promise;
  const promise = load(lat, lon);
  cache.set(key, { at: Date.now(), promise });
  promise.catch(() => cache.delete(key));
  return promise;
}
