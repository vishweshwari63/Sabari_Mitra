import { BrowserRouter, Route, Routes } from 'react-router-dom';
import Layout from './components/Layout';
import DashboardPage from './pages/DashboardPage';
import PilgrimBatchPage from './pages/PilgrimBatchPage';
import BookingPreparationPage from './pages/BookingPreparationPage';
import BatchStatusPage from './pages/BatchStatusPage';
import BookingHistoryPage from './pages/BookingHistoryPage';
import PortalMonitorPage from './pages/PortalMonitorPage';
import SettingsPage from './pages/SettingsPage';

export default function App() {
  return (
    <BrowserRouter>
      <Layout>
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/monitor" element={<PortalMonitorPage />} />
          <Route path="/pilgrims" element={<PilgrimBatchPage />} />
          <Route path="/prepare" element={<BookingPreparationPage />} />
          <Route path="/batch-1" element={<BatchStatusPage batchNumber={1} />} />
          <Route path="/batch-2" element={<BatchStatusPage batchNumber={2} />} />
          <Route path="/history" element={<BookingHistoryPage />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}
