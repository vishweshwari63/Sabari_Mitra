import { useEffect, useState } from 'react';
import {
  Activity,
  CheckCircle2,
  Globe,
  Mail,
  Pause,
  Play,
  Square,
  RefreshCw,
} from 'lucide-react';
import { api } from '../api';

function formatTimestamp(iso) {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

function getMonitorBadge(status) {
  switch (status) {
    case 'LOGIN_PAGE_AVAILABLE':
      return { cls: 'badge badge-confirmed', label: 'LOGIN PAGE AVAILABLE' };
    case 'RUNNING':
      return { cls: 'badge badge-in-progress', label: 'RUNNING' };
    case 'PAUSED':
      return { cls: 'badge badge-needs-attention', label: 'PAUSED' };
    default:
      return { cls: 'badge badge-not-started', label: 'STOPPED' };
  }
}

export default function PortalMonitorPage() {
  const [monitor, setMonitor] = useState(null);
  const [gmailStatus, setGmailStatus] = useState(null);
  const [recipientEmail, setRecipientEmail] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  async function loadStatus() {
    try {
      const [data, gData] = await Promise.all([
        api.getMonitorStatus(),
        api.getGoogleGmailStatus(),
      ]);
      setMonitor(data);
      setGmailStatus(gData);
      if (data.recipient_email && !recipientEmail) {
        setRecipientEmail(data.recipient_email);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadStatus();
    const timer = setInterval(loadStatus, 10000);
    return () => clearInterval(timer);
  }, []);

  async function runAction(actionFn, successMsg) {
    setError('');
    setMessage('');
    setBusy(true);
    try {
      const res = await actionFn();
      if (res && 'status' in res) {
        setMonitor(res);
      } else {
        await loadStatus();
      }
      if (successMsg) setMessage(successMsg);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleTestEmail() {
    setError('');
    setMessage('');
    setBusy(true);
    try {
      const res = await api.testGoogleGmail(recipientEmail || null);
      if (res.sent) {
        setMessage(res.message);
      } else {
        setError(res.message);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleConnectGmail() {
    setError('');
    setMessage('');
    setBusy(true);
    try {
      const status = await api.connectGoogleGmail();
      setGmailStatus(status);
      setMessage(status.status_message);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleDisconnectGmail() {
    setError('');
    setMessage('');
    setBusy(true);
    try {
      const status = await api.disconnectGoogleGmail();
      setGmailStatus(status);
      setMessage('Gmail disconnected and local token deleted.');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleOpenPortal() {
    setError('');
    setMessage('');
    setBusy(true);
    try {
      const res = await api.openMonitorPortal();
      if (res.launched) {
        setMessage(res.message);
      } else {
        setError(res.message);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const badge = getMonitorBadge(monitor?.status);

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Portal Monitor</h2>
          <p>
            24/7 availability monitor for{' '}
            <code>https://sabarimalaonline.org/#/login</code> (30-min conservative schedule).
          </p>
        </div>
        {monitor && (
          <span className={badge.cls}>
            <Activity size={14} /> {badge.label}
          </span>
        )}
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}

      {monitor?.last_state === 'RATE_LIMITED' && (
        <div className="alert alert-warning">
          <div>
            <strong>TEMPORARILY RATE LIMITED — automatic checks paused.</strong>
            {monitor.cooldown_until && (
              <div style={{ marginTop: 4 }}>
                Next permitted check: <strong>{formatTimestamp(monitor.cooldown_until)}</strong>
              </div>
            )}
          </div>
        </div>
      )}

      {monitor?.status === 'LOGIN_PAGE_AVAILABLE' && (
        <div className="card" style={{ borderColor: 'var(--success)', background: 'var(--success-bg)' }}>
          <div className="card-title" style={{ color: 'var(--success)' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
              <CheckCircle2 size={20} /> LOGIN PAGE AVAILABLE
            </span>
          </div>
          <p style={{ marginTop: 0 }}>
            The official Sabarimala Virtual-Q login form was verified at{' '}
            <strong>{formatTimestamp(monitor.detected_at)}</strong>. Monitoring has been paused
            automatically. Open the official portal to log in manually and complete OTP/CAPTCHA.
          </p>
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy}
            onClick={handleOpenPortal}
          >
            <Globe size={16} /> Open Official Portal
          </button>
        </div>
      )}

      <div className="card">
        <div className="card-title">
          <span>Monitoring Status & Metrics</span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={loadStatus}
            disabled={loading}
          >
            <RefreshCw size={14} /> Refresh
          </button>
        </div>

        {loading ? (
          <p>Loading monitor status...</p>
        ) : (
          <div className="grid-4">
            <div className="stat-box">
              <div className="stat-label">Current Status</div>
              <div className="stat-value">{badge.label}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Last Checked</div>
              <div className="stat-value" style={{ fontSize: '0.92rem' }}>
                {formatTimestamp(monitor?.last_checked_at)}
              </div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Next Scheduled Check</div>
              <div className="stat-value" style={{ fontSize: '0.92rem' }}>
                {formatTimestamp(monitor?.next_check_at)}
              </div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Last HTTP Status</div>
              <div className="stat-value">{monitor?.last_http_status ?? '—'}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Last Error Category</div>
              <div className="stat-value" style={{ fontSize: '0.92rem' }}>
                {monitor?.last_error_category || 'None'}
              </div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Total Checks Performed</div>
              <div className="stat-value">{monitor?.total_checks ?? 0}</div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Monitoring Start Time</div>
              <div className="stat-value" style={{ fontSize: '0.92rem' }}>
                {formatTimestamp(monitor?.started_at)}
              </div>
            </div>
            <div className="stat-box">
              <div className="stat-label">Gmail Notification</div>
              <div className="stat-value" style={{ fontSize: '0.92rem' }}>
                {monitor?.notification_status || 'Not Sent'}
              </div>
            </div>
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-title">
          <span>Controls & Gmail OAuth2 Connection</span>
          <span
            className={
              gmailStatus?.connected ? 'badge badge-confirmed' : 'badge badge-not-started'
            }
          >
            {gmailStatus?.connected ? 'Gmail Connected' : 'Gmail Not Connected'}
          </span>
        </div>

        <p style={{ marginTop: 0, fontSize: '0.9rem', color: 'var(--text-muted)' }}>
          {gmailStatus?.status_message ||
            'Authorize Gmail via Desktop OAuth2 to receive login-ready alerts.'}
        </p>

        <div className="form-group" style={{ maxWidth: 420, marginBottom: 16 }}>
          <label htmlFor="monitor_recipient_email">Notification Recipient Email</label>
          <input
            id="monitor_recipient_email"
            type="email"
            placeholder="you@gmail.com (or set SABARI_MITRA_NOTIFY_EMAIL)"
            value={recipientEmail}
            onChange={(e) => setRecipientEmail(e.target.value)}
          />
        </div>

        <div className="actions-row" style={{ marginBottom: 12 }}>
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy || !gmailStatus?.client_configured}
            onClick={handleConnectGmail}
          >
            <Mail size={16} />
            {gmailStatus?.connected ? 'Reconnect Gmail' : 'Connect Gmail'}
          </button>

          {gmailStatus?.token_exists && (
            <button
              type="button"
              className="btn btn-secondary"
              disabled={busy}
              onClick={handleDisconnectGmail}
            >
              Disconnect Gmail
            </button>
          )}

          <button
            type="button"
            className="btn btn-secondary"
            disabled={busy}
            onClick={handleTestEmail}
          >
            <Mail size={16} /> Test Gmail Notification
          </button>
        </div>

        <div className="actions-row">
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy || monitor?.status === 'RUNNING'}
            onClick={() =>
              runAction(
                () => api.startMonitor(recipientEmail || null),
                '24/7 Portal Monitoring started.'
              )
            }
          >
            <Play size={16} /> Start Monitoring
          </button>

          <button
            type="button"
            className="btn btn-secondary"
            disabled={busy || monitor?.status !== 'RUNNING'}
            onClick={() => runAction(() => api.pauseMonitor(), 'Monitoring paused.')}
          >
            <Pause size={16} /> Pause Monitoring
          </button>

          <button
            type="button"
            className="btn btn-secondary"
            disabled={busy || monitor?.status !== 'PAUSED'}
            onClick={() => runAction(() => api.resumeMonitor(), 'Monitoring resumed.')}
          >
            <Play size={16} /> Resume Monitoring
          </button>

          <button
            type="button"
            className="btn btn-danger"
            disabled={busy || monitor?.status === 'STOPPED'}
            onClick={() => runAction(() => api.stopMonitor(), 'Monitoring stopped.')}
          >
            <Square size={16} /> Stop Monitoring
          </button>

          <button
            type="button"
            className="btn btn-accent"
            disabled={busy}
            onClick={handleOpenPortal}
          >
            <Globe size={16} /> Open Official Portal
          </button>
        </div>
      </div>
    </div>
  );
}
