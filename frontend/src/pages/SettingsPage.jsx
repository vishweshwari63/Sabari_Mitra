import { useState } from 'react';
import { ShieldCheck, Trash2 } from 'lucide-react';
import { api } from '../api';

export default function SettingsPage() {
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  async function handleDeleteAll() {
    setError('');
    setMessage('');
    setDeleting(true);
    try {
      const res = await api.deleteLocalData();
      setMessage(res.message);
      setConfirming(false);
    } catch (err) {
      setError(err.message);
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Settings & Privacy</h2>
          <p>Local data management and privacy guarantees for SABARI MITRA.</p>
        </div>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}

      <div className="card">
        <h3 className="card-title">
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            <ShieldCheck size={18} color="var(--success)" /> Security & Privacy Guarantees
          </span>
        </h3>
        <ul style={{ margin: 0, paddingLeft: 20, lineHeight: 1.8 }}>
          <li>Runs strictly on localhost (127.0.0.1) with local SQLite storage.</li>
          <li>Never transmits pilgrim details to external APIs or cloud services.</li>
          <li>Never stores portal passwords, OTPs, session cookies, or browser auth tokens.</li>
          <li>Never stores Aadhaar numbers, passport numbers, ID scans, or photographs.</li>
          <li>Never automates login, form filling, profile selection, or booking submission.</li>
        </ul>
      </div>

      <div className="card">
        <h3 className="card-title">Clear All Local Data</h3>
        <p style={{ marginTop: 0, color: 'var(--text-muted)' }}>
          Removes all saved booking preparations, batch progress, booking history records,
          attached confirmation PDFs, and resets the 10 pilgrim labels to defaults.
        </p>

        {!confirming ? (
          <button
            type="button"
            className="btn btn-danger"
            onClick={() => setConfirming(true)}
          >
            <Trash2 size={16} /> Clear Local Data
          </button>
        ) : (
          <div className="alert alert-danger" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
            <span>Are you sure? This permanently deletes all local records and PDFs.</span>
            <div className="actions-row">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setConfirming(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-danger btn-sm"
                disabled={deleting}
                onClick={handleDeleteAll}
              >
                {deleting ? 'Deleting...' : 'Yes, Delete Everything'}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
