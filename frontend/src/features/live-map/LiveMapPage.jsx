import React, { useMemo, useRef, useState } from 'react';
import { RefreshCw, X, SlidersHorizontal, CloudRain, CircleHelp, ExternalLink, DatabaseZap } from 'lucide-react';

import StatCard from '../../components/StatCard';
import IndiaMap from '../../components/IndiaMap';
import EventDetails from '../../components/EventDetails';
import EventList from '../../components/EventList';
import StateTreemap from '../../components/StateTreemap';
import OfficialAlertsPanel from './OfficialAlertsPanel';
import LiveWeatherCard from './LiveWeatherCard';
import CitySearch from './CitySearch';
import { groupByLocation } from '../../services/eventGrouping';
import { LIVE_WINDOW_HOURS } from '../../constants/config';
import { isPriority, needsReview, isVerified, isCorroborated, normalizeSeverity, severityRank, normalizeVerification, VERIFICATION } from '../../constants/severity';

const ALL_TYPES = 'All event types';
const ALL_STATUSES = 'All statuses';
const STATUS_OPTIONS = ['verified', 'corroborated', 'needs_review', 'pending', 'unverified'];
const pretty = (s) => String(s).replaceAll('_', ' ');

const eventKey = (e, index) => e.incident_id ?? e.event_id ?? e.id ?? `${e.city}-${e.timestamp}-${index}`;

