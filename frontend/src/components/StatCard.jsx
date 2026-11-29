import { useEffect, useRef, useState } from 'react';
import { Info, X } from 'lucide-react';

/**
 * A dashboard number card: label, big value, ONE short line, and an optional
 * "i" button that opens the longer explanation (`info`) in a small pop-over.
 */
export default function StatCard({ label, value, tone, sub, info }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [open]);

  return (
    <div className={`stat-card ${tone || ''} ${open ? 'info-open' : ''}`} ref={ref}>
      <div className="stat-label">
        {label}
        {info && (
          <button type="button" className="stat-info-button" aria-label={`More about ${label}`} aria-expanded={open}
            onClick={() => setOpen(!open)}>
            <Info size={15} />
          </button>
        )}
      </div>
      <div className="stat-value">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
      {open && info && (
        <div className="stat-info" role="dialog" aria-label={label}>
          <button type="button" className="stat-info-close" onClick={() => setOpen(false)} aria-label="Close"><X size={14} /></button>
          {info}
        </div>
      )}
    </div>
  );
}
