import { useEffect, useMemo, useState } from 'react';
import { ExternalLink, LoaderCircle, Radar, Satellite, Globe2, ImageOff } from 'lucide-react';
import { nearestRadar } from '../constants/radarStations';

// ---------------------------------------------------------------------------
// Real imagery for an event, straight from the public image services:
//   Radar      IMD Doppler radar, latest image (only for events up to 3 h old)
//   Satellite  EUMETSAT Meteosat Indian Ocean, at the event's own time (15-min slots)
//   True colour NASA GIBS VIIRS (NOAA-20), the day's single daytime pass
// ---------------------------------------------------------------------------

const RADAR_MAX_AGE_H = 3;
const EUMETSAT_WMS = 'https://view.eumetsat.int/geoserver/wms';
const GIBS_WMS = 'https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi';

const istLabel = (d) => d.toLocaleString('en-IN', {
  timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'
});

function satelliteImage(lat, lon, when) {
  const slot = new Date(Math.floor(when.getTime() / 900000) * 900000); // 15-minute slot
  const solarHour = (slot.getUTCHours() + slot.getUTCMinutes() / 60 + lon / 15 + 24) % 24;
  const day = solarHour >= 7 && solarHour <= 17;
  const layer = day ? 'msg_iodc:rgb_naturalenhncd' : 'msg_iodc:ir108';
  const params = new URLSearchParams({
    service: 'WMS', request: 'GetMap', version: '1.3.0', styles: '', crs: 'EPSG:4326',
    layers: `${layer},backgrounds:ne_10m_coastline`,
    // WMS 1.3.0 + EPSG:4326 => lat,lon axis order
    bbox: [lat - 3, lon - 3, lat + 3, lon + 3].map((v) => v.toFixed(3)).join(','),
    width: '512', height: '512', format: 'image/jpeg',
    time: slot.toISOString().replace('.000', '')
  });
  return {
    url: `${EUMETSAT_WMS}?${params}`,
    day,
    caption: day
      ? 'EUMETSAT Meteosat · natural colour (clouds white, land green/brown)'
      : 'EUMETSAT Meteosat · infrared (night): bright = cold cloud tops, dark = clear sky',
    time: `${istLabel(slot)} IST`,
    area: '~650 km across'
  };
}

function trueColourImage(lat, lon, when) {
  // The NOAA-20 pass over India is around 13:30 local time; before ~10:00 UTC
  // today's image may not exist yet, so use the previous day.
  const date = new Date(when);
  const today = new Date();
  if (date.toISOString().slice(0, 10) === today.toISOString().slice(0, 10) && today.getUTCHours() < 10) {
    date.setUTCDate(date.getUTCDate() - 1);
  }
  const day = date.toISOString().slice(0, 10);
  const params = new URLSearchParams({
    SERVICE: 'WMS', REQUEST: 'GetMap', VERSION: '1.1.1', SRS: 'EPSG:4326', STYLES: '',
    LAYERS: 'VIIRS_NOAA20_CorrectedReflectance_TrueColor',
    BBOX: [lon - 2, lat - 2, lon + 2, lat + 2].map((v) => v.toFixed(3)).join(','),
    WIDTH: '512', HEIGHT: '512', FORMAT: 'image/jpeg', TIME: day
  });
  return {
    url: `${GIBS_WMS}?${params}`,
    caption: 'NASA VIIRS true colour · one daytime satellite pass per day',
    time: new Date(`${day}T00:00:00Z`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }),
    area: '~440 km across'
  };
}

export default function EventImagery({ event }) {
  const lat = Number(event?.latitude);
  const lon = Number(event?.longitude);
  const when = event?.timestamp ? new Date(event.timestamp) : null;
  const valid = Number.isFinite(lat) && Number.isFinite(lon) && when && !Number.isNaN(when.getTime());

  const tabs = useMemo(() => {
    if (!valid) return [];
    const list = [];
    const ageH = (Date.now() - when.getTime()) / 3600000;
    const radar = nearestRadar(lat, lon);
    if (radar && ageH <= RADAR_MAX_AGE_H) {
      // IMD sends a 7-day cache header; bust it every 10 minutes so the image stays current.
      const bucket = Math.floor(Date.now() / 600000);
      list.push({
        key: 'radar', label: 'Radar', icon: Radar, marker: false, fit: 'contain',
        url: `${radar.station.imageUrl}?v=${bucket}`,
        link: radar.station.imageUrl,
        caption: `IMD Doppler radar · ${radar.station.name} · ${Math.round(radar.distanceKm)} km from ${event.city || 'this place'}`,
        time: 'Latest image — its time is printed on it',
        area: 'rain shows as coloured patches (blue light → red intense)'
      });
    }
    const sat = satelliteImage(lat, lon, when);
    list.push({ key: 'satellite', label: 'Satellite', icon: Satellite, marker: true, fit: 'cover', link: sat.url, night: !sat.day, ...sat });
    const tc = trueColourImage(lat, lon, when);
    list.push({ key: 'truecolour', label: 'True colour', icon: Globe2, marker: true, fit: 'cover', link: tc.url, ...tc });
    return list;
  }, [valid, lat, lon, when?.getTime(), event?.city]);

  const [active, setActive] = useState(null);
  const [failed, setFailed] = useState({});
  const [loaded, setLoaded] = useState({});

  useEffect(() => { setActive(null); setFailed({}); setLoaded({}); }, [event?.id, tabs]);

  const available = tabs.filter((t) => !failed[t.key]);
  const current = available.find((t) => t.key === active) ?? available[0];

  if (!current) {
    return (
      <div className="imagery imagery-empty">
        <ImageOff size={20} />
        <span>{valid ? 'No imagery could be loaded for this place.' : 'This record has no coordinates or time.'}</span>
      </div>
    );
  }

  return (
    <div className="imagery">
      <div className="imagery-tabs" role="tablist">
        {available.map((t) => {
          const Icon = t.icon;
          return (
            <button key={t.key} role="tab" aria-selected={t.key === current.key}
              className={t.key === current.key ? 'on' : ''} onClick={() => setActive(t.key)}>
              <Icon size={13} /> {t.label}
            </button>
          );
        })}
      </div>

      <div className={`imagery-frame ${current.key}`}>
        {!loaded[current.key] && <span className="imagery-loading"><LoaderCircle size={18} className="spin" /> Loading image…</span>}
        <img
          key={current.url}
          src={current.url}
          alt={`${current.label} image for ${event.city || 'this event'}`}
          loading="lazy"
          className={`${current.fit} ${current.night ? 'night' : ''}`}
          onLoad={() => setLoaded((s) => ({ ...s, [current.key]: true }))}
          onError={() => setFailed((s) => ({ ...s, [current.key]: true }))}
        />
        {current.marker && loaded[current.key] && <span className="imagery-marker" title={event.city}><i /></span>}
      </div>

      <div className="imagery-caption">
        <span><strong>{current.caption}</strong></span>
        <span>{current.time}{current.area ? ` · ${current.area}` : ''}</span>
        <a href={current.link} target="_blank" rel="noreferrer">Open full image <ExternalLink size={11} /></a>
      </div>
    </div>
  );
}
