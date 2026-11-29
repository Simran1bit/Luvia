import { useMemo, useState } from 'react';
import {
  ResponsiveContainer, AreaChart, Area, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid, LabelList, ReferenceLine
} from 'recharts';
import { Info, MapPin, ShieldCheck, AlertTriangle, CloudLightning, Lightbulb, Table2 } from 'lucide-react';
import { aqiCategory } from '../../services/airQualityService';
import { VERIFICATION, normalizeSeverity, normalizeVerification, severityRank } from '../../constants/severity';
import { dayOne, isRealWarning } from '../../services/imdWarningService';
import './analytics.css';

// ---------------------------------------------------------------------------
// Analytics: what the last 48 hours of LUVIA readings and today's official IMD
// warnings say, one question per chart. Every chart has a one-line takeaway
// computed from the data, simple "how to read this" pointers, and a table.
//
// Colours (validated for colour-blind readers with the dataviz palette checker):
//   one-series bars ......... blue  #257de0
//   trend: medium+ / high+ .. blue  #257de0 / orange #f47230
//   severity ................ low #3b82f6 · medium #f59e0b · high/critical #ef4444  (same as the map)
//   IMD levels .............. yellow #d9b300 · orange #ea5a1a · red #b71c1c
//   trust ................... verified #14966e · corroborated #2f83d6 · needs review #e99a1a · unverified gray
// ---------------------------------------------------------------------------

const C = {
  blue: '#257de0', orange: '#f47230',
  ink: '#142f50', muted: '#6d8199', grid: '#e7edf3', axis: '#c9d4df'
};
const SEV = [
  { key: 'low', label: 'Low (normal)', color: '#3b82f6' },
  { key: 'medium', label: 'Medium', color: '#f59e0b' },
  { key: 'high', label: 'High / critical', color: '#ef4444' }
];
const TRUST = [
  { key: 'verified', label: 'Confirmed danger', color: '#14966e' },
  { key: 'corroborated', label: 'Sources agree', color: '#2f83d6' },
  { key: 'needs_review', label: 'Needs review', color: '#e99a1a' },
  { key: 'unverified', label: 'Not confirmed', color: '#a3b0bf' }
];
const IMD_LEVELS = [
  { key: 2, name: 'yellow', label: 'Yellow · watch', color: '#d9b300' },
  { key: 3, name: 'orange', label: 'Orange · alert', color: '#ea5a1a' },
  { key: 4, name: 'red', label: 'Red · warning', color: '#b71c1c' }
];
const HAZARD_NAMES = {
  heavy_rainfall: 'Heavy rainfall', thunderstorm: 'Thunderstorm', heat: 'Heat', cold_wave: 'Cold',
  strong_wind: 'Strong wind', snow: 'Snow', fog: 'Fog / low visibility'
};

// Air pollution counts as a hazard above AQI 200 (CPCB "Poor": most people feel discomfort).
const AQI_HAZARD = 200;

const placeKey = (e) => `${e.city ?? ''}|${e.state ?? ''}`;
const time = (e) => Date.parse(e.timestamp) || 0;
const sevBucket = (s) => (severityRank(s) >= 3 ? 'high' : normalizeSeverity(s) === 'medium' ? 'medium' : 'low');
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const hourLabel = (d) => d.toLocaleTimeString('en-IN', { hour: 'numeric', hour12: true }).replace(' ', ' ');
const dayLabel = (d) => d.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });

// ---- data shaping -----------------------------------------------------------
function latestPerPlace(events) {
  const latest = new Map();
  for (const e of events) {
    const k = placeKey(e);
    if (!latest.has(k) || time(e) > time(latest.get(k))) latest.set(k, e);
  }
  return [...latest.values()];
}

const SLOT = 15 * 60000;              // LUVIA records every 15 minutes
const MIN_READINGS_PER_UPDATE = 20;    // a full update covers 58 cities; fewer = a stray airport-only event
const clock = (d) => d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', hour12: true });
const dayShort = (d) => d.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });

function duration(ms) {
  const h = ms / 3600000;
  if (h >= 24) return `${Math.round(h / 24 * 10) / 10} days`;
  if (h >= 1) return `${Math.round(h)} h`;
  return `${Math.round(ms / 60000)} min`;
}

