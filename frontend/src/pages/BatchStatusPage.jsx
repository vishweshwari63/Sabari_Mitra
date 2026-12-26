import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Globe,
  CheckCircle2,
  Lock,
  AlertTriangle,
  ClipboardCheck,
} from 'lucide-react';
import { api } from '../api';
import StatusBadge from '../components/StatusBadge';
import ProgressChecklist from '../components/ProgressChecklist';
import BatchCompletionModal from '../components/BatchCompletionModal';
import PortalRecoveryPanel from '../components/PortalRecoveryPanel';

export default function BatchStatusPage({ batchNumber }) {
  const [batch, setBatch] = useState(null);
  const [prep, setPrep] = useState(null);
  const [portalRecovery, setPortalRecovery] = useState(null);
  const [lastTarget, setLastTarget] = useState('login');
  const [loading, setLoading] = useState(true);
  const [openingPortal, setOpeningPortal] = useState(false);
  const [showCompleteModal, setShowCompleteModal] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  async function load() {
    try {
      setError('');
      const [batchesData, prepData, portalData] = await Promise.all([
        api.getBatches(),
        api.getPreparation(),
        api.getPortalStatus(),
      ]);
      const found = batchesData.find((b) => b.batch_number === batchNumber);
      setBatch(found);
      setPrep(prepData);
      setPortalRecovery(portalData);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setLoading(true);
    setMessage('');
    setError('');
    load();
  }, [batchNumber]);

  async function handleOpenPortal(target = 'login', isRetry = false) {
    setError('');
    setMessage('');
    setLastTarget(target);
    setOpeningPortal(true);
    try {
      const res = isRetry
        ? await api.retryPortal(batchNumber, target, true)
        : await api.openPortal(batchNumber, target);
      setPortalRecovery(res);
      if (res.launched) {
        setMessage(res.message);
      } else {
        setError(res.message);
      }
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setOpeningPortal(false);
    }
  }

  async function toggleManualStep(field, value) {
    setError('');
    try {
      await api.updateBatch({
        batch_number: batchNumber,
        [field]: value,
      });
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  if (loading) {
    return <div className="card">Loading Batch {batchNumber} status...</div>;
  }

  if (!batch) {
    return <div className="alert alert-danger">Batch {batchNumber} not found.</div>;
  }

  const selectedPilgrims = batch.pilgrims.filter((p) => p.selected);

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Batch {batchNumber} Status</h2>
          <p>{batch.label} — Manual portal preparation & confirmation</p>
        </div>
        <StatusBadge status={batch.status} />
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}

      {portalRecovery?.portal_state && (
        <PortalRecoveryPanel
          recovery={portalRecovery}
          isChecking={openingPortal}
          onRetry={() => handleOpenPortal(lastTarget, true)}
        />
      )}

      {batch.is_locked ? (
        <div className="card">
          <div className="alert alert-warning" style={{ marginBottom: 16 }}>
            <Lock size={20} style={{ flexShrink: 0, marginTop: 2 }} />
            <div>
              <strong>Batch 2 is Blocked</strong>
              <div style={{ marginTop: 4 }}>{batch.lock_reason}</div>
            </div>
          </div>
          <div className="actions-row">
            <Link to="/batch-1" className="btn btn-primary">
              Go to Batch 1 Status
            </Link>
            <Link to="/history" className="btn btn-secondary">
              Check Booking History
            </Link>
          </div>
        </div>
      ) : (
        <>
          {batch.status === 'Needs Attention' && (
            <div className="alert alert-warning">
              <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>Needs Attention:</strong> This batch has an uncertain booking outcome.
                Please verify the status on the official portal and resolve it in{' '}
                <Link to="/history">Booking History</Link> before retrying.
              </div>
            </div>
          )}

          <div className="card">
            <h3 className="card-title">Progress Indicators</h3>
            <ProgressChecklist progress={batch.progress} />

            {batch.status !== 'Confirmed' && (
              <div className="actions-row" style={{ marginTop: 16 }}>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                  <input
                    type="checkbox"
                    checked={batch.progress.user_logged_in}
                    onChange={(e) => toggleManualStep('user_logged_in', e.target.checked)}
                  />
                  I have logged in manually on the official portal
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                  <input
                    type="checkbox"
                    checked={batch.progress.details_checked}
                    onChange={(e) => toggleManualStep('details_checked', e.target.checked)}
                  />
                  I have checked all details on the portal summary
                </label>
              </div>
            )}
          </div>

          <div className="grid-2">
            <div className="card">
              <h3 className="card-title">
                <span>Preparation Summary</span>
                <Link to="/prepare" className="btn btn-secondary btn-sm">
                  Edit Details
                </Link>
              </h3>
              {!prep ? (
                <div className="alert alert-warning">
                  Step 1 booking details are not saved yet.{' '}
                  <Link to="/prepare">Complete Booking Preparation</Link> first.
                </div>
              ) : (
                <div style={{ display: 'grid', gap: 8, fontSize: '0.94rem' }}>
                  <div>
                    <strong>Darshan Date:</strong> {prep.darshan_date}
                  </div>
                  <div>
                    <strong>Route Preference:</strong> {prep.route_preference}
                  </div>
                  <div>
                    <strong>Preferred Time Slot:</strong>{' '}
                    {prep.preferred_time_slot || 'Any available'}
                  </div>
                  <div>
                    <strong>Nominee:</strong> {prep.nominee_name} (Age {prep.nominee_age},{' '}
                    {prep.nominee_relationship})
                  </div>
                </div>
              )}

              <h4 style={{ marginTop: 18, marginBottom: 8 }}>
                Selected Pilgrims ({selectedPilgrims.length} / 5)
              </h4>
              <ul className="pilgrim-list">
                {selectedPilgrims.length === 0 ? (
                  <li className="pilgrim-row">
                    <span>No pilgrims selected for Batch {batchNumber}.</span>
                  </li>
                ) : (
                  selectedPilgrims.map((p, idx) => (
                    <li key={p.id} className="pilgrim-row">
                      <span>
                        {idx + 1}. {p.display_label}
                      </span>
                      <span className="badge badge-confirmed">Selected</span>
                    </li>
                  ))
                )}
              </ul>
            </div>

            <div className="card">
              <h3 className="card-title">
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                  <ClipboardCheck size={18} /> Manual Portal Actions
                </span>
              </h3>
              <ol style={{ marginTop: 0, paddingLeft: 20, lineHeight: 1.7 }}>
                <li>Select Virtual-Q on the official portal.</li>
                <li>Select the darshan date ({prep?.darshan_date || 'your chosen date'}).</li>
                <li>Select the available time slot.</li>
                <li>Select the route ({prep?.route_preference || 'your chosen route'}).</li>
                <li>Select the {selectedPilgrims.length} intended pilgrim profiles.</li>
                <li>Enter nominee details if requested.</li>
                <li>Review the portal&apos;s actual booking summary carefully.</li>
              </ol>

              <div className="alert alert-info">
                Your booking details are ready. Verify every field on the official portal and
                submit the booking there yourself.
              </div>

              <div className="actions-row">
                <button
                  type="button"
                  className="btn btn-accent"
                  onClick={() => handleOpenPortal('login')}
                  disabled={openingPortal}
                >
                  <Globe size={16} />
                  {openingPortal
                    ? 'Opening Browser...'
                    : batchNumber === 1
                    ? 'Open Sabarimala Official Portal'
                    : 'Open Portal Again'}
                </button>

                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => handleOpenPortal('darshan')}
                  disabled={openingPortal}
                >
                  <Globe size={16} />
                  Open Darshan Page
                </button>

                {batch.status !== 'Confirmed' && batch.status !== 'Needs Attention' && (
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={!prep || selectedPilgrims.length === 0}
                    onClick={() => setShowCompleteModal(true)}
                  >
                    <CheckCircle2 size={16} />I have completed Batch {batchNumber}
                  </button>
                )}
              </div>

              {batch.status === 'Confirmed' && (
                <div className="alert alert-success" style={{ marginTop: 16, marginBottom: 0 }}>
                  <CheckCircle2 size={18} style={{ flexShrink: 0, marginTop: 2 }} />
                  <div>
                    Batch {batchNumber} is recorded as <strong>Confirmed</strong>.{' '}
                    <Link to="/history">View or attach confirmation PDF in Booking History</Link>.
                  </div>
                </div>
              )}
            </div>
          </div>
        </>
      )}

      {showCompleteModal && (
        <BatchCompletionModal
          batchNumber={batchNumber}
          onClose={() => setShowCompleteModal(false)}
          onCompleted={() => {
            setShowCompleteModal(false);
            load();
          }}
        />
      )}
    </div>
  );
}
