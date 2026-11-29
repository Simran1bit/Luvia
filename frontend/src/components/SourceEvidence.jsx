import { ExternalLink, CheckCircle2, AlertTriangle, Plane, Satellite, Building2, FileText, Radar as RadarIcon } from 'lucide-react';
import { describeWeatherCode, compassPoint } from '../services/liveWeatherService';

// ---------------------------------------------------------------------------
// Turns the JSON stored in sources.raw_content into readable evidence:
// what kind of source it is, what it measured, and whether the sources agree.
// ---------------------------------------------------------------------------

const RAIN_CODES = new Set([51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99]);
// Radar rain classes from backend/app/ingestion/adapters/imd_radar_adapter.py (classify_rain).
const RADAR_RAIN = {
  none: { wet: false, short: 'Dry', label: 'No rain (no echoes)' },
  isolated: { wet: null, short: 'Isolated echoes', label: 'Isolated echoes only — not conclusive' },
  light: { wet: true, short: 'Light rain', label: 'Light rain (20–30 dBZ)' },
  moderate: { wet: true, short: 'Moderate rain', label: 'Moderate rain (30–40 dBZ)' },
  heavy: { wet: true, short: 'Heavy rain', label: 'Heavy rain (40–50 dBZ)' },
  intense: { wet: true, short: 'Intense rain', label: 'Intense rain / hail possible (50+ dBZ)' }
};
const fmtKm = (v) => (num(v) === null ? 'unknown distance' : `${num(v).toFixed(0)} km`);
const num = (v) => (v === null || v === undefined || v === '' || !Number.isFinite(Number(v)) ? null : Number(v));

function parseJson(text) {
  if (!text || typeof text !== 'string' || !text.trim().startsWith('{')) return null;
  try { return JSON.parse(text); } catch { return null; }
}

/** Relative humidity (%) from temperature and dewpoint (Magnus formula). */
function humidityFromDewpoint(t, td) {
  if (t === null || td === null) return null;
  const vapour = (x) => Math.exp((17.625 * x) / (243.04 + x));
  return Math.max(0, Math.min(100, (100 * vapour(td)) / vapour(t)));
}

const WX_WORDS = {
  TS: 'thunderstorm', SH: 'showers', RA: 'rain', DZ: 'drizzle', SN: 'snow', GR: 'hail', GS: 'small hail',
  FG: 'fog', BR: 'mist', HZ: 'haze', FU: 'smoke', DU: 'dust', SA: 'sand', SQ: 'squall', VC: 'nearby', FZ: 'freezing'
};

/** "-SHRA BR" -> "Light showers rain, mist" (good enough to read; the raw code is kept below). */
export function decodeWx(wx) {
  if (!wx) return 'No significant weather reported';
  return wx.split(/\s+/).map((group) => {
    let g = group;
    let prefix = '';
    if (g.startsWith('+')) { prefix = 'Heavy '; g = g.slice(1); }
    else if (g.startsWith('-')) { prefix = 'Light '; g = g.slice(1); }
    const words = (g.match(/.{1,2}/g) || []).map((code) => WX_WORDS[code] ?? code);
    return prefix + words.join(' ');
  }).join(', ')
    .replace(/showers rain/g, 'rain showers').replace(/thunderstorm rain/g, 'thunderstorm with rain')
    .replace(/^./, (c) => c.toUpperCase());
}

export function visibilityText(mi) {
  if (mi === null || mi === undefined) return null;
  if (String(mi).includes('+')) return `${Math.round(parseFloat(mi) * 1.609)}+ km`;
  const n = num(mi);
  return n === null ? null : `${(n * 1.609).toFixed(n * 1.609 < 10 ? 1 : 0)} km`;
}

function windText(speed, dir) {
  if (speed === null) return null;
  if (speed < 1) return 'Calm';
  const from = dir === 'VRB' ? 'variable' : num(dir) !== null ? `from ${compassPoint(num(dir))}` : '';
  return `${speed.toFixed(0)} km/h ${from}`.trim();
}