/**
 * Flagged places at every 15-minute update LUVIA actually recorded (last 48 h).
 *
 * LUVIA runs on a local server that is not on all the time. Instead of drawing
 * hours of empty axis, only recorded updates are plotted; each "server off"
 * stretch becomes one narrow break point (null breaks the line) labelled with
 * how long it lasted. Returns { points, sessions, recordedMs }.
 */
function flaggedTrend(events) {
  const from = Date.now() - 48 * 3600000;
  const slots = new Map();
  for (const e of events) {
    const t = time(e);
    if (t < from) continue;
    const s = Math.floor(t / SLOT) * SLOT;
    if (!slots.has(s)) slots.set(s, { readings: 0, medium: new Set(), high: new Set() });
    const slot = slots.get(s);
    slot.readings += 1;
    const rank = severityRank(e.severity);
    if (rank >= 2) slot.medium.add(placeKey(e));
    if (rank >= 3) slot.high.add(placeKey(e));
  }

  const points = [];
  let prev = null;
  let sessions = 0;
  let recordedMs = 0;
  let sinceStart = 0;
  for (const t of [...slots.keys()].sort((a, b) => a - b)) {
    const slot = slots.get(t);
    if (slot.readings < MIN_READINGS_PER_UPDATE) continue;
    const newSession = prev === null || t - prev > 3 * SLOT; // a missed run or two is not a break
    if (newSession && prev !== null) {
      points.push({ key: `gap-${t}`, gap: duration(t - prev), full: 'Break in recording', tick: null, medium: null, high: null });
    }
    if (newSession) { sessions += 1; sinceStart = 0; } else { recordedMs += t - prev; sinceStart += 1; }
    const d = new Date(t);
    points.push({
      key: String(t),
      // Session start: time + day on two lines. Hour marks only once clear of it (no overlap).
      tick: newSession ? { time: clock(d), day: dayShort(d) }
        : d.getMinutes() === 0 && sinceStart >= 3 ? { time: hourLabel(d) } : null,
      full: `${dayLabel(d)}, ${clock(d)}`,
      medium: slot.medium.size, high: slot.high.size
    });
    prev = t;
  }
  return { points, sessions, recordedMs };
}

function latestImd(warnings) {
  // One record per district: the newest issue date.
  const byDistrict = new Map();
  for (const w of warnings || []) {
    const cur = byDistrict.get(w.district);
    if (!cur || String(w.issueDate) > String(cur.issueDate)) byDistrict.set(w.district, w);
  }
  return [...byDistrict.values()];
}

// ---- small pieces -------------------------------------------------------------
function ChartTooltip({ active, payload, label, titleKey, unit = 'places' }) {
  if (!active || !payload?.length) return null;
  const title = titleKey ? payload[0].payload[titleKey] : label;
  if (payload.every((p) => p.value === null || p.value === undefined)) {
    return (
      <div className="ax-tooltip">
        <div className="ax-tooltip-title">{title}</div>
        <div className="ax-tooltip-sub">
          {payload[0].payload.gap ? `The LUVIA server was off for ${payload[0].payload.gap}; no readings.` : 'No readings.'}
        </div>
      </div>
    );
  }
  return (
    <div className="ax-tooltip">
      <div className="ax-tooltip-title">{title}</div>
      {payload.map((p) => (
        <div key={p.dataKey} className="ax-tooltip-row">
          <i style={{ background: p.color || p.fill }} />
          <strong>{p.value}</strong>
          <span>{p.name} {unit}</span>
        </div>
      ))}
    </div>
  );
}

function Legend({ items, line = false }) {
  return (
    <div className="ax-legend">
      {items.map((it) => (
        <span key={it.label}><i className={line ? 'line' : ''} style={{ background: it.color }} />{it.label}</span>
      ))}
    </div>
  );
}

