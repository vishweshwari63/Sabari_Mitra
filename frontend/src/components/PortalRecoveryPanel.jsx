import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';

function getStatusBadgeClass(dashboardStatus) {
  switch (dashboardStatus) {
    case 'Portal accessible':
      return 'badge badge-confirmed';
    case 'Checking portal':
      return 'badge badge-in-progress';
    case 'Temporary access denied':
    case 'Waiting for user retry':
      return 'badge badge-needs-attention';
    case 'Retry limit reached':
      return 'badge badge-needs-attention';
    default:
      return 'badge badge-not-started';
  }
}

export default function PortalRecoveryPanel({
  recovery,
  isChecking,
  onRetry,
  onCheckNow,
}) {
  const [secondsLeft, setSecondsLeft] = useState(0);

  useEffect(() => {
    if (!recovery?.next_retry_available_at) {
      setSecondsLeft(0);
      return;
    }

    const updateCountdown = () => {
      const diff = Math.ceil(recovery.next_retry_available_at - Date.now() / 1000);
      setSecondsLeft(diff > 0 ? diff : 0);
    };

    updateCountdown();
    const timer = setInterval(updateCountdown, 1000);
    return () => clearInterval(timer);
  }, [recovery?.next_retry_available_at]);

  const effectiveStatus = isChecking
    ? 'Checking portal'
    : recovery?.dashboard_status || 'Waiting for user retry';

  const canRetryNow =
    !isChecking &&
    !recovery?.retry_limit_reached &&
    recovery?.portal_state !== 'LOGIN_READY' &&
    secondsLeft === 0;

  return (
    <div className="card" style={{ marginBottom: 20 }}>
      <div className="card-title">
        <span>Official Portal Availability</span>
        <span className={getStatusBadgeClass(effectiveStatus)}>
          {effectiveStatus === 'Portal accessible' && <CheckCircle2 size={14} />}
          {effectiveStatus === 'Checking portal' && <Clock size={14} />}
          {(effectiveStatus === 'Temporary access denied' ||
            effectiveStatus === 'Waiting for user retry') && <AlertTriangle size={14} />}
          {effectiveStatus === 'Retry limit reached' && <ShieldAlert size={14} />}
          {effectiveStatus}
        </span>
      </div>

      {effectiveStatus === 'Checking portal' && (
        <div className="alert alert-info" style={{ marginBottom: 12 }}>
          <Clock size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>
            Checking <strong>https://sabarimalaonline.org/#/login</strong> in a visible Chromium
            window...
          </span>
        </div>
      )}

      {effectiveStatus === 'Portal accessible' && (
        <div className="alert alert-success" style={{ marginBottom: 12 }}>
          <CheckCircle2 size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <strong>Portal Accessible:</strong> {recovery?.message}
          </div>
        </div>
      )}

      {recovery?.portal_state &&
        recovery.portal_state !== 'LOGIN_READY' &&
        !isChecking && (
          <div className="alert alert-warning" style={{ marginBottom: 12 }}>
            <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
            <div>
              <strong>
                Detected State: {recovery.portal_state}
                {recovery.http_status ? ` (HTTP ${recovery.http_status})` : ''}
              </strong>
              <div style={{ marginTop: 4 }}>{recovery.message}</div>
              <div style={{ marginTop: 6, fontSize: '0.85rem' }}>
                Retries used: <strong>{recovery.retries_used}</strong> /{' '}
                {recovery.max_retries}
                {recovery.next_retry_delay_seconds && !recovery.retry_limit_reached
                  ? ` • Next retry backoff: ${recovery.next_retry_delay_seconds}s`
                  : ''}
              </div>
            </div>
          </div>
        )}

      {recovery?.retry_limit_reached && !isChecking && (
        <div className="alert alert-danger" style={{ marginBottom: 12 }}>
          <ShieldAlert size={18} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <strong>Retry limit reached:</strong> Maximum of {recovery.max_retries} retries
            exhausted. Please wait before trying again later. Your 10 pilgrim labels, two batches,
            and booking details remain safely preserved.
          </div>
        </div>
      )}

      <div className="actions-row">
        {onCheckNow && !recovery?.portal_state && (
          <button
            type="button"
            className="btn btn-accent btn-sm"
            disabled={isChecking}
            onClick={onCheckNow}
          >
            <RefreshCw size={15} />
            {isChecking ? 'Checking portal...' : 'Check Official Portal'}
          </button>
        )}

        {onRetry &&
          recovery?.portal_state &&
          recovery.portal_state !== 'LOGIN_READY' &&
          !recovery.retry_limit_reached && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={!canRetryNow}
              onClick={onRetry}
            >
              <RefreshCw size={15} />
              {secondsLeft > 0
                ? `Wait ${secondsLeft}s to Retry (Attempt ${recovery.retries_used + 1} of ${recovery.max_retries})`
                : `Retry Portal Check (Attempt ${recovery.retries_used + 1} of ${recovery.max_retries})`}
            </button>
          )}
      </div>
    </div>
  );
}
