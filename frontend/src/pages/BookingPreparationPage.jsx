import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Globe,
  Save,
  AlertTriangle,
  ArrowRight,
  RefreshCw,
  CheckCircle2,
  CalendarCheck,
} from 'lucide-react';
import { api } from '../api';
import PortalRecoveryPanel from '../components/PortalRecoveryPanel';

const ROUTE_OPTIONS = [
  'Pamba - Neelimala - Sannidhanam',
  'Erumely - Azhutha - Pamba - Sannidhanam',
  'Vandiperiyar - Sathram - Pullumedu - Sannidhanam',
  'Sathram - Pullumedu',
];

function getAvailabilityBadgeClass(state) {
  switch (state) {
    case 'AVAILABLE':
      return 'badge badge-confirmed';
    case 'CHECKING':
      return 'badge badge-in-progress';
    case 'FULLY BOOKED':
      return 'badge badge-needs-attention';
    case 'TEMPORARILY UNAVAILABLE':
      return 'badge badge-needs-attention';
    default:
      return 'badge badge-not-started';
  }
}

export default function BookingPreparationPage() {
  const [availability, setAvailability] = useState(null);
  const [checkingAvail, setCheckingAvail] = useState(false);
  const [form, setForm] = useState({
    darshan_date: '',
    route_preference: ROUTE_OPTIONS[0],
    preferred_time_slot: '',
    nominee_name: '',
    nominee_age: '',
    nominee_relationship: '',
  });
  const [warnings, setWarnings] = useState([]);
  const [saving, setSaving] = useState(false);
  const [openingPortal, setOpeningPortal] = useState(false);
  const [portalRecovery, setPortalRecovery] = useState(null);
  const [lastTarget, setLastTarget] = useState('login');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    api.getPortalStatus().then(setPortalRecovery).catch(() => {});
    api.getAvailability().then(setAvailability).catch(() => {});
    api
      .getPreparation()
      .then((data) => {
        if (data) {
          setForm({
            darshan_date: data.darshan_date || '',
            route_preference: data.route_preference || ROUTE_OPTIONS[0],
            preferred_time_slot: data.preferred_time_slot || '',
            nominee_name: data.nominee_name || '',
            nominee_age: data.nominee_age ? String(data.nominee_age) : '',
            nominee_relationship: data.nominee_relationship || '',
          });
          setWarnings(data.warnings || []);
        }
      })
      .catch((err) => setError(err.message));
  }, []);

  const availableDates = availability?.available_dates || [];
  const selectedDateEntry = availableDates.find((d) => d.date === form.darshan_date) || null;
  const availableSlots = selectedDateEntry?.slots || [];
  const isAvailable = availability?.availability_state === 'AVAILABLE';

  async function handleCheckAvailability() {
    setError('');
    setMessage('');
    setCheckingAvail(true);
    try {
      const res = await api.checkAvailability();
      setAvailability(res);
      if (res.availability_state === 'AVAILABLE') {
        setMessage(res.message);
        if (res.available_dates.length > 0) {
          const stillValid = res.available_dates.some((d) => d.date === form.darshan_date);
          if (!stillValid) {
            const firstDate = res.available_dates[0];
            setForm((prev) => ({
              ...prev,
              darshan_date: firstDate.date,
              preferred_time_slot: firstDate.slots?.[0] || '',
            }));
          }
        }
      } else {
        setError(res.message);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setCheckingAvail(false);
    }
  }

  function handleDateSelect(dateValue) {
    const entry = availableDates.find((d) => d.date === dateValue);
    setForm((prev) => ({
      ...prev,
      darshan_date: dateValue,
      preferred_time_slot: entry?.slots?.[0] || '',
    }));
  }

  async function handleSave(e) {
    e.preventDefault();
    setError('');
    setMessage('');

    if (!isAvailable) {
      setError('Please check and verify AVAILABLE dates on the official portal first.');
      return;
    }

    const age = Number(form.nominee_age);
    if (!form.darshan_date || !form.route_preference || !form.nominee_name || !form.nominee_relationship) {
      setError('Please select an available darshan date and fill in all required booking details.');
      return;
    }
    if (availableSlots.length > 0 && !form.preferred_time_slot) {
      setError('Please select one of the available time slots for the chosen date.');
      return;
    }
    if (!Number.isInteger(age) || age < 1 || age > 120) {
      setError('Nominee age must be a valid number between 1 and 120.');
      return;
    }

    setSaving(true);
    try {
      const saved = await api.savePreparation({
        darshan_date: form.darshan_date,
        route_preference: form.route_preference,
        preferred_time_slot: form.preferred_time_slot || null,
        nominee_name: form.nominee_name,
        nominee_age: age,
        nominee_relationship: form.nominee_relationship,
      });
      setWarnings(saved.warnings || []);
      setMessage('Verified darshan date, slot, and nominee details saved locally.');
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function handleOpenPortal(target = 'login', isRetry = false) {
    setError('');
    setMessage('');
    setLastTarget(target);
    setOpeningPortal(true);
    try {
      const res = isRetry
        ? await api.retryPortal(1, target, true)
        : await api.openPortal(1, target);
      setPortalRecovery(res);
      if (res.launched) {
        setMessage(res.message);
      } else {
        setError(res.message);
      }
    } catch (err) {
      setError(err.message);
      try {
        setPortalRecovery(await api.getPortalStatus());
      } catch {
        // ignore
      }
    } finally {
      setOpeningPortal(false);
    }
  }

  const effectiveAvailState = checkingAvail
    ? 'CHECKING'
    : availability?.availability_state || 'UNKNOWN';

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Booking Preparation</h2>
          <p>
            Availability-first workflow: verify live darshan dates & slots on the official portal
            before preparing your batch booking.
          </p>
        </div>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}

      {warnings.map((w, idx) => (
        <div key={idx} className="alert alert-warning">
          <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <strong>Duplicate Booking Protection:</strong> {w.message}
            {w.affected_pilgrims?.length > 0 && (
              <div style={{ marginTop: 4 }}>
                Pilgrims: <strong>{w.affected_pilgrims.join(', ')}</strong>
              </div>
            )}
          </div>
        </div>
      ))}

      <div className="card">
        <div className="card-title">
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            <CalendarCheck size={18} /> Step 1 — Check Official Portal Availability
          </span>
          <span className={getAvailabilityBadgeClass(effectiveAvailState)}>
            {effectiveAvailState}
          </span>
        </div>

        <p style={{ marginTop: 0, color: 'var(--text-muted)' }}>
          {availability?.message ||
            'Check https://sabarimalaonline.org/#/darshan in a visible browser to read confirmed available dates and slots.'}
        </p>

        <div className="actions-row">
          <button
            type="button"
            className="btn btn-accent"
            onClick={handleCheckAvailability}
            disabled={checkingAvail}
          >
            <RefreshCw size={16} />
            {checkingAvail
              ? 'Checking Official Availability...'
              : availability?.checked_at
              ? 'Refresh Official Availability'
              : 'Check Official Availability'}
          </button>
          {availability?.checked_at && (
            <span style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
              Last checked: {new Date(availability.checked_at).toLocaleString()}
            </span>
          )}
        </div>
      </div>

      <div className="card">
        <h3 className="card-title">Step 2 — Select Verified Date, Slot & Nominee Details</h3>

        {!isAvailable && (
          <div className="alert alert-info">
            <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
            <span>
              Darshan date and slot selection is locked until the official portal confirms{' '}
              <strong>AVAILABLE</strong> dates above. Your nominee details and pilgrim batches are
              preserved.
            </span>
          </div>
        )}

        <form onSubmit={handleSave}>
          <div className="form-grid">
            <div className="form-group">
              <label htmlFor="darshan_date">Confirmed Available Darshan Date *</label>
              <select
                id="darshan_date"
                required
                disabled={!isAvailable || availableDates.length === 0}
                value={form.darshan_date}
                onChange={(e) => handleDateSelect(e.target.value)}
              >
                <option value="">
                  {isAvailable
                    ? 'Select a confirmed available date...'
                    : 'Check official availability first'}
                </option>
                {availableDates.map((d) => (
                  <option key={d.date} value={d.date}>
                    {d.date} ({d.slots.length} slot{d.slots.length === 1 ? '' : 's'})
                  </option>
                ))}
              </select>
            </div>

            <div className="form-group">
              <label htmlFor="preferred_time_slot">Available Time Slot *</label>
              <select
                id="preferred_time_slot"
                required={availableSlots.length > 0}
                disabled={!isAvailable || availableSlots.length === 0}
                value={form.preferred_time_slot}
                onChange={(e) => setForm({ ...form, preferred_time_slot: e.target.value })}
              >
                <option value="">
                  {availableSlots.length > 0
                    ? 'Select an available slot...'
                    : 'Select a date first'}
                </option>
                {availableSlots.map((slot) => (
                  <option key={slot} value={slot}>
                    {slot}
                  </option>
                ))}
              </select>
            </div>

            <div className="form-group">
              <label htmlFor="route_preference">Route Preference *</label>
              <select
                id="route_preference"
                value={form.route_preference}
                onChange={(e) => setForm({ ...form, route_preference: e.target.value })}
              >
                {ROUTE_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {opt}
                  </option>
                ))}
              </select>
            </div>

            <div className="form-group">
              <label htmlFor="nominee_name">Nominee Name *</label>
              <input
                id="nominee_name"
                type="text"
                required
                placeholder="Full name of nominee"
                value={form.nominee_name}
                onChange={(e) => setForm({ ...form, nominee_name: e.target.value })}
              />
            </div>

            <div className="form-group">
              <label htmlFor="nominee_age">Nominee Age *</label>
              <input
                id="nominee_age"
                type="number"
                min={1}
                max={120}
                required
                placeholder="e.g. 42"
                value={form.nominee_age}
                onChange={(e) => setForm({ ...form, nominee_age: e.target.value })}
              />
            </div>

            <div className="form-group">
              <label htmlFor="nominee_relationship">Relationship *</label>
              <input
                id="nominee_relationship"
                type="text"
                required
                placeholder="e.g. Spouse, Son, Friend"
                value={form.nominee_relationship}
                onChange={(e) => setForm({ ...form, nominee_relationship: e.target.value })}
              />
            </div>
          </div>

          <div className="actions-row" style={{ marginTop: 18 }}>
            <button type="submit" className="btn btn-primary" disabled={saving || !isAvailable}>
              <Save size={16} />
              {saving ? 'Saving...' : 'Save Verified Booking Details'}
            </button>
          </div>
        </form>
      </div>

      <div className="card">
        <h3 className="card-title">Step 3 — Launch Official Portal</h3>
        <p style={{ marginTop: 0, color: 'var(--text-muted)' }}>
          Opens <strong>https://sabarimalaonline.org/#/login</strong> in a visible Chromium browser
          window. Log in manually and complete any OTP or CAPTCHA verification yourself.
        </p>

        <div className="actions-row">
          <button
            type="button"
            className="btn btn-accent"
            onClick={() => handleOpenPortal('login')}
            disabled={openingPortal}
          >
            <Globe size={16} />
            {openingPortal ? 'Opening Browser...' : 'Open Sabarimala Official Portal'}
          </button>

          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => handleOpenPortal('darshan')}
            disabled={openingPortal}
          >
            <Globe size={16} />
            Open Darshan Booking Page
          </button>

          <Link to="/batch-1" className="btn btn-secondary">
            Go to Batch 1 Checklist <ArrowRight size={16} />
          </Link>
        </div>
      </div>

      {portalRecovery?.portal_state && (
        <PortalRecoveryPanel
          recovery={portalRecovery}
          isChecking={openingPortal}
          onRetry={() => handleOpenPortal(lastTarget, true)}
        />
      )}
    </div>
  );
}
