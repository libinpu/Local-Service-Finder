document.addEventListener('DOMContentLoaded', () => {
  const button = document.querySelector('[data-provider-presence]');
  const initialOnline = button ? button.dataset.online === 'true' : document.body.dataset.providerOnline === 'true';
  if (!button && !initialOnline) return;
  const token = document.querySelector('meta[name="csrf-token"]')?.content || '';
  const status = document.querySelector('[data-presence-status]');
  let heartbeatTimer = null;
  const post = async (path, values = {}) => {
    const response = await fetch(path, { method: 'POST', headers: {
      'Content-Type': 'application/x-www-form-urlencoded', 'X-CSRFToken': token,
    }, body: new URLSearchParams(values) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.message || 'Could not update your online status.');
    return data;
  };
  const position = () => new Promise((resolve, reject) => navigator.geolocation.getCurrentPosition(resolve, reject,
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 }));
  const setOnlineUi = (online) => {
    button.dataset.online = String(online);
    button.textContent = online ? 'Go offline' : 'Go online and share location';
    status.textContent = online ? 'Online · location shared approximately' : 'Offline';
  };
  const heartbeat = async () => {
    try {
      const current = await position();
      await post('/provider/presence/heartbeat', { latitude: current.coords.latitude, longitude: current.coords.longitude });
      if (status) status.textContent = `Online · location accuracy ${Math.round(current.coords.accuracy)} m`;
    } catch (_) {
      if (status) status.textContent = 'Location update missed. Your online status will expire if updates stop.';
    }
  };
  const startHeartbeat = () => {
    if (heartbeatTimer) window.clearInterval(heartbeatTimer);
    heartbeatTimer = window.setInterval(heartbeat, 30000);
  };
  if (initialOnline) { heartbeat(); startHeartbeat(); }
  if (!button) return;
  button.addEventListener('click', async () => {
    button.disabled = true;
    try {
      if (button.dataset.online === 'true') {
        if (heartbeatTimer) window.clearInterval(heartbeatTimer);
        heartbeatTimer = null;
        await post('/provider/presence/offline');
        setOnlineUi(false);
      } else {
        if (!navigator.geolocation) throw new Error('This browser does not support location sharing.');
        const current = await position();
        await post('/provider/presence', { action: 'online', consent: 'yes',
          latitude: current.coords.latitude, longitude: current.coords.longitude });
        setOnlineUi(true);
        if (status) status.textContent = `Online · location accuracy ${Math.round(current.coords.accuracy)} m`;
        startHeartbeat();
      }
    } catch (error) { if (status) status.textContent = error.message; }
    finally { button.disabled = false; }
  });
});
