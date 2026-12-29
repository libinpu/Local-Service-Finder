document.addEventListener('DOMContentLoaded', () => {
  const button = document.querySelector('[data-request-geolocate]');
  if (!button) return;
  const latitude = document.querySelector('[data-request-latitude]');
  const longitude = document.querySelector('[data-request-longitude]');
  const status = document.querySelector('[data-request-location-status]');
  const mapElement = document.querySelector('[data-request-pin-map]');
  let map, marker;
  const setPoint = (lat, lon, zoom = 15) => {
    latitude.value = Number(lat).toFixed(7); longitude.value = Number(lon).toFixed(7);
    if (map && marker) { marker.setLatLng([lat, lon]); map.setView([lat, lon], zoom); }
  };
  if (mapElement && window.L) {
    const keralaBounds = window.L.latLngBounds([8.1, 74.8], [12.9, 77.5]);
    map = window.L.map(mapElement, { scrollWheelZoom: false, minZoom: 7, maxBounds: keralaBounds, maxBoundsViscosity: 1.0 }).setView([10.5, 76.3], 7);
    window.L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18, attribution: '&copy; OpenStreetMap contributors' }).addTo(map);
    marker = window.L.marker([10.5, 76.3], { draggable: true }).addTo(map);
    marker.on('dragend', () => { const point = marker.getLatLng(); setPoint(point.lat, point.lng); });
    map.on('click', (event) => setPoint(event.latlng.lat, event.latlng.lng));
    const invalidate = () => map.invalidateSize();
    window.setTimeout(invalidate, 50);
    window.addEventListener('resize', invalidate);
    window.addEventListener('load', invalidate);
    document.fonts?.ready?.then(invalidate);
  }
  const localitySelect = document.querySelector('[data-locality-select]');
  localitySelect?.addEventListener('change', () => {
    const option = localitySelect.selectedOptions[0];
    if (option?.dataset.lat && option?.dataset.lon) {
      setPoint(Number(option.dataset.lat), Number(option.dataset.lon), 14);
      if (status) status.textContent = `Approximate locality pin selected · ${localitySelect.value}.`;
    }
  });
  button.addEventListener('click', () => {
    if (!navigator.geolocation) { status.textContent = 'Location is unavailable. Choose a district and locality.'; return; }
    button.disabled = true;
    status.textContent = 'Requesting location permission…';
    navigator.geolocation.getCurrentPosition((position) => {
      setPoint(position.coords.latitude, position.coords.longitude, 15);
      status.textContent = `Location ready · accuracy about ${Math.round(position.coords.accuracy)} m. The pin is approximate for nearby search.`;
      button.disabled = false;
    }, () => {
      status.textContent = 'Location permission was denied or unavailable. Choose a district and locality instead.';
      button.disabled = false;
    }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 });
  });
});
