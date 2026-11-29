import { useEffect, useState } from 'react';
import { ShieldCheck, ShieldAlert, ShieldQuestion, ShieldX, RefreshCw, LoaderCircle, ThumbsUp, ThumbsDown, Undo2, CheckCircle2, AlertTriangle } from 'lucide-react';
import { VERIFICATION, normalizeVerification, sourceSummary, isReviewed } from '../constants/severity';

// "How sure are we?" for one reading:
//   - the status in plain words, with which independent sources stand behind it
//   - Re-check now: the backend fetches FRESH data from every source and compares again
//   - Reviewer decision: a person can confirm it or mark it as a false alarm

const ICON = { verified: ShieldCheck, corroborated: ShieldCheck, needs_review: ShieldAlert, pending: ShieldAlert, rejected: ShieldX };
const timeLabel = (v) => (v ? new Date(v).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }) : '');

function CheckResult({ result }) {
  const names = (result.sources || []).map((s) => s.label);
  const status = normalizeVerification(result.status);
  const ok = result.disagree === 0;
  return (
    <div className={`vbox-result ${ok ? 'ok' : 'warn'}`} role="status">
      <strong>{ok ? <CheckCircle2 size={15} /> : <AlertTriangle size={15} />} Re-check done · {VERIFICATION[status]?.label || status}</strong>
      <span>
        {result.fresh ? `Fresh reading from ${timeLabel(result.observed_at)}. ` : 'No newer data yet, so the latest reading was checked again. '}
        {names.length} source{names.length === 1 ? '' : 's'}: {names.join(', ') || 'none'}.{' '}
        {result.agree + result.disagree > 0
          ? `${result.agree} check${result.agree === 1 ? '' : 's'} agree, ${result.disagree} disagree.`
          : 'Nothing to compare: the sources did not measure the same things.'}
      </span>
      {(result.checks || []).length > 0 && (
        <ul>
          {result.checks.map((c, i) => (
            <li key={i} className={c.agree ? 'ok' : 'warn'}>
              <b>{c.check}</b> {c.a} {c.a_value}{c.unit ? ` ${c.unit}` : ''} vs {c.b} {c.b_value}{c.unit ? ` ${c.unit}` : ''} → {c.agree ? 'agree' : 'disagree'}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function VerificationBox({ event, canAct, onVerify, onReview }) {
  const status = normalizeVerification(event.verification_status);
  const meta = VERIFICATION[status] || VERIFICATION.unverified;
  const Icon = ICON[status] || ShieldQuestion;
  const src = sourceSummary(event);
  const reviewed = isReviewed(event);
  const reviewNote = (event.risk_reasons || []).find((r) => String(r).startsWith('Reviewer: '));

  const [busy, setBusy] = useState(null); // 'check' | 'confirm' | 'false_alarm' | 'clear'
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  // Keyed on the city: a re-check swaps in the city's fresh reading, and its result should stay visible.
  useEffect(() => { setResult(null); setError(''); setNote(''); }, [event.city]);

  const run = async (kind, action) => {
    setBusy(kind); setError('');
    try { await action(); } catch (err) { setError(err?.message || 'Something went wrong.'); } finally { setBusy(null); }
  };
  const recheck = () => run('check', async () => setResult(await onVerify(event)));
  const review = (decision) => run(decision, async () => { await onReview(event, decision, note.trim()); setNote(''); });

  return (
    <div className="vbox">
      <div className="evidence-heading"><h3>How sure are we?</h3></div>

      <div className={`vbox-status ${status}`}>
        <Icon size={20} />
        <div>
          <strong>{meta.label}{reviewed ? ' · by a reviewer' : ''}</strong>
          <p>{meta.hint}</p>
        </div>
      </div>

      <p className="vbox-sources">
        {src.count > 0
          ? <>Backed by <b>{src.count} independent source{src.count > 1 ? 's' : ''}</b>: {src.names.join(' · ')}</>
          : 'No source list available for this record.'}
      </p>
      {reviewNote && <p className="vbox-review-note">{reviewNote}</p>}

      {canAct ? (
        <>
          <button className="primary-button full-button" onClick={recheck} disabled={!!busy}>
            {busy === 'check' ? <><LoaderCircle size={16} className="spin" /> Fetching fresh data…</> : <><RefreshCw size={16} /> Re-check now</>}
          </button>
          <small className="disabled-note">Asks the weather model, the airport station and the IMD radar again right now, then compares them. Takes a few seconds.</small>
          {result && <CheckResult result={result} />}

          <div className="vbox-review">
            <strong>Reviewer decision</strong>
            <p>After looking at the evidence, a person can settle it. Automatic checks never undo this.</p>
            {reviewed ? (
              <button className="secondary-button" onClick={() => review('clear')} disabled={!!busy}>
                {busy === 'clear' ? <LoaderCircle size={14} className="spin" /> : <Undo2 size={14} />} Undo review
              </button>
            ) : (
              <>
                <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={300}
                  placeholder="Optional note, e.g. “Confirmed by local news”" aria-label="Reviewer note" />
                <div className="vbox-review-buttons">
                  <button className="review-yes" onClick={() => review('confirm')} disabled={!!busy}>
                    {busy === 'confirm' ? <LoaderCircle size={14} className="spin" /> : <ThumbsUp size={14} />} It really happened
                  </button>
                  <button className="review-no" onClick={() => review('false_alarm')} disabled={!!busy}>
                    {busy === 'false_alarm' ? <LoaderCircle size={14} className="spin" /> : <ThumbsDown size={14} />} False alarm
                  </button>
                </div>
              </>
            )}
          </div>
        </>
      ) : (
        <small className="disabled-note">Checks and reviews are only available for live backend records.</small>
      )}
      {error && <p className="detail-error" role="alert">{error}</p>}
    </div>
  );
}
