document.addEventListener('DOMContentLoaded', async () => {
  const el = document.querySelector('[data-admin-live-map]');
  if (!el) return;
  let L = window.L;
  if (!L) {
    await new Promise((resolve) => {
      const css = document.createElement('link'); css.rel = 'stylesheet';
      css.href = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css'; document.head.append(css);
      const script = document.createElement('script'); script.src = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';
      script.onload = () => { L = window.L; resolve(); }; script.onerror = resolve; document.head.append(script);
    });
  }
  if (!L) { el.textContent = 'Map tiles could not load. The live provider list is available below.'; return; }
  const points = JSON.parse(el.dataset.points || '[]');
  const bounds = L.latLngBounds([8.1, 74.8], [12.9, 77.5]);
  const map = L.map(el, { scrollWheelZoom: false, minZoom: 7, maxBounds: bounds, maxBoundsViscosity: 1 }).setView([10.5, 76.3], 7);
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18, attribution: '&copy; OpenStreetMap contributors' }).addTo(map);
  const pins = points.map((p) => {
    const popup = document.createElement('div');
    const name = document.createElement('strong'); name.textContent = p.name;
    popup.append(name, document.createElement('br'), document.createTextNode(`${p.locality}, ${p.district}`));
    return L.marker([p.lat, p.lon]).bindPopup(popup).addTo(map);
  });
  if (pins.length) map.fitBounds(L.featureGroup(pins).getBounds().pad(0.12));
  window.setTimeout(() => map.invalidateSize(), 80);
});
