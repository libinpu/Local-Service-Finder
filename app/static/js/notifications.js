document.addEventListener('DOMContentLoaded', () => {
  const bell = document.querySelector('[data-notifications-poll]');
  if (!bell) return;
  let lastId = Number(bell.dataset.lastId) || 0;
  const soundKey = 'localmate-notification-sound';
  const playSound = () => {
    if (localStorage.getItem(soundKey) !== 'on') return;
    try {
      const context = new AudioContext(); const oscillator = context.createOscillator(); const gain = context.createGain();
      oscillator.frequency.value = 660; gain.gain.value = .04; oscillator.connect(gain); gain.connect(context.destination);
      oscillator.start(); oscillator.stop(context.currentTime + .12); oscillator.onended = () => context.close();
    } catch (_) { /* Sound is an optional preference. */ }
  };
  const permissionLink = document.querySelector('[data-browser-notification-permission]');
  permissionLink?.addEventListener('click', () => {
    if ('Notification' in window && Notification.permission === 'default') Notification.requestPermission();
  });
  const poll = async () => {
    try {
      const response = await fetch(`/api/notifications/poll?after=${lastId}`, { headers: { Accept: 'application/json' } });
      if (!response.ok) return;
      const data = await response.json();
      const count = bell.querySelector('.count-pill');
      if (data.unread && !count) { const badge = document.createElement('span'); badge.className = 'count-pill'; badge.textContent = data.unread; bell.append(badge); }
      else if (count && data.unread) count.textContent = data.unread;
      else if (count) count.remove();
      data.notifications.forEach((item) => {
        lastId = Math.max(lastId, item.id);
        if (window.Notification?.permission === 'granted') {
          const notification = new Notification(item.title, { body: item.message });
          notification.onclick = () => { window.location.href = item.target_url; };
        }
        playSound();
      });
    } catch (_) { /* The next poll retries. */ }
  };
  document.querySelectorAll('[data-notification-sound]').forEach((button) => {
    const sync = () => { const on = localStorage.getItem(soundKey) === 'on'; button.setAttribute('aria-pressed', String(on)); button.textContent = `Notification sound: ${on ? 'On' : 'Off'}`; };
    sync(); button.addEventListener('click', () => { localStorage.setItem(soundKey, localStorage.getItem(soundKey) === 'on' ? 'off' : 'on'); sync(); });
  });
  window.setInterval(poll, 5000);
});
