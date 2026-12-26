import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ExternalLink,
  AlertTriangle,
  CheckSquare,
  Square,
  ArrowRight,
  Lock,
} from 'lucide-react';
import { api } from '../api';
import StatusBadge from '../components/StatusBadge';
import PortalRecoveryPanel from '../components/PortalRecoveryPanel';

export default function DashboardPage() {
  const [batches, setBatches] = useState([]);
  const [prep, setPrep] = useState(null);
  const [availability, setAvailability] = useState(null);
  const [monitorStatus, setMonitorStatus] = useState(null);
  const [portalRecovery, setPortalRecovery] = useState(null);
  const [checkingPortal, setCheckingPortal] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  async function loadDashboard() {
    try {
      setError('');
      const [bData, pData, portalData, monData, availData] = await Promise.all([
        api.getBatches(),
        api.getPreparation(),
        api.getPortalStatus(),
        api.getMonitorStatus(),
        api.getAvailability(),
      ]);
      setBatches(bData);
      setPrep(pData);
      setPortalRecovery(portalData);
      setMonitorStatus(monData);
      setAvailability(availData);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handlePortalCheck(isRetry = false) {
    setError('');
    setCheckingPortal(true);
    try {
      const res = isRetry
        ? await api.retryPortal(null, 'login', true)
        : await api.openPortal(null, 'login');
      setPortalRecovery(res);
    } catch (err) {
      setError(err.message);
      try {
        setPortalRecovery(await api.getPortalStatus());
      } catch {
        // ignore secondary status fetch error
      }
    } finally {
      setCheckingPortal(false);
    }
  }

  useEffect(() => {
    loadDashboard();
  }, []);

  async function togglePilgrimSelection(pilgrimId) {
    try {
      const allPilgrims = await api.getPilgrims();
      const updated = allPilgrims.map((p) =>
        p.id === pilgrimId ? { ...p, selected: !p.selected } : p
      );
      await api.updatePilgrims(updated);
      await loadDashboard();
    } catch (err) {
      setError(err.message);
    }
  }

  const confirmedCount = batches.filter((b) => b.status === 'Confirmed').length;
  const totalSelected = batches.reduce((acc, b) => acc + b.selected_count, 0);

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>SABARI MITRA</h2>
          <p>Your Sabarimala Virtual-Q booking companion.</p>
        </div>
        <div className="actions-row">
          <a
            href="https://sabarimalaonline.org/#/login"
            target="_blank"
            rel="noreferrer"
            className="btn btn-secondary"
          >
            <ExternalLink size={16} />
            Official Portal Login
          </a>
          <a
            href="https://sabarimalaonline.org/#/darshan"
            target="_blank"
            rel="noreferrer"
            className="btn btn-secondary"
          >
            <ExternalLink size={16} />
            Virtual-Q Darshan Page
          </a>
        </div>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}

      {monitorStatus?.last_state === 'RATE_LIMITED' && (
        <div className="alert alert-warning">
          <div>
            <strong>TEMPORARILY RATE LIMITED — automatic checks paused.</strong>
            {monitorStatus.cooldown_until && (
              <div style={{ marginTop: 4 }}>
                Next permitted check:{' '}
                <strong>{new Date(monitorStatus.cooldown_until).toLocaleString()}</strong>
              </div>
            )}
          </div>
        </div>
      )}

      {monitorStatus?.status === 'LOGIN_PAGE_AVAILABLE' && (
        <div className="alert alert-success" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <strong>LOGIN PAGE AVAILABLE:</strong> The official Sabarimala login form is
            accessible. Monitoring has been paused.
          </div>
          <Link to="/monitor" className="btn btn-primary btn-sm">
            Open Portal Monitor
          </Link>
        </div>
      )}

      <PortalRecoveryPanel
        recovery={portalRecovery}
        isChecking={checkingPortal}
        onCheckNow={() => handlePortalCheck(false)}
        onRetry={() => handlePortalCheck(true)}
      />

      {prep?.warnings?.map((w, idx) => (
        <div key={idx} className="alert alert-warning">
          <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <strong>Duplicate / Status Warning:</strong> {w.message}
            {w.affected_pilgrims?.length > 0 && (
              <div style={{ marginTop: 4 }}>
                Affected: <strong>{w.affected_pilgrims.join(', ')}</strong>
              </div>
            )}
          </div>
        </div>
      ))}

      <div className="card">
        <div className="card-title">
          <span>Booking Summary & Progress</span>
          <Link to="/prepare" className="btn btn-primary btn-sm">
            {prep ? 'Edit Booking Details' : 'Start Step 1: Booking Details'}
            <ArrowRight size={15} />
          </Link>
        </div>

        <div className="grid-4">
          <div className="stat-box">
            <div className="stat-label">Darshan Availability</div>
            <div className="stat-value">
              {availability?.availability_state || 'UNKNOWN'}
              {prep?.darshan_date ? ` • ${prep.darshan_date}` : ''}
            </div>
          </div>
          <div className="stat-box">
            <div className="stat-label">Preferred Route</div>
            <div className="stat-value">{prep?.route_preference || 'Not set'}</div>
          </div>
          <div className="stat-box">
            <div className="stat-label">Preferred Time Slot</div>
            <div className="stat-value">{prep?.preferred_time_slot || 'Any / Not set'}</div>
          </div>
          <div className="stat-box">
            <div className="stat-label">Booking Progress</div>
            <div className="stat-value">
              {confirmedCount} / 2 Batches Confirmed ({totalSelected} selected)
            </div>
          </div>
        </div>
      </div>

      {loading ? (
        <div className="card">Loading dashboard...</div>
      ) : (
        <div className="grid-2">
          {batches.map((batch) => (
            <div key={batch.batch_number} className="card">
              <div className="card-title">
                <div>
                  <div>Batch {batch.batch_number}</div>
                  <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)', fontWeight: 400 }}>
                    {batch.label}
                  </div>
                </div>
                <StatusBadge status={batch.status} />
              </div>

              {batch.is_locked && (
                <div className="alert alert-info" style={{ marginBottom: 12 }}>
                  <Lock size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                  <span>{batch.lock_reason}</span>
                </div>
              )}

              <div className="grid-2" style={{ marginBottom: 14 }}>
                <div className="stat-box">
                  <div className="stat-label">Selected Pilgrims</div>
                  <div className="stat-value">{batch.selected_count} / 5</div>
                </div>
                <div className="stat-box">
                  <div className="stat-label">Remaining Slots</div>
                  <div className="stat-value">{batch.remaining_count}</div>
                </div>
              </div>

              <ul className="pilgrim-list" style={{ marginBottom: 16 }}>
                {batch.pilgrims.length === 0 ? (
                  <li className="pilgrim-row">
                    <span>No pilgrims assigned to this batch yet.</span>
                  </li>
                ) : (
                  batch.pilgrims.map((p) => (
                    <li key={p.id} className="pilgrim-row">
                      <span>{p.display_label}</span>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={batch.status === 'Confirmed'}
                        onClick={() => togglePilgrimSelection(p.id)}
                        title={
                          batch.status === 'Confirmed'
                            ? 'Confirmed batch cannot be modified'
                            : 'Toggle selection'
                        }
                      >
                        {p.selected ? (
                          <>
                            <CheckSquare size={15} color="var(--success)" /> Selected
                          </>
                        ) : (
                          <>
                            <Square size={15} /> Unselected
                          </>
                        )}
                      </button>
                    </li>
                  ))
                )}
              </ul>

              <div className="actions-row">
                <Link
                  to={`/batch-${batch.batch_number}`}
                  className="btn btn-primary btn-sm"
                >
                  Open Batch {batch.batch_number} Workflow
                  <ArrowRight size={15} />
                </Link>
                <Link to="/pilgrims" className="btn btn-secondary btn-sm">
                  Change Batch Order
                </Link>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