/** Readable summary of one source row. */
export function describeSource(source) {
  const parsed = parseJson(source.raw_content);
  const name = String(source.source_name || source.source_type || '').toUpperCase();
  const readings = parsed?.readings ?? {};
  const raw = parsed?.raw ?? {};

  if (parsed && name.includes('METAR')) {
    const temp = num(readings.temp_c);
    const dew = num(raw.dewpoint_c);
    return {
      kind: 'metar',
      icon: Plane,
      title: raw.station_name ? `${raw.station_name} (${raw.icao})` : `Airport ${raw.icao || 'report'}`,
      badge: 'Measured',
      method: 'Airport weather station report (METAR) — instruments at the airfield, issued every 30–60 min.',
      values: {
        temp, humidity: humidityFromDewpoint(temp, dew), wind: num(raw.wind_kmh), gust: num(raw.gust_kmh),
        pressure: num(raw.pressure_hpa)
      },
      rows: [
        ['Temperature', temp !== null ? `${temp.toFixed(1)} °C` : null],
        ['Humidity', temp !== null && dew !== null ? `${humidityFromDewpoint(temp, dew).toFixed(0)}% (dew point ${dew} °C)` : null],
        ['Wind', windText(num(raw.wind_kmh), raw.wind_dir)],
        ['Gusts', num(raw.gust_kmh) !== null ? `${num(raw.gust_kmh).toFixed(0)} km/h` : null],
        ['Visibility', visibilityText(raw.visibility_mi)],
        ['Pressure', num(raw.pressure_hpa) !== null ? `${num(raw.pressure_hpa).toFixed(0)} hPa` : null],
        ['Weather', decodeWx(raw.wx)]
      ],
      wet: /RA|DZ|TS|SH/.test(raw.wx || ''),
      rainText: raw.wx ? decodeWx(raw.wx) : 'No rain reported',
      link: raw.icao ? { href: `https://aviationweather.gov/data/metar/?ids=${raw.icao}&hours=6`, label: `Recent ${raw.icao} reports on aviationweather.gov` } : null,
      original: raw.raw_metar ? { label: 'Original METAR code', text: raw.raw_metar } : null
    };
  }

  if (parsed && name.includes('OPEN_METEO')) {
    const cur = raw.current ?? {};
    const temp = num(cur.temperature_2m ?? readings.temp_c);
    const code = num(cur.weather_code ?? readings.weather_code);
    const rain1h = num(raw.rain_1h_mm ?? readings.rain_1h_mm);
    const wetCode = code !== null && RAIN_CODES.has(code);
    return {
      kind: 'open_meteo',
      // Same rule as the backend (corroboration.py): drizzle-level amounts are "uncertain".
      wet: (rain1h !== null && rain1h >= 0.5) || wetCode ? true : rain1h !== null && rain1h < 0.1 ? false : null,
      rainText: rain1h !== null ? `${rain1h.toFixed(1)} mm last hour` : null,
      icon: Satellite,
      title: 'Open-Meteo weather model',
      badge: 'Model estimate',
      method: 'Computed estimate for the city centre from national weather-service models (1–11 km grid), updated every 15 min. Not a physical sensor.',
      values: {
        temp, humidity: num(cur.relative_humidity_2m), wind: num(cur.wind_speed_10m), gust: num(cur.wind_gusts_10m),
        pressure: num(cur.pressure_msl)
      },
      rows: [
        ['Temperature', temp !== null ? `${temp.toFixed(1)} °C` : null],
        ['Humidity', num(cur.relative_humidity_2m) !== null ? `${num(cur.relative_humidity_2m).toFixed(0)}%` : null],
        ['Wind', windText(num(cur.wind_speed_10m), null)],
        ['Gusts', num(cur.wind_gusts_10m) !== null ? `${num(cur.wind_gusts_10m).toFixed(0)} km/h` : null],
        ['Rain (last 1 h · 24 h)', num(raw.rain_1h_mm ?? readings.rain_1h_mm) !== null
          ? `${num(raw.rain_1h_mm ?? readings.rain_1h_mm).toFixed(1)} mm · ${(num(raw.rain_24h_mm ?? readings.rain_24h_mm) ?? 0).toFixed(1)} mm` : null],
        ['Pressure', num(cur.pressure_msl) !== null ? `${num(cur.pressure_msl).toFixed(0)} hPa` : null],
        ['Cloud cover', num(cur.cloud_cover) !== null ? `${num(cur.cloud_cover).toFixed(0)}%` : null],
        ['Weather', code !== null ? describeWeatherCode(code, true).label : null]
      ],
      link: { href: 'https://open-meteo.com/en/docs', label: 'About Open-Meteo data' },
      original: { label: 'Original model values', text: JSON.stringify(cur, null, 1) }
    };
  }

  if (parsed && name.includes('IMD_RADAR')) {
    const rain = RADAR_RAIN[raw.rain] ?? null;
    return {
      kind: 'radar',
      icon: RadarIcon,
      title: `IMD Doppler radar — ${raw.station_name || raw.station}`,
      badge: 'Measured',
      method: `Rain seen by the radar within ${raw.radius_km ?? 10} km of the city, read automatically from IMD's latest radar image (${fmtKm(raw.distance_km)} from the radar).`,
      values: {},
      wet: rain ? rain.wet : null,
      rainText: rain ? rain.short : null,
      rows: [
        ['Rain', rain ? rain.label : 'Not determined'],
        ['Strongest echo', num(raw.max_dbz) !== null ? `${num(raw.max_dbz).toFixed(0)} dBZ` : 'none (below 20 dBZ)'],
        ['Area with echoes', num(raw.echo_fraction) !== null ? `${(num(raw.echo_fraction) * 100).toFixed(0)}% of the circle` : null],
        ['Image time', raw.image_time ? new Date(raw.image_time).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }) : null]
      ],
      link: raw.image_url ? { href: raw.image_url, label: `Latest ${raw.station_name || ''} radar image on mausam.imd.gov.in` } : null,
      original: { label: 'Original radar reading', text: JSON.stringify(raw, null, 1) }
    };
  }

  if (parsed) {
    const temp = num(readings.temp_c);
    return {
      kind: 'station',
      icon: Building2,
      title: name.includes('IMD') ? 'IMD weather station' : (source.source_name || 'Data source'),
      badge: name.includes('IMD') ? 'Official station' : 'Data record',
      method: name.includes('IMD') ? 'India Meteorological Department station observation.' : 'Structured reading supplied by this source.',
      values: { temp, gust: num(readings.gust_kmh) },
      rows: [
        ['Temperature', temp !== null ? `${temp.toFixed(1)} °C` : null],
        ['Gusts', num(readings.gust_kmh) !== null ? `${num(readings.gust_kmh).toFixed(0)} km/h` : null],
        ['Rain (last 1 h)', num(readings.rain_1h_mm) !== null ? `${num(readings.rain_1h_mm).toFixed(1)} mm` : null]
      ],
      link: null,
      original: { label: 'Original data', text: JSON.stringify(raw ?? parsed, null, 1) }
    };
  }

  // Free text (mock data, CSV imports, manual reports).
  return {
    kind: 'text', icon: FileText, title: source.source_name || source.source_type || 'Source record', badge: null,
    method: null, values: {}, rows: [], link: null, text: source.raw_content || null
  };
}

