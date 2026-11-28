import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Sun, Moon, CloudSun, CloudMoon, Cloud, CloudFog, CloudDrizzle, CloudRain, CloudSnow, CloudLightning,
  Droplets, Wind, ArrowUp, Gauge, Umbrella, SunMedium, Sunrise, MapPin, LocateFixed, Search, X,
  RefreshCw, AlertTriangle, Navigation
} from 'lucide-react';
import {
  getLiveWeather, searchPlaces, reverseGeocode, getBrowserPosition, describeWeatherCode, compassPoint
} from '../../services/liveWeatherService';
import { imdAlertForPlace } from '../../services/riskService';

const STORAGE_KEY = 'luvia.liveWeather.place';
const REFRESH_MS = 10 * 60 * 1000; // Open-Meteo "current" values update every 15 minutes
const DEFAULT_PLACE = {
  name: 'New Delhi', district: 'New Delhi', region: 'Delhi', country: 'India', countryCode: 'IN',
  latitude: 28.6139, longitude: 77.209, source: 'default'
};

const ICONS = {
  sun: Sun, moon: Moon, 'cloud-sun': CloudSun, 'cloud-moon': CloudMoon, cloud: Cloud, fog: CloudFog,
  drizzle: CloudDrizzle, rain: CloudRain, snow: CloudSnow, storm: CloudLightning
};

function WeatherIcon({ code, isDay, size = 22 }) {
  const Icon = ICONS[describeWeatherCode(code, isDay).icon] ?? Cloud;
  return <Icon size={size} />;
}

const fmt = (value, digits = 0) =>
  value === null || value === undefined || !Number.isFinite(Number(value)) ? '—' : Number(value).toFixed(digits);

function uvLabel(uv) {
  if (!Number.isFinite(Number(uv))) return '';
  if (uv < 3) return 'Low';
  if (uv < 6) return 'Moderate';
  if (uv < 8) return 'High';
  if (uv < 11) return 'Very high';
  return 'Extreme';
}

function readSavedPlace() {
  try {
    const saved = JSON.parse(window.localStorage.getItem(STORAGE_KEY) || 'null');
    return saved && Number.isFinite(saved.latitude) && Number.isFinite(saved.longitude) ? saved : null;
  } catch {
    return null;
  }
}

const placeSubtitle = (p) => [p.district !== p.name ? p.district : null, p.region, p.country].filter(Boolean).join(', ');

