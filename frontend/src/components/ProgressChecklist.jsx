import { CheckCircle2, Circle } from 'lucide-react';

const STEP_LABELS = [
  { key: 'details_prepared', label: 'Details prepared' },
  { key: 'portal_opened', label: 'Portal opened' },
  { key: 'user_logged_in', label: 'User logged in' },
  { key: 'details_checked', label: 'Details checked' },
  { key: 'booking_completed_by_user', label: 'Booking completed by user' },
  { key: 'confirmation_pdf_saved', label: 'Confirmation PDF saved' },
];

export default function ProgressChecklist({ progress }) {
  if (!progress) return null;

  return (
    <div className="progress-steps">
      {STEP_LABELS.map(({ key, label }) => {
        const done = Boolean(progress[key]);
        return (
          <div key={key} className={`step-pill${done ? ' done' : ''}`}>
            {done ? <CheckCircle2 size={16} /> : <Circle size={16} />}
            <span>{label}</span>
          </div>
        );
      })}
    </div>
  );
}
