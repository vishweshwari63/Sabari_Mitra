import { useState } from 'react';
import { X } from 'lucide-react';
import { api } from '../api';

export default function BatchCompletionModal({ batchNumber, onClose, onCompleted }) {
  const [outcome, setOutcome] = useState('confirmed');
  const [bookingReference, setBookingReference] = useState('');
  const [confirmationDatetime, setConfirmationDatetime] = useState(
    new Date().toISOString().slice(0, 16)
  );
  const [notes, setNotes] = useState('');
  const [pdfFile, setPdfFile] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSubmitting(true);

    try {
      const userConfirmedSuccess = outcome === 'confirmed';
      const historyRecord = await api.recordBookingAttempt({
        batch_number: batchNumber,
        user_confirmed_success: userConfirmedSuccess,
        confirmation_datetime: userConfirmedSuccess ? confirmationDatetime : null,
        booking_reference: bookingReference || null,
        notes: notes || null,
      });

      if (userConfirmedSuccess && pdfFile) {
        await api.uploadConfirmation(historyRecord.id, {
          file: pdfFile,
          confirmation_datetime: confirmationDatetime,
          booking_reference: bookingReference || null,
        });
      }

      onCompleted();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true">
      <div className="modal-card">
        <div className="card-title" style={{ marginBottom: 14 }}>
          <span>Record Batch {batchNumber} Portal Result</span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={onClose}
            aria-label="Close"
          >
            <X size={16} />
          </button>
        </div>

        {error && <div className="alert alert-danger">{error}</div>}

        <form onSubmit={handleSubmit}>
          <div className="form-group" style={{ marginBottom: 14 }}>
            <label>Did the official portal display a successful booking?</label>
            <select value={outcome} onChange={(e) => setOutcome(e.target.value)}>
              <option value="confirmed">
                Yes — Official portal showed a successful booking (Confirmed)
              </option>
              <option value="uncertain">
                No / Uncertain — Portal failed, timed out, or result unclear (Needs Attention)
              </option>
            </select>
          </div>

          {outcome === 'confirmed' && (
            <>
              <div className="form-group" style={{ marginBottom: 14 }}>
                <label>Confirmation Date & Time</label>
                <input
                  type="datetime-local"
                  value={confirmationDatetime}
                  onChange={(e) => setConfirmationDatetime(e.target.value)}
                />
              </div>

              <div className="form-group" style={{ marginBottom: 14 }}>
                <label>Booking Reference (Optional)</label>
                <input
                  type="text"
                  placeholder="Enter reference shown on official portal (optional)"
                  value={bookingReference}
                  onChange={(e) => setBookingReference(e.target.value)}
                />
              </div>

              <div className="form-group" style={{ marginBottom: 14 }}>
                <label>Attach Official Confirmation PDF (Optional now, can attach later in History)</label>
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  onChange={(e) => setPdfFile(e.target.files?.[0] || null)}
                />
              </div>
            </>
          )}

          <div className="form-group" style={{ marginBottom: 16 }}>
            <label>Notes (Optional)</label>
            <textarea
              rows={2}
              placeholder="Any observations from the portal..."
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>

          <div className="actions-row" style={{ justifyContent: 'flex-end' }}>
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? 'Saving...' : 'Save Result'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
