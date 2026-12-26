const API_BASE = '/api';

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, options);
  const contentType = res.headers.get('content-type') || '';
  const data = contentType.includes('application/json') ? await res.json() : null;
  if (!res.ok) {
    const message = data?.detail || `Request failed (${res.status})`;
    throw new Error(message);
  }
  return data;
}

export const api = {
  health: () => request('/health'),

  getPilgrims: () => request('/pilgrims'),
  updatePilgrims: (pilgrims) =>
    request('/pilgrims', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pilgrims }),
    }),

  getBatches: () => request('/batches'),
  updateBatch: (batch) =>
    request('/batches', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ batch }),
    }),

  getPreparation: () => request('/booking-preparations'),
  savePreparation: (payload) =>
    request('/booking-preparations', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  getHistory: () => request('/booking-history'),
  recordBookingAttempt: (payload) =>
    request('/booking-history', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  resolveHistory: (historyId, payload) =>
    request(`/booking-history/${historyId}/resolve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  uploadConfirmation: async (historyId, { file, confirmation_datetime, booking_reference }) => {
    const form = new FormData();
    if (file) form.append('file', file);
    if (confirmation_datetime) form.append('confirmation_datetime', confirmation_datetime);
    if (booking_reference) form.append('booking_reference', booking_reference);
    return request(`/booking-history/${historyId}/confirmation`, {
      method: 'POST',
      body: form,
    });
  },
  getPdfUrl: (historyId) => `${API_BASE}/booking-history/${historyId}/pdf`,

  getPortalStatus: () => request('/portal/status'),
  openPortal: (batch_number = null, target = 'login') =>
    request('/portal/open', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ batch_number, target }),
    }),
  retryPortal: (batch_number = null, target = 'login', user_confirmed_retry = true) =>
    request('/portal/retry', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ batch_number, target, user_confirmed_retry }),
    }),
  resetPortalRecovery: () =>
    request('/portal/reset-recovery', {
      method: 'POST',
    }),

  deleteLocalData: () =>
    request('/local-data', {
      method: 'DELETE',
    }),

  getMonitorStatus: () => request('/monitor/status'),
  startMonitor: (recipient_email = null) =>
    request('/monitor/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ recipient_email: recipient_email || null }),
    }),
  pauseMonitor: () =>
    request('/monitor/pause', {
      method: 'POST',
    }),
  resumeMonitor: () =>
    request('/monitor/resume', {
      method: 'POST',
    }),
  stopMonitor: () =>
    request('/monitor/stop', {
      method: 'POST',
    }),
  testMonitorEmail: (recipient_email = null) =>
    request('/monitor/test-email', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ recipient_email: recipient_email || null }),
    }),
  openMonitorPortal: () =>
    request('/monitor/open-portal', {
      method: 'POST',
    }),

  getGoogleGmailStatus: () => request('/monitor/google/status'),
  connectGoogleGmail: () =>
    request('/monitor/google/connect', {
      method: 'POST',
    }),
  testGoogleGmail: (recipient_email = null) =>
    request('/monitor/google/test-email', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ recipient_email: recipient_email || null }),
    }),
  disconnectGoogleGmail: () =>
    request('/monitor/google/disconnect', {
      method: 'POST',
    }),

  getAvailability: () => request('/availability'),
  checkAvailability: () =>
    request('/availability/check', {
      method: 'POST',
    }),
};
