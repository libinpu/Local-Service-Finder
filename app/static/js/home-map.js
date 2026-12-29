document.addEventListener('DOMContentLoaded', () => {
  const element = document.querySelector('[data-home-live-map]');
  if (!element || !window.L) return;
  const offline = document.querySelector('[data-home-show-offline]');
  const storedLoc = (() => {
    try { return JSON.parse(localStorage.getItem('localmate-location') || 'null'); } catch (_) { return null; }
  })();
  const pointInput = document.querySelector('.hero-inner input[name="latitude"]');
  const longitudeInput = document.querySelector('.hero-inner input[name="longitude"]');
  let customerLat = Number(pointInput?.value || storedLoc?.lat);
  let customerLon = Number(longitudeInput?.value || storedLoc?.lon);
  const KERALA_BOUNDS = window.L.latLngBounds([8.1, 74.8], [12.9, 77.5]);
  const inKerala = (lat, lon) => Number.isFinite(lat) && Number.isFinite(lon) && lat >= 8.1 && lat <= 12.9 && lon >= 74.8 && lon <= 77.5;
  const hasCustomer = inKerala(customerLat, customerLon);
  const defaultLat = Number(element.dataset.centerLat) || 10.5;
  const defaultLon = Number(element.dataset.centerLon) || 76.3;
  const map = window.L.map(element, {
    scrollWheelZoom: false,
    minZoom: 7,
    maxBounds: KERALA_BOUNDS,
    maxBoundsViscosity: 1.0,
  }).setView(
    hasCustomer ? [customerLat, customerLon] : [defaultLat, defaultLon],
    hasCustomer ? 12 : 7
  );
  window.L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 18, attribution: '&copy; OpenStreetMap contributors',
  }).addTo(map);
  const layer = window.L.layerGroup().addTo(map);
  const userLayer = window.L.layerGroup().addTo(map);
  const markers = [...document.querySelectorAll('[data-home-map-provider]')].map((node) => ({
    name: node.dataset.name, category: node.dataset.category, lat: Number(node.dataset.lat), lon: Number(node.dataset.lon),
    online: node.dataset.online === 'true', rating: node.dataset.rating, reviews: node.dataset.reviews,
    photo: node.dataset.photo, profile: node.dataset.profile,
  })).filter((point) => Number.isFinite(point.lat) && Number.isFinite(point.lon));
  const drawUserPin = () => {
    userLayer.clearLayers();
    if (Number.isFinite(customerLat) && Number.isFinite(customerLon) && (customerLat !== 0 || customerLon !== 0)) {
      window.L.circleMarker([customerLat, customerLon], {
        radius: 8, color: '#075b56', fillColor: '#d45a2c', fillOpacity: 0.95, weight: 2,
      }).bindPopup('<strong>Your location</strong>').addTo(userLayer);
    }
  };
  const render = () => {
    layer.clearLayers();
    drawUserPin();
    const visible = markers.filter((point) => point.online || offline?.checked);
    const groups = new Map();
    visible.forEach((point) => {
      const key = `${Math.floor(point.lat * 500)},${Math.floor(point.lon * 500)}`;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(point);
    });
    const bounds = [];
    groups.forEach((group) => {
      const lat = group.reduce((sum, point) => sum + point.lat, 0) / group.length;
      const lon = group.reduce((sum, point) => sum + point.lon, 0) / group.length;
      const onlineCount = group.filter((point) => point.online).length;
      const icon = window.L.divIcon({ className: `provider-cluster ${onlineCount ? 'cluster-online' : 'cluster-offline'}`,
        html: String(group.length), iconSize: [34, 34], iconAnchor: [17, 17] });
      const marker = window.L.marker([lat, lon], { icon }).addTo(layer);
      const popup = document.createElement('div'); popup.className = 'map-provider-popup';
      group.forEach((point) => {
        const card = document.createElement('article'); card.className = 'map-provider-mini';
        if (point.photo) { const img = document.createElement('img'); img.src = point.photo; img.alt = ''; img.width = 48; img.height = 48; card.append(img); }
        const body = document.createElement('div'); const name = document.createElement('strong'); name.textContent = point.name;
        const line = document.createElement('small'); line.textContent = `${point.category} · ${point.online ? 'Online' : 'Offline'}${point.rating ? ` · ★ ${point.rating} (${point.reviews})` : ' · New provider'}`;
        const distance = document.createElement('small');
        if (Number.isFinite(customerLat) && Number.isFinite(customerLon) && (customerLat !== 0 || customerLon !== 0)) {
          const km = window.L.latLng(customerLat, customerLon).distanceTo([point.lat, point.lon]) / 1000;
          distance.textContent = `${km.toFixed(1)} km away`;
        }
        const link = document.createElement('a'); link.href = point.profile; link.textContent = 'View profile';
        body.append(name, line, distance, link); card.append(body); popup.append(card);
      });
      marker.bindPopup(popup); bounds.push([lat, lon]);
    });
    if (bounds.length > 1 && !(Number.isFinite(customerLat) && Number.isFinite(customerLon) && (customerLat !== 0 || customerLon !== 0))) {
      map.fitBounds(bounds, { padding: [25, 25], maxZoom: 12 });
    }
  };
  const invalidate = () => map.invalidateSize();
  document.addEventListener('localmate:location', (event) => {
    const point = event.detail;
    if (!point || !Number.isFinite(point.lat) || !Number.isFinite(point.lon)) return;
    customerLat = point.lat;
    customerLon = point.lon;
    if (inKerala(customerLat, customerLon)) {
      map.setView([customerLat, customerLon], 12);
    } else {
      map.setView([defaultLat, defaultLon], 7);
    }
    render();
    window.setTimeout(invalidate, 60);
  });
  offline?.addEventListener('change', render);
  render();
  window.setTimeout(invalidate, 50);
  window.setTimeout(invalidate, 300);
  window.addEventListener('resize', invalidate);
  window.addEventListener('load', invalidate);
  document.fonts?.ready?.then(invalidate);
});