function Card({ icon: Icon, title, question, insight, points, children, table, wide = false }) {
  const [open, setOpen] = useState(null); // null | 'how' | 'table'
  const hasTable = table && table.rows.length > 0;
  return (
    <section className={`panel ax-card ${wide ? 'wide' : ''}`}>
      <header className="ax-head">
        <span className="ax-icon"><Icon size={17} /></span>
        <div>
          <h2>{title}</h2>
          <p>{question}</p>
        </div>
      </header>
      {insight && <p className="ax-insight"><Lightbulb size={15} /><span>{insight}</span></p>}
      <div className="ax-body">{children}</div>
      {/* The explanation and the raw numbers stay folded away until asked for,
          so each card shows just the chart and its one-line takeaway. */}
      <div className="ax-toggles">
        <button type="button" className={`ax-toggle ${open === 'how' ? 'on' : ''}`} aria-expanded={open === 'how'}
          onClick={() => setOpen(open === 'how' ? null : 'how')}>
          <Info size={14} />{open === 'how' ? 'Hide explanation' : 'How to read this chart'}
        </button>
        {hasTable && (
          <button type="button" className={`ax-toggle ${open === 'table' ? 'on' : ''}`} aria-expanded={open === 'table'}
            onClick={() => setOpen(open === 'table' ? null : 'table')}>
            <Table2 size={14} />{open === 'table' ? 'Hide the numbers' : 'See the numbers'}
          </button>
        )}
      </div>
      {open === 'how' && (
        <ul className="ax-points">
          {points.map((p) => <li key={p}>{p}</li>)}
        </ul>
      )}
      {open === 'table' && hasTable && (
        <div className="ax-table">
          <table>
            <thead><tr>{table.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
            <tbody>{table.rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{v}</td>)}</tr>)}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** One whole split into parts: a tall segmented bar with the count printed inside. */
function SegmentedBar({ parts, total, unit }) {
  return (
    <div className="ax-seg-wrap">
      <div className="ax-seg" role="img" aria-label={parts.map((p) => `${p.label}: ${p.value} ${unit}`).join(', ')}>
        {parts.filter((p) => p.value > 0).map((p) => {
          const share = (p.value / total) * 100;
          return (
            <span key={p.key} style={{ flexGrow: p.value, background: p.color }}
              title={`${p.label}: ${p.value} ${unit} (${Math.round(share)}%)`}>
              {share >= 9 && <b style={{ color: p.textDark ? '#0b0b0b' : '#fff' }}>{p.value}</b>}
            </span>
          );
        })}
      </div>
      <div className="ax-legend">
        {parts.map((p) => (
          <span key={p.key} className={p.value ? '' : 'zero'}>
            <i style={{ background: p.color }} />{p.label}{(p.value / total) * 100 < 9 ? ` · ${p.value}` : ''}
          </span>
        ))}
      </div>
    </div>
  );
}

function Empty({ children }) {
  return <div className="ax-empty">{children}</div>;
}

const axis = { stroke: C.axis, tick: { fill: C.muted, fontSize: 14 }, tickLine: false };

// ---- page -------------------------------------------------------------------
export default function AnalyticsPage({ events, imd, air }) {
  const places = useMemo(() => latestPerPlace(events), [events]);

  const airNow = useMemo(
    () => (air?.cities || []).filter((c) => c.aqi != null).sort((a, b) => b.aqi - a.aqi),
    [air?.cities]
  );
  const { points: trend, sessions, recordedMs } = useMemo(() => flaggedTrend(events), [events]);
  const tickOf = useMemo(() => new Map(trend.map((p) => [p.key, p.tick])), [trend]);

  const severityNow = useMemo(() => {
    const counts = { low: 0, medium: 0, high: 0 };
    places.forEach((e) => { counts[sevBucket(e.severity)] += 1; });
    return SEV.map((s) => ({ ...s, value: counts[s.key], textDark: s.key === 'medium' }));
  }, [places]);

  // Airports report at :00 and :30, so only those readings get cross-checked; the
  // :15 / :45 readings in between never do. Judging a place by its newest reading
  // alone would swing between "25 confirmed" and "0" every 15 minutes, so each
  // place is judged by its best-checked reading within its last hour.
  const trustNow = useMemo(() => {
    const latest = new Map(places.map((e) => [placeKey(e), time(e)]));
    const best = new Map();
    for (const e of events) {
      const k = placeKey(e);
      if (!latest.has(k) || latest.get(k) - time(e) > 3600000) continue;
      const s = normalizeVerification(e.verification_status);
      const status = s === 'pending' ? 'needs_review' : TRUST.some((t) => t.key === s) ? s : 'unverified';
      const cur = best.get(k);
      if (!cur || (VERIFICATION[status]?.rank ?? 0) > (VERIFICATION[cur]?.rank ?? 0)) best.set(k, status);
    }
    const counts = Object.fromEntries(TRUST.map((t) => [t.key, 0]));
    best.forEach((status) => { counts[status] += 1; });
    return TRUST.map((t) => ({ ...t, value: counts[t.key], textDark: t.key === 'needs_review' }));
  }, [events, places]);

  // Every hazard LUVIA watches is listed, with 0 for those that did not happen, so
  // "only cold" reads as "we watch 8 hazards and only cold occurred".
  // Air pollution is one of them: cities whose latest CPCB AQI is Poor or worse
  // (above 200, where most people feel discomfort), listed worst first with their AQI.
  const hazards = useMemo(() => {
    const map = new Map(Object.keys(HAZARD_NAMES).map((k) => [k, new Set()]));
    for (const e of events) {
      if (map.has(e.event_type)) map.get(e.event_type).add(e.city || '?');
    }
    const weather = [...map].map(([k, cities]) => ({ name: HAZARD_NAMES[k], short: HAZARD_NAMES[k].toLowerCase(), places: cities.size, cities: [...cities].sort() }));
    const polluted = airNow.filter((c) => c.aqi > AQI_HAZARD);
    const airRow = {
      name: 'Air pollution', short: 'air pollution (AQI above 200)', air: true, places: polluted.length,
      cities: polluted.map((c) => `${c.city} ${c.aqi}`),
      detail: polluted.map((c) => ({ city: c.city, aqi: c.aqi, category: c.category }))
    };
    return [...weather, airRow].sort((a, b) => b.places - a.places || a.name.localeCompare(b.name));
  }, [events, airNow]);
  const hazardsSeen = hazards.filter((h) => h.places > 0);

  const states = useMemo(() => {
    const map = new Map();
    for (const e of events) {
      if (severityRank(e.severity) < 2 || !e.state) continue;
      if (!map.has(e.state)) map.set(e.state, new Set());
      map.get(e.state).add(e.city || '?');
    }
    return [...map].map(([name, cities]) => ({ name, places: cities.size, cities: [...cities].sort() }))
      .sort((a, b) => b.places - a.places || a.name.localeCompare(b.name)).slice(0, 8);
  }, [events]);

  const imdLatest = useMemo(() => latestImd(imd?.warnings), [imd?.warnings]);

  const imdToday = useMemo(() => {
    const types = new Map();
    for (const w of imdLatest) {
      const d = dayOne(w);
      if (!isRealWarning(d)) continue;
      for (const t of d.warningTypes) {
        if (t === 'No Warning') continue;
        if (!types.has(t)) types.set(t, { name: t, 2: 0, 3: 0, 4: 0 });
        types.get(t)[d.colorCode] += 1;
      }
    }
    return [...types.values()].map((r) => ({ ...r, total: r[2] + r[3] + r[4] }))
      .sort((a, b) => b.total - a.total).slice(0, 8);
  }, [imdLatest]);

  const imdDays = useMemo(() => {
    const issue = imdLatest.map((w) => w.issueDate).filter(Boolean).sort().pop();
    const base = issue ? new Date(`${issue}T00:00:00`) : new Date();
    return [1, 2, 3, 4, 5].map((n) => {
      const date = new Date(base.getTime() + (n - 1) * 86400000);
      const row = { day: n, label: n === 1 ? 'Today' : n === 2 ? 'Tomorrow' : date.toLocaleDateString('en-IN', { weekday: 'short' }),
        full: `Day ${n} · ${dayLabel(date)}`, 2: 0, 3: 0, 4: 0 };
      for (const w of imdLatest) {
        const d = w.days?.find((x) => x.day === n);
        if (isRealWarning(d)) row[d.colorCode] += 1;
      }
      row.total = row[2] + row[3] + row[4];
      return row;
    });
  }, [imdLatest]);

  // ---- headline numbers
  const flaggedNow = severityNow[1].value + severityNow[2].value;
  const confirmedNow = trustNow[0].value + trustNow[1].value;
  const imdSevereToday = imdDays[0] ? imdDays[0][3] + imdDays[0][4] : 0;
  const covered = trend.filter((p) => p.medium !== null);
  const nowPoint = covered[covered.length - 1] || { medium: 0, high: 0 };
  const peak = covered.reduce((best, p) => (p.medium > best.medium ? p : best), covered[0] || { medium: 0 });
  const gaps = trend.filter((p) => p.gap);
  const gapNote = sessions > 1
    ? ` Recorded in ${sessions} sessions (${covered.length} updates, about ${duration(recordedMs + sessions * SLOT)} in total).`
    : '';
  const worstDay = imdDays.reduce((best, d) => (d.total > best.total ? d : best), imdDays[0] || { total: 0 });
  const demo = events.some((e) => e.demo);

  return (
    <div className="page-stack ax-page">
      <div className="page-title">
        <div>
          <span className="eyebrow">WEATHER INTELLIGENCE</span>
          <h1>Analytics overview</h1>
          <p>What the last 48 hours of LUVIA readings and today's official IMD warnings tell us, one question per chart.</p>
        </div>
        <span className="data-tag">{demo ? 'DEMO DATA' : 'LIVE DATA · LAST 48 H'}</span>
      </div>

      <div className="ax-kpis">
        <div className="ax-kpi"><MapPin size={16} /><span>Places watched</span><strong>{places.length}</strong><small>cities with a live reading</small></div>
        <div className="ax-kpi warn"><AlertTriangle size={16} /><span>Flagged right now</span><strong>{flaggedNow}</strong><small>medium or worse in the latest reading</small></div>
        <div className="ax-kpi good"><ShieldCheck size={16} /><span>Confirmed by 2+ sources</span><strong>{confirmedNow}</strong><small>verified or corroborated in the last hour</small></div>
        <div className="ax-kpi alert"><CloudLightning size={16} /><span>IMD orange / red today</span><strong>{imdSevereToday}</strong><small>districts across India</small></div>
      </div>

      <div className="ax-grid">
        <Card wide icon={AlertTriangle} title="Flagged places over time"
          question="How many places needed attention at each 15-minute update LUVIA recorded in the last 48 hours?"
          insight={(peak.medium
            ? `Right now ${plural(nowPoint.medium, 'place')} ${nowPoint.medium === 1 ? 'is' : 'are'} flagged (${nowPoint.high} high). The busiest moment was ${peak.full}, with ${plural(peak.medium, 'place')}.`
            : covered.length
              ? 'No place was flagged medium or worse: the weather has been calm everywhere LUVIA watches.'
              : 'No readings in the last 48 hours.') + gapNote}
          points={[
            'Each point is one LUVIA update (every 15 minutes). The height is how many cities were medium severity or worse at that moment.',
            'The orange line counts only the serious ones (high or critical).',
            'LUVIA records while its server is running. A grey line with a label like "18 h off" marks a break; that time is skipped so the recorded sessions sit side by side.'
          ]}
          table={{ columns: ['Hour', 'Medium or worse', 'High or critical'], rows: covered.map((t) => [t.full, t.medium, t.high]) }}>
          <Legend line items={[{ label: 'Medium or worse', color: C.blue }, { label: 'High or critical', color: C.orange }]} />
          <div className="ax-chart tall">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={trend} margin={{ top: 8, right: 34, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="axBlue" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={C.blue} stopOpacity={0.22} />
                    <stop offset="100%" stopColor={C.blue} stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke={C.grid} vertical={false} />
                <XAxis dataKey="key" {...axis} interval={0} height={46} tick={<TrendTick tickOf={tickOf} />} />
                {gaps.map((g) => (
                  <ReferenceLine key={g.key} x={g.key} stroke={C.axis} strokeWidth={1}
                    label={{ value: `${g.gap} off`, position: 'insideTop', fill: C.muted, fontSize: 13, fontWeight: 600 }} />
                ))}
                <YAxis {...axis} axisLine={false} allowDecimals={false} width={44} />
                <Tooltip content={<ChartTooltip titleKey="full" />} cursor={{ stroke: C.axis, strokeWidth: 1 }} />
                <Area isAnimationActive={false} type="monotone" dataKey="medium" name="Medium or worse" stroke={C.blue} strokeWidth={2}
                  fill="url(#axBlue)" dot={loneDot(trend, 'medium', C.blue)} activeDot={{ r: 5, stroke: '#fff', strokeWidth: 2 }} />
                <Area isAnimationActive={false} type="monotone" dataKey="high" name="High or critical" stroke={C.orange} strokeWidth={2}
                  fill="none" dot={loneDot(trend, 'high', C.orange)} activeDot={{ r: 5, stroke: '#fff', strokeWidth: 2 }} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card icon={Info} title="How serious is it right now?"
          question="Every place's latest reading, sorted by severity."
          insight={places.length
            ? `${severityNow[0].value} of ${places.length} places are normal. ${flaggedNow ? `${plural(flaggedNow, 'place')} need${flaggedNow === 1 ? 's' : ''} attention.` : 'Nothing needs attention.'}`
            : null}
          points={[
            'One block per severity level; its width is how many places are at that level.',
            'Severity uses official IMD limits, e.g. 64.5 mm of rain in 24 h is "heavy" (medium), 45 °C is a heat wave (high).',
            'An IMD orange or red warning for the district also raises a place to high.'
          ]}
          table={{ columns: ['Severity', 'Places'], rows: severityNow.map((s) => [s.label, s.value]) }}>
          {places.length ? <SegmentedBar parts={severityNow} total={places.length} unit="places" /> : <Empty>No readings loaded.</Empty>}
        </Card>

        <Card icon={ShieldCheck} title="Can we trust the readings?"
          question="How many places are confirmed by independent sources right now."
          insight={places.length
            ? `${confirmedNow} of ${places.length} places are confirmed by an airport station, the weather model and/or radar agreeing.${trustNow[2].value ? ` ${plural(trustNow[2].value, 'place')} need${trustNow[2].value === 1 ? 's' : ''} a human check.` : ''}`
            : null}
          points={[
            'Confirmed danger: a real hazard confirmed by two independent sources (e.g. an IMD warning plus a matching measurement), or by a reviewer. Only used for dangers, so it is small on calm days.',
            'Sources agree: a normal reading that 2 or more independent sources (airport, model, radar) agree on.',
            'Needs review: something serious that is not confirmed, or sources that disagree. Not confirmed is not bad; it just has no second source to compare with yet.',
            'Airports report every 30 minutes, so each place is judged by its best-checked reading in the last hour.'
          ]}
          table={{ columns: ['Trust label', 'Places'], rows: trustNow.map((t) => [t.label, t.value]) }}>
          {places.length ? <SegmentedBar parts={trustNow} total={places.length} unit="places" /> : <Empty>No readings loaded.</Empty>}
        </Card>

        <Card icon={CloudLightning} title="What kind of hazards did we measure?"
          question={`LUVIA watches ${hazards.length} kinds of hazard, including air pollution. Which ones showed up?`}
          insight={hazardsSeen.length
            ? `Most common: ${hazardsSeen[0].short}, in ${plural(hazardsSeen[0].places, 'place')} (${hazardsSeen[0].cities.slice(0, 4).join(', ')}${hazardsSeen[0].cities.length > 4 ? ', …' : ''}).${hazardsSeen.length < hazards.length ? ` ${hazards.length - hazardsSeen.length} of the ${hazards.length} hazards did not occur.` : ''}`
            : `None of the ${hazards.length} hazards occurred in the last 48 hours; every reading was within normal limits.`}
          points={[
            'Each bar is a type of hazard; its length is how many different places had it (weather: last 48 hours). A 0 means LUVIA watched for it and it did not happen.',
            `Air pollution counts cities whose latest AQI (India's CPCB scale, 0-500) is above 200, "Poor" or worse. Hover the bar to see each city's AQI. AQI comes from a computer model (CAMS), not ground stations.`,
            'Fog is measured from airport visibility (IMD levels: 500 m or less is moderate fog, under 200 m dense).',
            'Floods, cyclones and landslides appear under Disaster alerts on the Live Map.'
          ]}
          table={{ columns: ['Hazard', 'Places', 'Where'], rows: hazards.map((h) => [h.name, h.places, h.cities.join(', ') || '-']) }}>
          {hazards.length ? (
            <div className="ax-chart" style={{ height: 70 + hazards.length * 38 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={hazards} layout="vertical" margin={{ top: 4, right: 34, left: 4, bottom: 0 }}>
                  <CartesianGrid stroke={C.grid} horizontal={false} />
                  <XAxis type="number" {...axis} allowDecimals={false} domain={[0, (max) => Math.max(1, max)]} />
                  <YAxis type="category" dataKey="name" {...axis} axisLine={false} width={165} />
                  <Tooltip content={<HazardTooltip />} cursor={{ fill: 'rgba(37,125,224,.06)' }} />
                  <Bar isAnimationActive={false} dataKey="places" name="" fill={C.blue} barSize={18} radius={[0, 4, 4, 0]}
                    label={{ position: 'right', fill: C.ink, fontSize: 14, fontWeight: 700 }} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : <Empty>All calm: nothing to chart.</Empty>}
        </Card>

        <Card icon={MapPin} title="Which states had trouble?"
          question="States with places flagged medium or worse in the last 48 hours."
          insight={states.length
            ? `${states[0].name} leads with ${plural(states[0].places, 'flagged place')} (${states[0].cities.join(', ')}).`
            : 'No state had a flagged place in the last 48 hours.'}
          points={[
            'Each bar is a state; its length is how many of its cities were flagged at least once.',
            'LUVIA watches 58 big cities, so a state with more cities can show more.',
            'Hover a bar to see which cities they were.'
          ]}
          table={{ columns: ['State', 'Flagged places', 'Cities'], rows: states.map((s) => [s.name, s.places, s.cities.join(', ')]) }}>
          {states.length ? (
            <div className="ax-chart" style={{ height: 70 + states.length * 38 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={states} layout="vertical" margin={{ top: 4, right: 34, left: 4, bottom: 0 }}>
                  <CartesianGrid stroke={C.grid} horizontal={false} />
                  <XAxis type="number" {...axis} allowDecimals={false} />
                  <YAxis type="category" dataKey="name" {...axis} axisLine={false} width={130} />
                  <Tooltip content={<StateTooltip />} cursor={{ fill: 'rgba(37,125,224,.06)' }} />
                  <Bar isAnimationActive={false} dataKey="places" fill={C.blue} barSize={18} radius={[0, 4, 4, 0]}
                    label={{ position: 'right', fill: C.ink, fontSize: 14, fontWeight: 700 }} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : <Empty>All calm: nothing to chart.</Empty>}
        </Card>

        <Card icon={CloudLightning} title="Today's official IMD warnings"
          question="What IMD is warning about today, across ~700 districts in India."
          insight={imdToday.length
            ? `Most common today: ${imdToday[0].name} (${plural(imdToday[0].total, 'district')}${imdToday[0][3] + imdToday[0][4] ? `, ${imdToday[0][3] + imdToday[0][4]} orange/red` : ''}).`
            : imd?.error ? 'IMD warnings could not be loaded.' : 'IMD has no warning anywhere in India today.'}
          points={[
            'Each bar is a type of warning; its length is how many districts have it today.',
            'Colours are IMD\'s own levels: yellow = be aware, orange = be prepared, red = take action.',
            'One district can have two warnings (e.g. fog and cold), so it can count in two bars.'
          ]}
          table={{ columns: ['Warning', 'Yellow', 'Orange', 'Red'], rows: imdToday.map((r) => [r.name, r[2], r[3], r[4]]) }}>
          <Legend items={IMD_LEVELS} />
          {imdToday.length ? (
            <div className="ax-chart" style={{ height: 70 + imdToday.length * 38 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={imdToday} layout="vertical" margin={{ top: 4, right: 34, left: 4, bottom: 0 }}>
                  <CartesianGrid stroke={C.grid} horizontal={false} />
                  <XAxis type="number" {...axis} allowDecimals={false} />
                  <YAxis type="category" dataKey="name" {...axis} axisLine={false} width={150} />
                  <Tooltip content={<ChartTooltip unit="districts" />} cursor={{ fill: 'rgba(37,125,224,.06)' }} />
                  {IMD_LEVELS.map((l, i) => (
                    <Bar isAnimationActive={false} key={l.key} dataKey={String(l.key)} name={l.label} stackId="imd" fill={l.color} barSize={18}
                      stroke="#fff" strokeWidth={2} radius={i === IMD_LEVELS.length - 1 ? [0, 4, 4, 0] : 0}>
                      {i === IMD_LEVELS.length - 1 && <LabelList dataKey="total" position="right" fill={C.ink} fontSize={14} fontWeight={700} />}
                    </Bar>
                  ))}
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : <Empty>{imd?.loading ? 'Loading IMD warnings…' : 'No IMD warning today.'}</Empty>}
        </Card>

        <Card icon={CloudLightning} title="Is it getting better or worse?"
          question="IMD's warnings for today and the next 4 days."
          insight={worstDay?.total
            ? `${worstDay.day === 1 ? 'Today' : worstDay.full} has the most warned districts (${worstDay.total}${worstDay[3] + worstDay[4] ? `, ${worstDay[3] + worstDay[4]} orange/red` : ''}).`
            : 'IMD expects no warnings in the next 5 days.'}
          points={[
            'Each column is one day; its height is how many districts have a warning that day.',
            'Rising columns mean IMD expects the weather to get worse; falling columns mean it should calm down.',
            'Forecasts further ahead are less certain; IMD updates them every day.'
          ]}
          table={{ columns: ['Day', 'Yellow', 'Orange', 'Red', 'Total'], rows: imdDays.map((d) => [d.full, d[2], d[3], d[4], d.total]) }}>
          <Legend items={IMD_LEVELS} />
          <div className="ax-chart">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={imdDays} margin={{ top: 18, right: 8, left: -18, bottom: 0 }}>
                <CartesianGrid stroke={C.grid} vertical={false} />
                <XAxis dataKey="label" {...axis} />
                <YAxis {...axis} axisLine={false} allowDecimals={false} width={44} />
                <Tooltip content={<ChartTooltip titleKey="full" unit="districts" />} cursor={{ fill: 'rgba(37,125,224,.06)' }} />
                {IMD_LEVELS.map((l, i) => (
                  <Bar isAnimationActive={false} key={l.key} dataKey={String(l.key)} name={l.label} stackId="days" fill={l.color} barSize={24}
                    stroke="#fff" strokeWidth={2} radius={i === IMD_LEVELS.length - 1 ? [4, 4, 0, 0] : 0}>
                    {i === IMD_LEVELS.length - 1 && <LabelList dataKey="total" position="top" fill={C.ink} fontSize={14} fontWeight={700} formatter={(v) => v || ""} />}
                  </Bar>
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      <p className="page-footnote">
        Built from the readings currently loaded on the dashboard (last 48 hours) and the newest IMD district warnings.
        These charts help you see patterns; they are not an official forecast. For decisions, follow IMD and local authorities.
      </p>
    </div>
  );
}

/** X-axis label of the trend: a time, plus the day (bold, second line) where a recording session starts. */
function TrendTick({ x, y, payload, tickOf }) {
  const tick = tickOf.get(payload?.value);
  if (!tick) return null;
  return (
    <g transform={`translate(${x},${y})`}>
      <text dy={14} textAnchor="middle" fill={C.muted} fontSize={14}>{tick.time}</text>
      {tick.day && <text dy={31} textAnchor="middle" fill={C.ink} fontSize={13} fontWeight={700}>{tick.day}</text>}
    </g>
  );
}

/** A dot only on an hour that has data but no neighbour with data; a line alone can't show it. */
function loneDot(data, key, color) {
  return ({ index, cx, cy }) => {
    const lone = data[index]?.[key] !== null && data[index - 1]?.[key] == null && data[index + 1]?.[key] == null;
    return lone && Number.isFinite(cy)
      ? <circle key={`${key}-${index}`} cx={cx} cy={cy} r={4} fill={color} stroke="#fff" strokeWidth={2} />
      : <g key={`${key}-${index}`} />;
  };
}

/** Hazard bar tooltip: how many places, and which (with AQI for air pollution). */
function HazardTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const h = payload[0].payload;
  return (
    <div className="ax-tooltip">
      <div className="ax-tooltip-title">{h.name}</div>
      <div className="ax-tooltip-row"><i style={{ background: C.blue }} /><strong>{h.places}</strong><span>{h.places === 1 ? 'place' : 'places'}</span></div>
      {h.air && h.detail.length > 0 && (
        <div className="ax-tooltip-sub">
          {h.detail.slice(0, 8).map((c) => (
            <div key={c.city} className="ax-aq-line">
              <i style={{ background: aqiCategory(c.category)?.color }} />{c.city}: <b>{c.aqi}</b> {c.category}
            </div>
          ))}
          {h.detail.length > 8 && <div>… and {h.detail.length - 8} more (see the numbers)</div>}
        </div>
      )}
      {!h.air && h.cities.length > 0 && <div className="ax-tooltip-sub">{h.cities.join(', ')}</div>}
      {h.places === 0 && <div className="ax-tooltip-sub">{h.air ? 'No city has AQI above 200 right now.' : 'Did not occur in the last 48 hours.'}</div>}
    </div>
  );
}

function StateTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const s = payload[0].payload;
  return (
    <div className="ax-tooltip">
      <div className="ax-tooltip-title">{s.name}</div>
      <div className="ax-tooltip-row"><i style={{ background: C.blue }} /><strong>{s.places}</strong><span>flagged {s.places === 1 ? 'place' : 'places'}</span></div>
      <div className="ax-tooltip-sub">{s.cities.join(', ')}</div>
    </div>
  );
}