export default function LiveMapPage({
  events, selected, setSelected, refreshing, loading, error, lastUpdated, onRefresh, mode, onVerify, onReview, imd, air
}) {
  const [search, setSearch] = useState('');
  const [type, setType] = useState(ALL_TYPES);
  const [status, setStatus] = useState(ALL_STATUSES);
  const [severity, setSeverity] = useState('all');
  // Your dataset is mostly historical observations, so "all time" is the sensible default.
  const [range, setRange] = useState('all');
  const [stateFilter, setStateFilter] = useState(null);
  const [showFilters, setShowFilters] = useState(false);

  // Event-type dropdown is built from the data itself (no more hard-coded list that never matches).
  const typeOptions = useMemo(() => {
    const set = new Set(events.map((e) => e.event_type).filter(Boolean));
    return [ALL_TYPES, ...[...set].sort()];
  }, [events]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    // A full city name (e.g. picked from the drop-down) shows only that city,
    // so "Patna" does not also match "Visakhapatnam".
    const exactCity = q && events.some((e) => String(e.city || '').toLowerCase() === q);
    return events.filter((e) => {
      if (range !== 'all') {
        const age = (Date.now() - new Date(e.timestamp).getTime()) / 3600000;
        if (e.timestamp && Number.isFinite(age) && age > Number(range)) return false;
      }
      if (exactCity && String(e.city || '').toLowerCase() !== q) return false;
      if (q && !exactCity && !`${e.city || ''} ${e.state || ''} ${e.event_type || ''} ${e.title || ''}`.toLowerCase().includes(q)) return false;
      if (type !== ALL_TYPES && e.event_type !== type) return false;
      if (status !== ALL_STATUSES && normalizeVerification(e.verification_status) !== status) return false;
      if (severity !== 'all' && normalizeSeverity(e.severity) !== severity) return false;
      if (stateFilter && e.state !== stateFilter) return false;
      return true;
    });
  }, [events, search, range, type, status, severity, stateFilter]);

  // One row per location (its most important reading; same one the map dot shows),
  // then priority first -> verified first -> newest first.
  const sorted = useMemo(
    () =>
      groupByLocation(filtered).map((g) => ({ ...g.top, reading_count: g.count })).sort(
        (a, b) =>
          severityRank(b.severity) - severityRank(a.severity) ||
          (VERIFICATION[normalizeVerification(b.verification_status)]?.rank ?? 0) -
            (VERIFICATION[normalizeVerification(a.verification_status)]?.rank ?? 0) ||
          new Date(b.timestamp || 0) - new Date(a.timestamp || 0)
      ),
    [filtered]
  );

  // Dashboard cards describe the WHOLE loaded dataset, not the active filters.
  const totals = useMemo(() => {
    const seen = new Map();
    events.forEach((e, i) => seen.set(eventKey(e, i), e));
    const all = [...seen.values()];
    // Per place (its most important reading), the same way the map legend counts.
    const tops = groupByLocation(all).map((g) => g.top);
    const placesWith = (test) => tops.filter((e) => test(e.verification_status)).length;
    return {
      reviewPlaces: placesWith(needsReview),
      verifiedPlaces: placesWith(isVerified),
      // The confirmed dangers themselves, e.g. "Amritsar · fog".
      dangers: tops.filter((e) => isVerified(e.verification_status))
        .map((e) => `${e.city} · ${pretty(e.event_type === 'weather_observation' ? 'weather' : e.event_type).replace('cold wave', 'cold')}`),
      corroboratedPlaces: placesWith(isCorroborated),
      // Every live record is a measurement; hazardous ones carry a hazard event_type.
      observations: all.length,
      records: all.length,
      // Same per-location grouping as the map and the State activity tiles.
      places: groupByLocation(all).length,
      priorityEvents: all.filter((e) => isPriority(e.severity)).length,
      review: all.filter((e) => needsReview(e.verification_status)).length,
      verified: all.filter((e) => isVerified(e.verification_status)).length,
      corroborated: all.filter((e) => isCorroborated(e.verification_status)).length
    };
  }, [events]);

  // Use the IMD warnings we already have, also while the next refresh is downloading.
  // (Requiring !loading made "High priority" flip between 16 IMD districts and 47
  // LUVIA readings on every automatic refresh.)
  const imdOk = (imd?.warnings?.length ?? 0) > 0;
  const imdSummary = imd?.summary ?? { red: 0, orange: 0, yellow: 0, priority: 0 };
  const highValue = imdOk ? imdSummary.priority : totals.priorityEvents;
  const hasFilter = search || type !== ALL_TYPES || status !== ALL_STATUSES || severity !== 'all' || range !== 'all' || stateFilter;
  const clear = () => {
    setSearch(''); setType(ALL_TYPES); setStatus(ALL_STATUSES); setSeverity('all'); setRange('all'); setStateFilter(null);
  };

  // Every place with readings, for the city drop-down (its most important reading).
  const places = useMemo(() => {
    const seen = new Map();
    groupByLocation(events).forEach((g) => {
      const key = String(g.top.city || '').trim().toLowerCase();
      if (key && !seen.has(key)) seen.set(key, g.top);
    });
    return [...seen.values()];
  }, [events]);
  const pickPlace = (place) => {
    setSearch(place.city);
    setSelected(place);
  };

  const selectedLive = selected ? filtered.find((e) => e.id === selected.id) || null : null;

  // The list sits below the details panel, so after picking a row, bring the
  // panel's top into view (only when it is not already visible).
  const detailsRef = useRef(null);
  const selectFromList = (e) => {
    setSelected(e);
    const panel = detailsRef.current;
    if (!panel) return;
    const top = panel.getBoundingClientRect().top;
    if (top < 0 || top > window.innerHeight * 0.5) {
      panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };
  // const dataLooksFlat = mode !== 'demo' && !loading && !error && totals.records > 0 && totals.verified === 0 && totals.priorityEvents === 0;

  return (
    <div className="page-stack">
      <LiveWeatherCard imd={imd} />

      {/* Official IMD summary: one compact line under the weather card. */}
      <div className="imd-strip">
        <CloudRain size={16} />
        <strong>Official IMD district warnings today</strong>
        {imd?.loading
          ? <span>Fetching official warning data…</span>
          : imd?.error
            ? <span>Warning feed unavailable: {imd.error}</span>
            : (
              <span className="imd-strip-counts">
                <b className="red">{imdSummary.red} red</b>
                <b className="orange">{imdSummary.orange} orange</b>
                <b className="yellow">{imdSummary.yellow} yellow</b>
                <span className="imd-strip-muted">of {imd?.warnings?.length ?? 0} districts{imd?.updatedAt ? ` · retrieved ${imd.updatedAt.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })}` : ''}</span>
              </span>
            )}
        <a href="https://mausam.imd.gov.in/responsive/districtWiseWarningGIS.php" target="_blank" rel="noreferrer">
          IMD source <ExternalLink size={13} />
        </a>
      </div>

      {/* One short line per card; the full explanation sits behind each card's "i" button. */}
      <div className="stats-grid">
        <StatCard
          label={mode === 'demo' ? 'Weather readings' : `Weather readings (${LIVE_WINDOW_HOURS} h)`}
          value={totals.observations}
          tone="blue"
          sub={mode === 'demo' ? 'Synthetic demo records' : `From ${totals.places} places`}
          info={mode === 'demo' ? null : <>
            <p>Every reading LUVIA stored in the last {LIVE_WINDOW_HOURS} hours, from {totals.places} places.</p>
            <p>Each place sends a new reading every 15 minutes, so every place is counted many times. That is why this number is big.</p>
            <p>A reading is a measurement, not a problem.</p>
          </>}
        />
        <StatCard label="High priority" value={highValue} tone="red"
          sub={imdOk ? 'IMD orange / red districts today' : 'High / critical readings'}
          info={imdOk ? <>
            <p>Districts in India with an official <b>IMD orange or red warning</b> today: {imdSummary.red} red, {imdSummary.orange} orange.</p>
            <p>This covers all of India (about 750 districts), not only LUVIA's {totals.places} cities.</p>
            <p>Separately, {totals.priorityEvents} of LUVIA's own readings were high or critical in the last {LIVE_WINDOW_HOURS} h.</p>
          </> : <p>IMD warnings are not loaded yet, so this counts LUVIA's own high and critical readings.</p>} />
        <StatCard label="Needs review" value={totals.reviewPlaces} tone="amber"
          sub="Places to look at"
          info={<>
            <p>Places where <b>something serious is not confirmed yet</b>, or where the sources disagree.</p>
            <p>Example: IMD warns of fog, but no fog has been measured yet.</p>
            <p>Counted per place, like the map. That is {totals.review} readings in the last {LIVE_WINDOW_HOURS} h.</p>
          </>} />
        {/* Trust at a glance: places whose reading is backed by 2+ independent sources
            (normal weather where sources agree + dangers confirmed by 2 sources). */}
        <StatCard label="Double-checked" tone="blue"
          value={<>{totals.verifiedPlaces + totals.corroboratedPlaces}<small className="stat-of"> of {totals.places}</small></>}
          sub="Places where sources agree"
          info={<>
            <p>Places backed by <b>2 or more independent sources that agree</b>: an airport station, the weather model and the IMD radar.</p>
            <p>{totals.corroboratedPlaces} with normal weather, plus {totals.verifiedPlaces} confirmed danger{totals.verifiedPlaces === 1 ? '' : 's'}.</p>
            <p>The other places have only one source right now. They are not wrong, just not double-checked.</p>
          </>} />
        <StatCard label="Confirmed dangers" tone="green" value={totals.verifiedPlaces}
          sub={totals.dangers.length ? totals.dangers.join(', ') : 'None right now'}
          info={<>
            <p>Places with a <b>real danger</b> (fog, cold, heavy rain…) confirmed by <b>2 independent sources</b> or by a reviewer.</p>
            <p>Example: the model and the airport thermometer both measured cold-wave temperatures.</p>
            <p>It only counts dangers, so it is small on calm days.</p>
          </>} />
      </div>

      {/* Search and filters sit right above the map and list they control. */}
      <div className="filter-toolbar">
        <CitySearch places={places} value={search} onChange={setSearch} onPick={pickPlace} />

        <select value={range} onChange={(e) => setRange(e.target.value)} aria-label="Time range">
          <option value="1">Last hour</option>
          <option value="6">Last 6 hours</option>
          <option value="24">Last 24 hours</option>
          <option value="168">Last 7 days</option>
          <option value="all">All available time</option>
        </select>

        <select value={type} onChange={(e) => setType(e.target.value)} aria-label="Event type">
          {typeOptions.map((x) => <option key={x} value={x}>{x === ALL_TYPES ? x : pretty(x)}</option>)}
        </select>

        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Verification status">
          <option value={ALL_STATUSES}>{ALL_STATUSES}</option>
          {STATUS_OPTIONS.map((x) => <option key={x} value={x}>{VERIFICATION[x]?.label || pretty(x)}</option>)}
        </select>

        <select value={severity} onChange={(e) => setSeverity(e.target.value)} aria-label="Severity">
          <option value="all">All severities</option>
          <option value="critical">Critical</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>

        <button className="filter-toggle" onClick={() => setShowFilters(!showFilters)}>
          <SlidersHorizontal size={15} /> Filters
        </button>

        <button className="refresh-button" onClick={onRefresh} disabled={refreshing || imd?.loading}>
          <RefreshCw size={15} className={refreshing || imd?.loading ? 'spin' : ''} />
          {refreshing || imd?.loading ? 'Refreshing' : 'Refresh'}
        </button>

        {hasFilter && (
          <button className="clear-button" onClick={clear}><X size={14} /> Clear</button>
        )}
      </div>

      {showFilters && (
        <div className="filter-extra">
          <span>Quick views</span>
          <p>Jump straight to what needs attention. Unknown values are preserved rather than assigned an assumed severity.</p>
          <button onClick={() => { setSeverity('high'); setStatus(ALL_STATUSES); }}>High severity</button>
          <button onClick={() => { setSeverity('all'); setStatus('needs_review'); }}>Needs review</button>
          <button onClick={() => { setSeverity('all'); setStatus('verified'); }}>Confirmed dangers</button>
        </div>
      )}

      <div className="data-status-row">
        <span className={`data-mode ${mode === 'demo' ? 'demo' : 'live'}`}>
          <i />{mode === 'demo' ? 'DEMO DATA' : 'CONNECTED DATA'}
        </span>
        <span>
          {loading ? 'Loading weather data…' : error ? `Data unavailable: ${error}` : `${totals.observations} weather readings from ${totals.places} places · ${filtered.length} shown of ${totals.records} loaded readings`}
        </span>
        <span className="last-updated">
          Last update: {lastUpdated ? lastUpdated.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }) : '—'}
        </span>
      </div>

      {error && mode !== 'demo' && (
        <div className="error-banner">
          <CircleHelp size={17} />
          <span><strong>Live data could not be refreshed.</strong> {error} Existing data, if any, remains visible.</span>
        </div>
      )}

      {/* {dataLooksFlat && (
        <div className="data-hint">
          <DatabaseZap size={17} />
          <span>
            <strong>Every loaded record is a low-severity, unverified observation.</strong>{' '}
            That is why the dots are all blue and Verified shows 0. Run the backend enrichment script
            (<code>python -m app.ingestion.run_enrich_events --apply</code>) to classify observations against IMD
            thresholds and cross-check them with official IMD district warnings.
          </span>
        </div>
      )} */}

      <div className="main-dashboard-grid">
        <div className="map-column">
          <IndiaMap events={filtered} selected={selectedLive} onSelect={setSelected} stateFilter={stateFilter} onClearState={() => setStateFilter(null)} />
          <StateTreemap events={sorted} selectedState={stateFilter} onSelect={setStateFilter} />
          <OfficialAlertsPanel />
          {selectedLive && <EventList events={sorted} selected={selectedLive} onSelect={selectFromList} />}
        </div>

        {/* Nothing selected: the incident list fills the right column under a small
            prompt. Once an incident is picked, its details take the right column and
            the list moves to the bottom of the left column, so both stay balanced. */}
        <div className={`side-column ${selectedLive ? '' : 'side-column--browse'}`} ref={detailsRef}>
          <EventDetails event={selectedLive} onClose={() => setSelected(null)} onVerify={onVerify} onReview={onReview} mode={mode} airCities={air?.cities} />
          {!selectedLive && <EventList events={sorted} selected={null} onSelect={selectFromList} />}
        </div>
      </div>

      <div className="method-note">
        <CloudRain size={15} />
        <span>
          Weather observations are measurements, not necessarily separate incidents. Severity combines the stored backend
          classification with today's official IMD district alerts; “Verified” is only shown when the backend has confirmed
          a report. IMD counts are districts, not unique emergencies.
        </span>
      </div>
    </div>
  );
}