/** Live weather for the visitor's location (default) or any searched place. */
export default function LiveWeatherCard({ imd }) {
  const [place, setPlace] = useState(null);
  const [weather, setWeather] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [locating, setLocating] = useState(false);
  const [updatedAt, setUpdatedAt] = useState(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [query, setQuery] = useState('');
  const [results, setResults] = useState([]);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState('');
  const [open, setOpen] = useState(false);
  const searchRef = useRef(null);

  // ---- choose the place -------------------------------------------------
  const locateMe = useCallback(async () => {
    setLocating(true);
    setNotice('');
    try {
      const coords = await getBrowserPosition();
      const named = await reverseGeocode(coords.latitude, coords.longitude);
      window.localStorage.removeItem(STORAGE_KEY); // next visit starts from the live location again
      setPlace({ ...named, ...coords, source: 'gps' });
    } catch (err) {
      setNotice(`${err.message} Showing ${DEFAULT_PLACE.name} — allow location access or search for a place.`);
      setPlace((current) => current ?? DEFAULT_PLACE);
    } finally {
      setLocating(false);
    }
  }, []);

  useEffect(() => {
    const saved = readSavedPlace();
    if (saved) setPlace(saved);
    else locateMe();
  }, [locateMe]);

  const choosePlace = (p) => {
    const chosen = { ...p, source: 'search' };
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(chosen));
    setPlace(chosen);
    setNotice('');
    setQuery('');
    setResults([]);
    setOpen(false);
  };

  // ---- load weather for the place, refresh every 10 min --------------------
  useEffect(() => {
    if (!place) return undefined;
    const controller = new AbortController();
    setLoading(true);
    setError('');
    getLiveWeather(place.latitude, place.longitude, controller.signal)
      .then((data) => { setWeather(data); setUpdatedAt(new Date()); })
      .catch((err) => { if (err?.name !== 'AbortError') setError(err?.message || 'Weather unavailable.'); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });

    const timer = window.setTimeout(() => setReloadKey((k) => k + 1), REFRESH_MS);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [place, reloadKey]);

  // ---- debounced place search ----------------------------------------------
  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) { setResults([]); setSearching(false); setSearchError(''); return undefined; }
    const controller = new AbortController();
    setSearching(true);
    const timer = window.setTimeout(() => {
      searchPlaces(q, controller.signal)
        .then((list) => { setResults(list); setSearchError(list.length ? '' : 'No matching places.'); })
        .catch((err) => { if (err?.name !== 'AbortError') setSearchError('Search is unavailable right now.'); })
        .finally(() => { if (!controller.signal.aborted) setSearching(false); });
    }, 300);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [query]);

  useEffect(() => {
    const close = (e) => { if (searchRef.current && !searchRef.current.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, []);

  // ---- official IMD warning for Indian places -------------------------------
  const imdAlert = useMemo(() => {
    if (!place || place.countryCode !== 'IN' || !imd?.warnings?.length) return null;
    return imdAlertForPlace(imd.warnings, [place.name, place.district]);
  }, [place, imd?.warnings]);

  const cur = weather?.current;
  const condition = cur ? describeWeatherCode(cur.code, cur.isDay) : null;

  return (
    <section className="panel wx-card" aria-label="Live weather">
      <div className="wx-head">
        <div className="wx-title">
          <span className="eyebrow">LIVE WEATHER · OPEN-METEO</span>
          <h2>
            <MapPin size={17} />
            {place ? place.name : 'Finding your location…'}
            {place?.source === 'gps' && <span className="wx-tag"><Navigation size={11} /> Your location</span>}
          </h2>
          {place && <p>{placeSubtitle(place) || `${fmt(place.latitude, 2)}, ${fmt(place.longitude, 2)}`}</p>}
        </div>

        <div className="wx-controls">
          <div className="wx-search" ref={searchRef}>
            <label className="search-box">
              <Search size={16} />
              <input
                value={query}
                onChange={(e) => { setQuery(e.target.value); setOpen(true); }}
                onFocus={() => setOpen(true)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && results[0]) choosePlace(results[0]);
                  if (e.key === 'Escape') setOpen(false);
                }}
                placeholder="Search any city or town…"
                aria-label="Search a place for live weather"
              />
              {query && (
                <button className="wx-clear" onClick={() => { setQuery(''); setResults([]); }} aria-label="Clear search">
                  <X size={14} />
                </button>
              )}
            </label>

            {open && query.trim().length >= 2 && (
              <ul className="wx-results" role="listbox">
                {searching && <li className="wx-results-note">Searching…</li>}
                {!searching && searchError && <li className="wx-results-note">{searchError}</li>}
                {!searching && results.map((r) => (
                  <li key={`${r.latitude},${r.longitude}`}>
                    <button onClick={() => choosePlace(r)} role="option" aria-selected="false">
                      <MapPin size={13} />
                      <span>
                        <strong>{r.name}</strong>
                        <small>{[r.district, r.region, r.country].filter(Boolean).join(', ')}</small>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <button
            className={`filter-toggle wx-locate ${place?.source === 'gps' ? 'on' : ''}`}
            onClick={locateMe}
            disabled={locating}
            title="Use my current location"
          >
            <LocateFixed size={15} className={locating ? 'spin' : ''} /> {locating ? 'Locating…' : 'My location'}
          </button>
        </div>
      </div>

      {notice && <div className="wx-notice"><AlertTriangle size={14} /> {notice}</div>}

      {error && !weather && (
        <div className="wx-empty">
          Live weather is unavailable: {error}{' '}
          <button className="small-outline" onClick={() => setReloadKey((k) => k + 1)}>Try again</button>
        </div>
      )}
      {!error && !weather && <div className="wx-empty">Loading live weather…</div>}

      {cur && (
        <div className={`wx-body ${loading ? 'is-loading' : ''}`}>
          <div className="wx-now">
            <span className={`wx-now-icon ${cur.isDay ? 'day' : 'night'}`}>
              <WeatherIcon code={cur.code} isDay={cur.isDay} size={46} />
            </span>
            <div>
              <div className="wx-temp">{fmt(cur.temp)}<sup>°C</sup></div>
              <strong className="wx-condition">{condition.label}</strong>
              <span className="wx-sub">
                Feels like {fmt(cur.feelsLike)}° · H {fmt(weather.today.max)}° · L {fmt(weather.today.min)}°
              </span>
            </div>
          </div>

          <div className="wx-metrics">
            <div><Droplets size={15} /><span><small>Humidity</small><strong>{fmt(cur.humidity)}%</strong></span></div>
            <div>
              <Wind size={15} />
              <span>
                <small>Wind</small>
                <strong>
                  {fmt(cur.wind)} km/h {compassPoint(cur.windDir)}
                  {Number.isFinite(cur.windDir) && (
                    <ArrowUp size={12} className="wx-wind-arrow" style={{ transform: `rotate(${cur.windDir + 180}deg)` }} />
                  )}
                </strong>
              </span>
            </div>
            <div><Wind size={15} /><span><small>Gusts</small><strong>{fmt(cur.gusts)} km/h</strong></span></div>
            <div>
              <Umbrella size={15} />
              <span>
                <small>Rain now · today</small>
                <strong>{fmt(cur.precipitation, 1)} · {fmt(weather.today.rainTotal, 1)} mm</strong>
              </span>
            </div>
            <div><Gauge size={15} /><span><small>Pressure</small><strong>{fmt(cur.pressure)} hPa</strong></span></div>
            <div><SunMedium size={15} /><span><small>UV index</small><strong>{fmt(cur.uv, 1)} {uvLabel(cur.uv)}</strong></span></div>
            <div><Cloud size={15} /><span><small>Cloud cover</small><strong>{fmt(cur.cloudCover)}%</strong></span></div>
            <div>
              <Sunrise size={15} />
              <span>
                <small>Sunrise · sunset</small>
                <strong>{weather.today.sunrise || '—'} · {weather.today.sunset || '—'}</strong>
              </span>
            </div>
          </div>

          <div className="wx-hours" aria-label="Next 12 hours">
            {weather.hours.map((h) => (
              <div key={h.time} className="wx-hour">
                <small>{h.hour}</small>
                <WeatherIcon code={h.code} isDay={h.isDay} size={18} />
                <strong>{fmt(h.temp)}°</strong>
                <span className={Number(h.rainChance) >= 50 ? 'wet' : ''}>
                  <Droplets size={10} />{fmt(h.rainChance)}%
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {cur && (
        <div className="wx-foot">
          {place?.countryCode === 'IN' && !imd?.loading && !imd?.error && (
            imdAlert ? (
              <span className="wx-imd">
                <span className={`imd-pill ${imdAlert.color}`}>IMD {imdAlert.color}</span>
                {imdAlert.types.join(', ') || imdAlert.label} today · {imdAlert.district} district
              </span>
            ) : (
              <span className="wx-imd"><span className="imd-pill green">IMD</span> No district warning today</span>
            )
          )}
          <span className="wx-updated">
            {loading && <RefreshCw size={12} className="spin" />}
            Observed {weather.observedAt?.slice(11, 16)} {weather.timezone} · refreshed{' '}
            {updatedAt?.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })}
          </span>
        </div>
      )}
    </section>
  );
}
