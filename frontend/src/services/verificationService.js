import { USE_MOCK_DATA } from '../constants/config';
import { request } from './apiClient';

function checkReal(event) {
  if (USE_MOCK_DATA || event?.demo) {
    throw new Error('Verification is unavailable for synthetic demo records.');
  }
  if (event?.id == null || !Number.isFinite(Number(event.id))) {
    throw new Error('This record does not have a valid backend event ID.');
  }
}

/**
 * "Re-check now": the backend fetches FRESH data for the event's city from the weather
 * model, the airport station and the IMD radar, and cross-checks them again.
 * Returns { event_id, fresh, status, sources:[{name,label}], checks, agree, disagree, reasons }.
 */
export async function verifyEvent(event) {
  checkReal(event);
  return request(`/verify?event_id=${encodeURIComponent(Number(event.id))}`, { method: 'POST' });
}

/** A human decision: 'confirm' | 'false_alarm' | 'clear' (undo), with an optional note. */
export async function reviewEvent(event, decision, note) {
  checkReal(event);
  return request('/verify/review', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ event_id: Number(event.id), decision, note: note || null })
  });
}