// Same checks and tolerances as the backend (backend/app/ai/corroboration.py).
// Pressure is not compared: airports report QNH, the model sea-level pressure.
const CHECKS = [
  { key: 'temp', label: 'Temperature', unit: '°C', tolerance: 2.5, digits: 1 },
  { key: 'humidity', label: 'Humidity', unit: '%', tolerance: 15, digits: 0 },
  { key: 'wind', label: 'Wind', unit: 'km/h', tolerance: 10, digits: 0 }
];
const has = (v) => v !== null && v !== undefined && Number.isFinite(v);

function Agreement({ described }) {
  const station = described.find((d) => d.kind === 'metar' || d.kind === 'station');
  const model = described.find((d) => d.kind === 'open_meteo');
  const radar = described.find((d) => d.kind === 'radar');
  const columns = [['Station', station], ['Model', model], ['Radar', radar]].filter(([, d]) => d);
  if (columns.length < 2) return null;

  const rows = [];
  if (station && model) {
    for (const c of CHECKS) {
      const a = station.values[c.key];
      const b = model.values[c.key];
      if (!has(a) || !has(b)) continue;
      const ok = Math.abs(a - b) <= c.tolerance;
      rows.push({
        key: c.key, label: c.label, ok,
        cells: { Station: `${a.toFixed(c.digits)} ${c.unit}`, Model: `${b.toFixed(c.digits)} ${c.unit}`, Radar: '—' },
        verdict: ok ? 'Agree' : `Differ by ${Math.abs(a - b).toFixed(c.digits)}`
      });
    }
  }
  const rainSources = columns.filter(([, d]) => d.wet === true || d.wet === false);
  if (rainSources.length >= 2) {
    const ok = rainSources.every(([, d]) => d.wet === rainSources[0][1].wet);
    const cells = {};
    for (const [name, d] of columns) cells[name] = d.rainText ?? (d.wet === null ? 'Not conclusive' : '—');
    rows.push({ key: 'rain', label: 'Rain', ok, cells, verdict: ok ? 'Agree' : 'Disagree' });
  }
  if (!rows.length) return null;
  const allOk = rows.every((r) => r.ok);

  return (
    <div className={`agreement ${allOk ? 'ok' : 'warn'}`}>
      <div className="agreement-head">
        {allOk ? <CheckCircle2 size={15} /> : <AlertTriangle size={15} />}
        <strong>{allOk ? 'Independent sources agree' : 'Sources partly disagree'}</strong>
      </div>
      <table>
        <thead><tr><th />{columns.map(([name]) => <th key={name}>{name}</th>)}<th /></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              <td>{r.label}</td>
              {columns.map(([name]) => <td key={name}>{r.cells[name]}</td>)}
              <td className={r.ok ? 'ok' : 'warn'}>{r.verdict}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <small>
        An airport station, a weather model and a radar measure independently, so agreement raises confidence.
        Two or more agreeing checks mark a routine reading as “Sources agree”.
      </small>
    </div>
  );
}

