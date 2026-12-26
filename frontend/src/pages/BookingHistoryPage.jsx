import { useEffect, useState } from 'react';
import { FileText, Printer, Upload, CheckCircle2, ExternalLink } from 'lucide-react';
import { api } from '../api';
import StatusBadge from '../components/StatusBadge';

export default function BookingHistoryPage() {
  const [records, setRecords] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [editingId, setEditingId] = useState(null);
  const [refInput, setRefInput] = useState('');
  const [dtInput, setDtInput] = useState('');

  async function loadHistory() {
    try {
      setError('');
      const data = await api.getHistory();
      setRecords(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadHistory();
  }, []);

  async function handlePdfUpload(recordId, file) {
    if (!file) return;
    setError('');
    setMessage('');
    try {
      await api.uploadConfirmation(recordId, { file });
      setMessage('Confirmation PDF attached and saved locally.');
      await loadHistory();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleSaveMeta(recordId) {
    setError('');
    setMessage('');
    try {
      await api.uploadConfirmation(recordId, {
        confirmation_datetime: dtInput || undefined,
        booking_reference: refInput || undefined,
      });
      setEditingId(null);
      setMessage('Confirmation details updated.');
      await loadHistory();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleResolve(recordId, confirmed) {
    setError('');
    setMessage('');
    try {
      await api.resolveHistory(recordId, {
        status: confirmed ? 'Confirmed' : 'Needs Attention',
        user_confirmed_success: confirmed,
        confirmation_datetime: confirmed ? new Date().toISOString().slice(0, 16) : null,
      });
      setMessage(
        confirmed
          ? 'Booking marked as Confirmed.'
          : 'Booking remains marked as Needs Attention.'
      );
      await loadHistory();
    } catch (err) {
      setError(err.message);
    }
  }

  function handlePrintPdf(recordId) {
    const win = window.open(api.getPdfUrl(recordId), '_blank', 'noopener,noreferrer');
    if (win) {
      win.addEventListener('load', () => {
        try {
          win.print();
        } catch {
          // User can print directly from the opened PDF viewer
        }
      });
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Booking History</h2>
          <p>Manage recorded batch outcomes and genuine confirmation PDFs from the official portal.</p>
        </div>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}

      {loading ? (
        <div className="card">Loading booking history...</div>
      ) : records.length === 0 ? (
        <div className="card">
          <p style={{ margin: 0, color: 'var(--text-muted)' }}>
            No booking history recorded yet. Complete Batch 1 on the official portal and record your
            result to see it here.
          </p>
        </div>
      ) : (
        records.map((rec) => (
          <div key={rec.id} className="card">
            <div className="card-title">
              <div>
                <strong>
                  Batch {rec.batch_number} — {rec.darshan_date}
                </strong>
                <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)', fontWeight: 400 }}>
                  {rec.route_preference}
                  {rec.preferred_time_slot ? ` • ${rec.preferred_time_slot}` : ''}
                </div>
              </div>
              <StatusBadge status={rec.status} />
            </div>

            <div className="grid-3" style={{ marginBottom: 14 }}>
              <div className="stat-box">
                <div className="stat-label">Pilgrims ({rec.pilgrim_labels.length})</div>
                <div style={{ fontSize: '0.92rem', marginTop: 4 }}>
                  {rec.pilgrim_labels.join(', ')}
                </div>
              </div>
              <div className="stat-box">
                <div className="stat-label">Confirmation Date & Time</div>
                <div style={{ fontSize: '0.92rem', marginTop: 4 }}>
                  {rec.confirmation_datetime || 'Not recorded'}
                </div>
              </div>
              <div className="stat-box">
                <div className="stat-label">Booking Reference</div>
                <div style={{ fontSize: '0.92rem', marginTop: 4 }}>
                  {rec.booking_reference || 'Not recorded'}
                </div>
              </div>
            </div>

            {rec.status === 'Needs Attention' && (
              <div className="alert alert-warning">
                <div>
                  <strong>Uncertain Status:</strong> Confirm whether the official portal actually
                  completed this booking before retrying or starting Batch 2.
                  <div className="actions-row" style={{ marginTop: 10 }}>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => handleResolve(rec.id, true)}
                    >
                      <CheckCircle2 size={15} /> Official Portal Confirmed It
                    </button>
                  </div>
                </div>
              </div>
            )}

            {rec.status === 'Confirmed' && (
              <div className="actions-row">
                <label className="btn btn-secondary btn-sm" style={{ cursor: 'pointer' }}>
                  <Upload size={15} />
                  {rec.pdf_filename ? 'Replace Confirmation PDF' : 'Attach Confirmation PDF'}
                  <input
                    type="file"
                    accept="application/pdf,.pdf"
                    hidden
                    onChange={(e) => handlePdfUpload(rec.id, e.target.files?.[0])}
                  />
                </label>

                {rec.pdf_filename && (
                  <>
                    <span style={{ fontSize: '0.88rem', color: 'var(--text-muted)' }}>
                      <FileText size={14} style={{ verticalAlign: 'middle' }} />{' '}
                      <strong>{rec.pdf_filename}</strong>
                    </span>
                    <a
                      href={api.getPdfUrl(rec.id)}
                      target="_blank"
                      rel="noreferrer"
                      className="btn btn-primary btn-sm"
                    >
                      <ExternalLink size={15} /> Open PDF
                    </a>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => handlePrintPdf(rec.id)}
                    >
                      <Printer size={15} /> Print PDF
                    </button>
                  </>
                )}

                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => {
                    setEditingId(editingId === rec.id ? null : rec.id);
                    setRefInput(rec.booking_reference || '');
                    setDtInput(rec.confirmation_datetime || '');
                  }}
                >
                  Edit Reference / Time
                </button>
              </div>
            )}

            {editingId === rec.id && (
              <div
                style={{
                  marginTop: 14,
                  paddingTop: 14,
                  borderTop: '1px solid var(--border)',
                  display: 'flex',
                  flexWrap: 'wrap',
                  gap: 12,
                  alignItems: 'flex-end',
                }}
              >
                <div className="form-group">
                  <label>Confirmation Date & Time</label>
                  <input
                    type="text"
                    placeholder="YYYY-MM-DD HH:MM"
                    value={dtInput}
                    onChange={(e) => setDtInput(e.target.value)}
                  />
                </div>
                <div className="form-group">
                  <label>Booking Reference</label>
                  <input
                    type="text"
                    placeholder="Optional reference"
                    value={refInput}
                    onChange={(e) => setRefInput(e.target.value)}
                  />
                </div>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => handleSaveMeta(rec.id)}
                >
                  Save Details
                </button>
              </div>
            )}
          </div>
        ))
      )}
    </div>
  );
}
