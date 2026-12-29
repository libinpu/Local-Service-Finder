document.addEventListener('DOMContentLoaded', () => {
  const token = document.querySelector('meta[name="csrf-token"]')?.content || '';
  document.querySelectorAll('[data-provider-live-location]').forEach((button) => {
    let watchId = null;
    let lastSent = 0;
    button.addEventListener('click', () => {
      if (button.dataset.enabled !== 'true') { window.alert('First enable and submit the explicit location-sharing consent above.'); return; }
      if (!navigator.geolocation) { window.alert('This browser does not provide location services.'); return; }
      if (watchId !== null) { navigator.geolocation.clearWatch(watchId); watchId = null; button.textContent = 'Resume location sharing'; return; }
      button.disabled = true;
      const send = async (position) => {
        if (Date.now() - lastSent < 10000) return;
        lastSent = Date.now();
        const body = new URLSearchParams({ latitude: position.coords.latitude, longitude: position.coords.longitude });
        try {
          const response = await fetch(`/provider/bookings/${button.dataset.bookingId}/location`, {
            method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'X-CSRFToken': token }, body,
          });
          if (!response.ok) throw new Error('Location could not be shared. Confirm sharing is enabled and try again.');
          button.textContent = `Sharing location · accuracy ${Math.round(position.coords.accuracy)} m · Stop`;
        } catch (error) { window.alert(error.message); }
        finally { button.disabled = false; }
      };
      watchId = navigator.geolocation.watchPosition(send, () => {
        window.alert('Location permission was denied or unavailable. Check Chrome site permissions.');
        if (watchId !== null) navigator.geolocation.clearWatch(watchId);
        watchId = null; button.disabled = false;
      }, { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 });
      button.textContent = 'Waiting for location…';
    });
  });
});
