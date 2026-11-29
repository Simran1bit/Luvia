import { useEffect, useMemo, useRef, useState } from 'react';
import { Search, ChevronDown, X } from 'lucide-react';
import { normalizeSeverity, severityRank } from '../../constants/severity';

// Search box with a drop-down of every place LUVIA has readings for.
// Typing filters the list (and the dashboard); picking a place opens its incident
// and flies the map to it.

const SEV_COLOR = { critical: '#ef4444', high: '#ef4444', medium: '#f59e0b', low: '#3b82f6' };

export default function CitySearch({ places, value, onChange, onPick }) {
  const [open, setOpen] = useState(false);
  const [cursor, setCursor] = useState(0);
  const boxRef = useRef(null);
  const listRef = useRef(null);

  const q = value.trim().toLowerCase();
  const options = useMemo(() => {
    const list = q
      ? places.filter((p) => `${p.city || ''} ${p.state || ''}`.toLowerCase().includes(q))
      : places;
    return [...list].sort((a, b) => String(a.city).localeCompare(String(b.city)));
  }, [places, q]);

  useEffect(() => { setCursor(0); }, [q, open]);
  useEffect(() => {
    const close = (e) => { if (boxRef.current && !boxRef.current.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, []);
  useEffect(() => {
    listRef.current?.children[cursor]?.scrollIntoView({ block: 'nearest' });
  }, [cursor]);

  const pick = (p) => { onPick(p); setOpen(false); };
  const onKey = (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setOpen(true); setCursor((c) => Math.min(c + 1, options.length - 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setCursor((c) => Math.max(c - 1, 0)); }
    else if (e.key === 'Enter' && open && options[cursor]) { e.preventDefault(); pick(options[cursor]); }
    else if (e.key === 'Escape') setOpen(false);
  };

  return (
    <div className="city-search" ref={boxRef}>
      <label className="search-box">
        <Search size={17} />
        <input
          value={value}
          onChange={(e) => { onChange(e.target.value); setOpen(true); }}
          onFocus={() => setOpen(true)}
          onKeyDown={onKey}
          placeholder={`Find a city (${places.length} places)…`}
          role="combobox" aria-expanded={open} aria-controls="city-search-list" aria-autocomplete="list"
        />
        {value
          ? <button type="button" className="city-search-clear" onClick={() => { onChange(''); setOpen(false); }} aria-label="Clear search"><X size={15} /></button>
          : <button type="button" className="city-search-clear" onClick={() => setOpen(!open)} aria-label="Show all cities"><ChevronDown size={16} /></button>}
      </label>
      {open && (
        <ul className="city-search-list" id="city-search-list" role="listbox" ref={listRef}>
          {options.length === 0 && <li className="city-search-none">No city matches “{value}”. The search still filters by state and event type.</li>}
          {options.map((p, i) => {
            const sev = normalizeSeverity(p.severity);
            return (
              <li key={`${p.city}-${p.state}`} role="option" aria-selected={i === cursor}
                className={i === cursor ? 'on' : ''}
                onMouseEnter={() => setCursor(i)} onMouseDown={(e) => { e.preventDefault(); pick(p); }}>
                <i style={{ background: SEV_COLOR[sev] || '#94a3b8' }} />
                <span className="city-search-name">{p.city}<small>{p.state}</small></span>
                {severityRank(sev) >= severityRank('medium') && <span className={`city-search-sev ${sev}`}>{sev}</span>}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
