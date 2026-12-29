document.addEventListener('DOMContentLoaded', () => {
  const maps = new Map();
  const KERALA_BOUNDS = window.L ? window.L.latLngBounds([8.1, 74.8], [12.9, 77.5]) : null;
  document.querySelectorAll('[data-provider-map]').forEach((element) => {
    const latitude = Number(element.dataset.lat);
    const longitude = Number(element.dataset.lon);
    if (!window.L || !Number.isFinite(latitude) || !Number.isFinite(longitude)) {
      element.textContent = 'Map unavailable. The address and directions link are still available.';
      element.classList.add('map-fallback');
      return;
    }
    const editable = element.dataset.editable === 'true';
    const inKerala = latitude >= 8.1 && latitude <= 12.9 && longitude >= 74.8 && longitude <= 77.5;
    const startLat = inKerala ? latitude : 10.5;
    const startLon = inKerala ? longitude : 76.3;
    const map = L.map(element, { scrollWheelZoom: false, minZoom: 7, maxBounds: KERALA_BOUNDS, maxBoundsViscosity: 1.0 }).setView([startLat, startLon], inKerala ? (editable ? 14 : (element.dataset.exact === 'true' ? 16 : 12)) : 7);
    maps.set(element.id, { map, marker: null });
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
    const marker = L.marker([latitude, longitude], { draggable: editable }).addTo(map);
    maps.get(element.id).marker = marker;
    if (editable) {
      const latInput = document.getElementById(element.dataset.latInput);
      const lonInput = document.getElementById(element.dataset.lonInput);
      const updateFields = (point) => {
        if (latInput) latInput.value = point.lat.toFixed(7);
        if (lonInput) lonInput.value = point.lng.toFixed(7);
        element.dispatchEvent(new CustomEvent('localmap:changed', { detail: point }));
      };
      marker.on('dragend', (event) => updateFields(event.target.getLatLng()));
      map.on('click', (event) => {
        marker.setLatLng(event.latlng);
        updateFields(event.latlng);
      });
    }
    const invalidate = () => map.invalidateSize();
    window.setTimeout(invalidate, 50);
    window.addEventListener('resize', invalidate);
    window.addEventListener('load', invalidate);
    document.fonts?.ready?.then(invalidate);
  });
  document.querySelectorAll('[data-live-provider-map]').forEach((element) => {
    if (!window.L) return;
    const latitude = Number(element.dataset.lat), longitude = Number(element.dataset.lon);
    const map = L.map(element, { scrollWheelZoom: false, minZoom: 7, maxBounds: KERALA_BOUNDS, maxBoundsViscosity: 1.0 }).setView([latitude, longitude], 13);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
    const marker = L.marker([latitude, longitude]).addTo(map);
    const status = element.parentElement.querySelector('[data-live-status]');
    const refresh = async () => {
      try {
        const response = await fetch(`/account/bookings/${element.dataset.bookingId}/live-location`, { headers: { Accept: 'application/json' } });
        const data = await response.json();
        if (!data.sharing) { if (status) status.textContent = 'Live location sharing has paused.'; return; }
        marker.setLatLng([data.latitude, data.longitude]);
        map.panTo([data.latitude, data.longitude]);
        if (status) status.textContent = `Updated ${data.updated_at ? new Date(data.updated_at).toLocaleTimeString() : 'just now'} · refreshes every 10 seconds.`;
      } catch (_) { if (status) status.textContent = 'Could not refresh the live location. Retrying in 10 seconds.'; }
    };
    refresh();
    window.setInterval(refresh, 10000);
    const invalidate = () => map.invalidateSize();
    window.setTimeout(invalidate, 50);
    window.addEventListener('resize', invalidate);
    window.addEventListener('load', invalidate);
    document.fonts?.ready?.then(invalidate);
  });
  document.addEventListener('localmap:set', (event) => {
    const mapId = event.detail?.mapId;
    const point = event.detail?.point;
    const state = maps.get(mapId);
    if (!state || !point) return;
    state.marker.setLatLng([point.lat, point.lng]);
    state.map.setView([point.lat, point.lng], 16);
    document.getElementById(mapId)?.dispatchEvent(new CustomEvent('localmap:changed', { detail: point }));
  });
});
