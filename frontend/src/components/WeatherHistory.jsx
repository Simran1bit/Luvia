import { useEffect, useMemo, useRef, useState } from 'react';
import { LineChart, Line, XAxis, YAxis, Tooltip, CartesianGrid, ReferenceLine } from 'recharts';
import { Thermometer, CloudRain, Wind, Factory, LoaderCircle, CloudOff } from 'lucide-react';
import { getWeatherHistory } from '../services/weatherHistoryService';
import { aqiCategory } from '../services/airQualityService';

// ---------------------------------------------------------------------------
// "Last 7 days" for the selected place: one smooth line chart per tab.
// Each chart carries LUVIA's own hazard limit as a dashed line (shown only when
// the values come near it), so the viewer sees how close the place came to a hazard.
// ---------------------------------------------------------------------------

const INK = '#142f50';
const MUTED = '#6d8199';
const GRID = '#e7edf3';
const LIMIT = '#b42318';

const dayLabel = (iso, today) => (today ? 'Today'
  : new Date(`${iso}T12:00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric' }));
const longDay = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });
const fmt = (v, d = 1) => (v == null ? '–' : Number(v).toFixed(d).replace(/\.0$/, ''));
const valid = (days, key) => days.filter((d) => d[key] != null);
const peak = (days, key) => valid(days, key).reduce((a, b) => (b[key] > a[key] ? b : a), valid(days, key)[0]);

const TABS = [
  {
    key: 'temp', label: 'Temperature', icon: Thermometer, unit: '°C',
    lines: [
      { key: 'tmax', name: 'Daily high', color: '#e8590c' },
      { key: 'tmin', name: 'Daily low', color: '#2b7bd6' }
    ],
    limits: (days) => {
      const hi = Math.max(...valid(days, 'tmax').map((d) => d.tmax));
      const lo = Math.min(...valid(days, 'tmin').map((d) => d.tmin));
      const out = [];
      if (hi >= 34) out.push({ y: 40, label: 'Heat wave 40 °C' });
      if (lo <= 9) out.push({ y: 4, label: 'Cold 4 °C' });
      return out;
    },
    takeaway: (days) => {
      const w = peak(days, 'tmax');
      const highs = valid(days, 'tmax').map((d) => d.tmax);
      const lows = valid(days, 'tmin').map((d) => d.tmin);
      if (!w) return null;
      const heat = highs.filter((t) => t >= 40).length;
      const cold = lows.filter((t) => t <= 4).length;
      const hazard = heat ? `${heat} day${heat > 1 ? 's' : ''} at heat-wave level (40 °C or more).`
        : cold ? `${cold} night${cold > 1 ? 's' : ''} at cold level (4 °C or less).`
          : 'No day reached a heat or cold hazard level.';
      return `Highs ${fmt(Math.min(...highs))}–${fmt(Math.max(...highs))} °C, lows ${fmt(Math.min(...lows))}–${fmt(Math.max(...lows))} °C. Warmest: ${longDay(w.date)} (${fmt(w.tmax)} °C). ${hazard}`;
    }
  },
  {
    key: 'rain', label: 'Rainfall', icon: CloudRain, unit: 'mm',
    lines: [{ key: 'rain', name: 'Rain in the day', color: '#2b7bd6' }],
    limits: (days) => (Math.max(...valid(days, 'rain').map((d) => d.rain)) >= 35 ? [{ y: 64.5, label: 'Heavy rain 64.5 mm' }] : []),
    takeaway: (days) => {
      const r = valid(days, 'rain');
      const total = r.reduce((a, d) => a + d.rain, 0);
      const rainy = r.filter((d) => d.rain >= 2.5).length;
      if (total < 0.5) return 'No rain in the last 7 days.';
      const w = peak(days, 'rain');
      const heavy = r.filter((d) => d.rain >= 64.5).length;
      return `${fmt(total)} mm in total, ${rainy} rainy day${rainy === 1 ? '' : 's'} (2.5 mm or more). Wettest: ${longDay(w.date)} (${fmt(w.rain)} mm). ${heavy ? `${heavy} heavy-rain day${heavy > 1 ? 's' : ''} (64.5 mm or more).` : 'No heavy-rain day.'}`;
    }
  },
  {
    key: 'aqi', label: 'Air quality', icon: Factory, unit: 'AQI',
    lines: [{ key: 'aqi', name: 'AQI (CPCB)', color: '#5b6b7d', aqiDots: true }],
    limits: (days) => (Math.max(...valid(days, 'aqi').map((d) => d.aqi)) >= 140 ? [{ y: 200, label: 'Poor 200' }] : []),
    takeaway: (days) => {
      const a = valid(days, 'aqi');
      if (!a.length) return null;
      const w = peak(days, 'aqi');
      const bad = a.filter((d) => d.aqi > 200).length;
      return `AQI ${Math.min(...a.map((d) => d.aqi))}–${w.aqi}. Worst: ${longDay(w.date)} (${w.aqi}, ${w.aqiCategory}, mostly ${w.aqiDominant}). ${bad ? `${bad} of ${a.length} days above 200 (Poor or worse).` : 'No day above 200 (Poor).'}`;
    }
  },
  {
    key: 'wind', label: 'Wind gusts', icon: Wind, unit: 'km/h',
    lines: [{ key: 'gust', name: 'Strongest gust', color: '#0f7c80' }],
    limits: (days) => (Math.max(...valid(days, 'gust').map((d) => d.gust)) >= 40 ? [{ y: 62, label: 'Strong wind 62 km/h' }] : []),
    takeaway: (days) => {
      const w = peak(days, 'gust');
      if (!w) return null;
      const strong = valid(days, 'gust').filter((d) => d.gust >= 62).length;
      return `Strongest gust: ${fmt(w.gust)} km/h on ${longDay(w.date)}. ${strong ? `${strong} day${strong > 1 ? 's' : ''} with strong wind (62 km/h or more).` : 'No strong-wind day (62 km/h).'}`;
    }
  }
];

/** Open on the tab that matches the incident's own hazard. */
function defaultTab(event) {
  const t = `${event?.event_type || ''} ${event?.title || ''}`.toLowerCase();
  if (/rain|flood|thunder|storm|cyclone/.test(t)) return 'rain';
  if (/wind|gust|squall/.test(t)) return 'wind';
  if (/air|aqi|pollution|smog/.test(t)) return 'aqi';
  return 'temp';
}

/** Width of an element, kept up to date (the chart is drawn at exactly this width). */
function useWidth() {
  const ref = useRef(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    const update = () => setWidth(el.clientWidth);
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  });
  return [ref, width];
}

/** Round axis: a "nice" step (1, 2, 2.5, 5 x 10^n) giving about 4 intervals. */
function niceAxis(lo, hi, floorZero) {
  if (floorZero) lo = 0;
  if (hi - lo < 1) hi = lo + 1;
  const raw = (hi - lo) / 4;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((m) => m >= raw);
  const start = Math.floor(lo / step) * step;
  const end = Math.ceil(hi / step) * step;
  const ticks = [];
  for (let t = start; t <= end + step / 2; t += step) ticks.push(Math.round(t * 100) / 100);
  return { domain: [start, end], ticks };
}

function AqiDot({ cx, cy, payload }) {
  if (cx == null || cy == null || payload?.aqi == null) return null;
  const color = aqiCategory(payload.aqiCategory)?.color || '#5b6b7d';
  return <circle cx={cx} cy={cy} r={5} fill={color} stroke="#fff" strokeWidth={2} />;
}

function HistoryTooltip({ active, payload, tab }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div className="wh-tip">
      <strong>{longDay(d.date)}{d.today ? ' (today)' : ''}</strong>
      {tab.key === 'aqi'
        ? <span>AQI {d.aqi ?? '–'}{d.aqiCategory ? ` · ${d.aqiCategory}` : ''}{d.aqiDominant ? ` · mostly ${d.aqiDominant}` : ''}</span>
        : tab.lines.map((l) => (
          <span key={l.key}><i style={{ background: l.color }} />{l.name}: {fmt(d[l.key])} {tab.unit}</span>
        ))}
    </div>
  );
}

export default function WeatherHistory({ event }) {
  const lat = Number(event?.latitude);
  const lon = Number(event?.longitude);
  const hasPlace = Number.isFinite(lat) && Number.isFinite(lon);
  const [state, setState] = useState({ loading: true, error: null, data: null });
  const [active, setActive] = useState(() => defaultTab(event));

  useEffect(() => { setActive(defaultTab(event)); }, [event?.id]);
  useEffect(() => {
    if (!hasPlace) return undefined;
    let cancelled = false;
    setState({ loading: true, error: null, data: null });
    getWeatherHistory(lat, lon)
      .then((data) => { if (!cancelled) setState({ loading: false, error: null, data }); })
      .catch((err) => { if (!cancelled) setState({ loading: false, error: err?.message || 'Could not load', data: null }); });
    return () => { cancelled = true; };
  }, [lat, lon, hasPlace]);

  const days = useMemo(() => (state.data?.days || []).map((d) => ({ ...d, label: dayLabel(d.date, d.today) })), [state.data]);
  const tabs = TABS.filter((t) => t.key !== 'aqi' || valid(days, 'aqi').length > 0 || state.loading);
  const tab = tabs.find((t) => t.key === active) || tabs[0];
  const hasData = tab && tab.lines.some((l) => valid(days, l.key).length > 0);
  const limits = hasData ? tab.limits(days) : [];
  const takeaway = hasData ? tab.takeaway(days) : null;
  const [chartRef, chartWidth] = useWidth();
  const axis = useMemo(() => {
    if (!hasData) return null;
    const vals = tab.lines.flatMap((l) => valid(days, l.key).map((d) => d[l.key])).concat(limits.map((l) => l.y));
    return niceAxis(Math.min(...vals), Math.max(...vals), tab.key !== 'temp');
  }, [hasData, tab, days, limits]);

  if (!hasPlace) {
    return <div className="wh wh-empty"><CloudOff size={18} /><span>This record has no coordinates, so its weather history can't be shown.</span></div>;
  }

  return (
    <div className="wh">
      <div className="wh-head">
        <h3>Last 7 days at {event.city || 'this place'}</h3>
      </div>
      <div className="wh-tabs" role="tablist">
        {tabs.map((t) => {
          const Icon = t.icon;
          return (
            <button key={t.key} role="tab" aria-selected={t.key === tab.key}
              className={t.key === tab.key ? 'on' : ''} onClick={() => setActive(t.key)}>
              <Icon size={14} /> {t.label}
            </button>
          );
        })}
      </div>

      {state.loading && <p className="wh-status"><LoaderCircle size={16} className="spin" /> Loading the last 7 days…</p>}
      {state.error && <p className="wh-status"><CloudOff size={16} /> Weather history could not be loaded ({state.error}).</p>}

      {hasData && (
        <>
          {takeaway && <p className="wh-takeaway">{takeaway}</p>}
          <div className="wh-legend">
            {tab.lines.map((l) => <span key={l.key}><i style={{ background: l.color }} />{l.name}</span>)}
            <span className="wh-unit">in {tab.unit === 'AQI' ? 'CPCB AQI' : tab.unit}</span>
          </div>
          {tab.key === 'aqi' && <p className="wh-note">Dot colour = CPCB category (green Good → maroon Severe).</p>}
          <div className="wh-chart" ref={chartRef}>
            {chartWidth > 0 && (
              <LineChart width={chartWidth} height={210} data={days} margin={{ top: 14, right: 16, bottom: 0, left: -8 }}>
                <CartesianGrid stroke={GRID} vertical={false} />
                <XAxis dataKey="label" stroke="#c9d4df" tick={{ fill: MUTED, fontSize: 13 }} tickLine={false} interval={0} padding={{ left: 12, right: 18 }} />
                <YAxis stroke="#c9d4df" tick={{ fill: MUTED, fontSize: 13 }} tickLine={false} width={44}
                  domain={axis.domain} ticks={axis.ticks} interval={0} />
                <Tooltip content={<HistoryTooltip tab={tab} />} cursor={{ stroke: '#9fb3c8', strokeDasharray: '3 3' }} />
                {limits.map((l) => (
                  <ReferenceLine key={l.y} y={l.y} stroke={LIMIT} strokeDasharray="5 4" strokeOpacity={0.7}
                    label={{ value: l.label, position: 'insideTopLeft', fill: LIMIT, fontSize: 12, fontWeight: 600 }} />
                ))}
                {tab.lines.map((l) => (
                  <Line key={l.key} type="monotone" dataKey={l.key} name={l.name} stroke={l.color} strokeWidth={2.5}
                    dot={l.aqiDots ? <AqiDot /> : { r: 4, fill: l.color, stroke: '#fff', strokeWidth: 2 }}
                    activeDot={{ r: 6 }} connectNulls isAnimationActive={false} />
                ))}
              </LineChart>
            )}
          </div>
        </>
      )}
      {!state.loading && !state.error && !hasData && <p className="wh-status"><CloudOff size={16} /> No data for this chart.</p>}

      <small className="wh-source">
        {tab?.key === 'aqi'
          ? 'Open-Meteo air-quality model (CAMS, about 40 km grid), turned into India’s CPCB AQI per day. An estimate, not a ground station.'
          : 'Open-Meteo, daily values for this location.'}
        {' '}Today includes the forecast for the rest of the day.
      </small>
    </div>
  );
}
