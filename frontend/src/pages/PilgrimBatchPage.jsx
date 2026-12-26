import { useEffect, useState } from 'react';
import { Save, AlertCircle, ShieldAlert } from 'lucide-react';
import { api } from '../api';

export default function PilgrimBatchPage() {
  const [pilgrims, setPilgrims] = useState([]);
  const [batches, setBatches] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  async function load() {
    try {
      const [pData, bData] = await Promise.all([api.getPilgrims(), api.getBatches()]);
      setPilgrims(pData);
      setBatches(bData);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  const batch1Count = pilgrims.filter((p) => p.batch_assignment === 1).length;
  const batch2Count = pilgrims.filter((p) => p.batch_assignment === 2).length;
  const batch1Confirmed = batches.find((b) => b.batch_number === 1)?.status === 'Confirmed';
  const batch2Confirmed = batches.find((b) => b.batch_number === 2)?.status === 'Confirmed';

  function updateField(id, field, value) {
    setPilgrims((prev) =>
      prev.map((p) => (p.id === id ? { ...p, [field]: value } : p))
    );
  }

  async function handleSave(e) {
    e.preventDefault();
    setError('');
    setMessage('');

    if (batch1Count > 5 || batch2Count > 5) {
      setError('Each batch can contain at most 5 pilgrims.');
      return;
    }

    setSaving(true);
    try {
      const updated = await api.updatePilgrims(pilgrims);
      setPilgrims(updated);
      setMessage('Local pilgrim labels and batch assignments saved.');
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h2>Pilgrim Batch Selection</h2>
          <p>Label your 10 saved portal profiles locally and assign them into two batches of five.</p>
        </div>
      </div>

      <div className="alert alert-info">
        <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
        <div>
          <strong>Local-Only List:</strong> This list is NOT synchronized with{' '}
          <code>sabarimalaonline.org</code>. Use display labels (names or nicknames) to plan your
          booking order, and verify the exact 5 profiles on the official portal before submitting.
        </div>
      </div>

      <div className="alert alert-warning">
        <ShieldAlert size={18} style={{ flexShrink: 0, marginTop: 2 }} />
        <div>
          <strong>Privacy Rule:</strong> Do not enter Aadhaar numbers, passport numbers, ID scans,
          or photographs here.
        </div>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}

      <div className="grid-2" style={{ marginBottom: 16 }}>
        <div className="stat-box">
          <div className="stat-label">Batch 1 — First five pilgrims</div>
          <div className="stat-value">
            {batch1Count} / 5 assigned {batch1Confirmed ? '(Confirmed - Locked)' : ''}
          </div>
        </div>
        <div className="stat-box">
          <div className="stat-label">Batch 2 — Next five pilgrims</div>
          <div className="stat-value">
            {batch2Count} / 5 assigned {batch2Confirmed ? '(Confirmed - Locked)' : ''}
          </div>
        </div>
      </div>

      <div className="card">
        {loading ? (
          <p>Loading pilgrims...</p>
        ) : (
          <form onSubmit={handleSave}>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Display Label (Local Reference)</th>
                    <th>Batch Assignment</th>
                    <th>Include in Booking</th>
                  </tr>
                </thead>
                <tbody>
                  {pilgrims.map((p) => {
                    const lockedByBatch =
                      (p.batch_assignment === 1 && batch1Confirmed) ||
                      (p.batch_assignment === 2 && batch2Confirmed);
                    return (
                      <tr key={p.id}>
                        <td>{p.id}</td>
                        <td>
                          <input
                            type="text"
                            value={p.display_label}
                            maxLength={80}
                            required
                            onChange={(e) => updateField(p.id, 'display_label', e.target.value)}
                            style={{ width: '100%', padding: '7px 10px', borderRadius: 6, border: '1px solid var(--border)' }}
                          />
                        </td>
                        <td>
                          <select
                            value={p.batch_assignment ?? ''}
                            disabled={lockedByBatch}
                            onChange={(e) =>
                              updateField(
                                p.id,
                                'batch_assignment',
                                e.target.value === '' ? null : Number(e.target.value)
                              )
                            }
                            style={{ padding: '7px 10px', borderRadius: 6, border: '1px solid var(--border)' }}
                          >
                            <option value="">Unassigned</option>
                            <option value="1" disabled={batch1Confirmed}>
                              Batch 1 (First five)
                            </option>
                            <option value="2" disabled={batch2Confirmed}>
                              Batch 2 (Next five)
                            </option>
                          </select>
                        </td>
                        <td>
                          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                            <input
                              type="checkbox"
                              checked={p.selected}
                              disabled={lockedByBatch}
                              onChange={(e) => updateField(p.id, 'selected', e.target.checked)}
                            />
                            Selected
                          </label>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="actions-row" style={{ marginTop: 18, justifyContent: 'flex-end' }}>
              <button type="submit" className="btn btn-primary" disabled={saving}>
                <Save size={16} />
                {saving ? 'Saving...' : 'Save Batch Assignments'}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