export default function SourceEvidence({ sources, dateLabel }) {
  const described = sources.map((s) => ({ source: s, ...describeSource(s) }));

  return (
    <>
      <Agreement described={described} />
      {described.map((d, index) => {
        const Icon = d.icon;
        const rows = d.rows.filter(([, value]) => value);
        return (
          <div className="source-card" key={d.source.source_id ?? `${d.title}-${index}`}>
            <div className="source-card-head">
              <span className="source-avatar"><Icon size={15} /></span>
              <span className="source-card-title">
                <strong>{d.title}</strong>
                <small>{d.source.source_timestamp ? dateLabel(d.source.source_timestamp) : 'Time not recorded'}</small>
              </span>
              {d.badge && <span className={`source-badge ${d.kind}`}>{d.badge}</span>}
            </div>
            {d.method && <p className="source-method">{d.method}</p>}
            {rows.length > 0 && (
              <dl className="source-readings">
                {rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
              </dl>
            )}
            {d.text && <p className="source-text">{d.text}</p>}
            {d.source.source_url && (
              <a className="source-link" href={d.source.source_url} target="_blank" rel="noreferrer">Open original source <ExternalLink size={13} /></a>
            )}
            {!d.source.source_url && d.link && (
              <a className="source-link" href={d.link.href} target="_blank" rel="noreferrer">{d.link.label} <ExternalLink size={13} /></a>
            )}
            {d.original && (
              <details className="source-original">
                <summary>{d.original.label}</summary>
                <code>{d.original.text}</code>
              </details>
            )}
          </div>
        );
      })}
    </>
  );
}
