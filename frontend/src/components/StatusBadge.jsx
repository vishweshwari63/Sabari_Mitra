import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  CircleDashed,
} from 'lucide-react';

export default function StatusBadge({ status }) {
  switch (status) {
    case 'Confirmed':
      return (
        <span className="badge badge-confirmed">
          <CheckCircle2 size={14} /> Confirmed
        </span>
      );
    case 'In Progress':
      return (
        <span className="badge badge-in-progress">
          <Clock size={14} /> In Progress
        </span>
      );
    case 'Needs Attention':
      return (
        <span className="badge badge-needs-attention">
          <AlertTriangle size={14} /> Needs Attention
        </span>
      );
    default:
      return (
        <span className="badge badge-not-started">
          <CircleDashed size={14} /> Not Started
        </span>
      );
  }
}
