import { NavLink } from 'react-router-dom';
import {
  Activity,
  LayoutDashboard,
  Users,
  ClipboardList,
  Layers,
  History,
  Settings,
  ShieldCheck,
} from 'lucide-react';

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/monitor', label: 'Portal Monitor', icon: Activity },
  { to: '/pilgrims', label: 'Pilgrim Batch Selection', icon: Users },
  { to: '/prepare', label: 'Booking Preparation', icon: ClipboardList },
  { to: '/batch-1', label: 'Batch 1 Status', icon: Layers },
  { to: '/batch-2', label: 'Batch 2 Status', icon: Layers },
  { to: '/history', label: 'Booking History', icon: History },
  { to: '/settings', label: 'Settings', icon: Settings },
];

export default function Layout({ children }) {
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <h1>SABARI MITRA</h1>
          <p>Your Sabarimala Virtual-Q booking companion.</p>
        </div>

        <nav className="nav-list" aria-label="Main navigation">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
            >
              <Icon size={18} />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
            <ShieldCheck size={15} color="#f7c873" />
            <strong>Local-Only Companion</strong>
          </div>
          No passwords, OTPs, cookies, or Aadhaar numbers are stored. All portal actions are manual.
        </div>
      </aside>

      <main className="main-content">{children}</main>
    </div>
  );
}
