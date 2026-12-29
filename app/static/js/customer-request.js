document.addEventListener('DOMContentLoaded', () => {
  const root = document.querySelector('[data-request-status]');
  if (!root) return;
  const list = document.querySelector('[data-offer-list]');
  const mapElement = document.querySelector('[data-request-offers-map]');
  const token = document.querySelector('meta[name="csrf-token"]')?.content || '';
  let map = null;
  let markerLayer = null;
  let expiry = null;
  const requestId = root.dataset.requestId;
  const action = async (url) => {
    const response = await fetch(url, { method: 'POST', headers: { 'X-CSRFToken': token } });
    const data = await response.json();
    if (!response.ok) window.alert(data.message || 'That offer is no longer available.');
    await refresh();
  };
  const createOffer = (offer) => {
    const card = document.createElement('article'); card.className = 'offer-card';
    const avatar = document.createElement('div'); avatar.className = 'offer-avatar';
    if (offer.photo) { const image = document.createElement('img'); image.src = offer.photo; image.alt = ''; image.width = 58; image.height = 58; image.loading = 'lazy'; avatar.append(image); }
    else avatar.textContent = offer.name.slice(0, 1).toUpperCase();
    const body = document.createElement('div'); body.className = 'offer-body';
    const heading = document.createElement('div'); heading.className = 'offer-heading';
    const name = document.createElement('h3'); name.textContent = offer.name;
    const verified = document.createElement('span'); verified.className = 'verified-label'; verified.textContent = offer.verified ? 'Verified' : 'Unverified';
    heading.append(name, verified); body.append(heading);
    const details = document.createElement('p'); details.className = 'offer-meta';
    details.textContent = `${offer.rating === null ? 'New provider' : `★ ${offer.rating} (${offer.review_count} reviews)`} · ${offer.jobs_completed} completed jobs · ${offer.distance_km} km away`;
    body.append(details);
    const quote = document.createElement('p'); quote.className = 'offer-quote';
    quote.textContent = `${offer.quote === null ? 'Quote on discussion' : `Quote ₹${Math.round(offer.quote).toLocaleString('en-IN')}`} · ${offer.arrival_minutes === null ? 'Arrival time to confirm' : `Arrives in ${offer.arrival_minutes} min`}`;
    body.append(quote);
    const actions = document.createElement('div'); actions.className = 'offer-actions';
    const profile = document.createElement('a'); profile.className = 'button button-outline button-small'; profile.href = offer.profile_url; profile.textContent = 'View profile and reviews'; actions.append(profile);
    if (offer.status === 'accepted') {
      const choose = document.createElement('button'); choose.className = 'button button-small'; choose.textContent = 'Choose this provider'; choose.addEventListener('click', () => action(offer.choose_url)); actions.append(choose);
      const reject = document.createElement('button'); reject.className = 'button button-outline button-small'; reject.textContent = 'Reject offer';
      reject.addEventListener('click', () => action(`/customer/offers/${offer.id}/reject`)); actions.append(reject);
    } else {
      const state = document.createElement('span'); state.className = 'status status-pending'; state.textContent = offer.status === 'chosen' ? 'Chosen' : 'Offer unavailable'; actions.append(state);
    }
    body.append(actions); card.append(avatar, body); return card;
  };
  const renderMap = (offers) => {
    if (!mapElement || !window.L) return;
    if (!map) {
      const keralaBounds = window.L.latLngBounds([8.1, 74.8], [12.9, 77.5]);
      map = window.L.map(mapElement, { scrollWheelZoom: false, minZoom: 7, maxBounds: keralaBounds, maxBoundsViscosity: 1.0 }).setView([
        Number(mapElement.dataset.centerLat) || 10.5, Number(mapElement.dataset.centerLon) || 76.3], 7);
      window.L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 18, attribution: '&copy; OpenStreetMap contributors',
      }).addTo(map);
      markerLayer = window.L.layerGroup().addTo(map);
    }
    markerLayer.clearLayers();
    const bounds = [];
    offers.forEach((offer) => {
      if (!Number.isFinite(offer.latitude) || !Number.isFinite(offer.longitude)) return;
      const marker = window.L.circleMarker([offer.latitude, offer.longitude], { radius: 8,
        color: '#176b45', fillColor: '#2f9a62', fillOpacity: .9, weight: 2 }).addTo(markerLayer);
      const popup = document.createElement('div'); const title = document.createElement('strong'); title.textContent = offer.name;
      const line = document.createElement('p'); line.textContent = `${offer.distance_km} km away · ${offer.rating === null ? 'New provider' : `★ ${offer.rating}`}`;
      const link = document.createElement('a'); link.href = offer.profile_url; link.textContent = 'View profile'; popup.append(title, line, link);
      marker.bindPopup(popup); bounds.push([offer.latitude, offer.longitude]);
    });
    if (bounds.length) map.fitBounds(bounds, { padding: [26, 26], maxZoom: 14 });
  };
  const refresh = async () => {
    try {
      const response = await fetch(root.dataset.statusUrl, { headers: { Accept: 'application/json' } });
      if (!response.ok) throw new Error();
      const data = await response.json(); expiry = new Date(data.expires_at);
      const status = root.querySelector('strong');
      if (status) status.textContent = data.status === 'open' ? `Finding nearby online providers within ${data.radius_km} km` :
        (data.status === 'confirmed' ? 'Booking confirmed' : `Request ${data.status}`);
      if (list) {
        list.replaceChildren();
        const visible = data.offers.filter((offer) => ['accepted', 'chosen'].includes(offer.status));
        if (!visible.length) { const empty = document.createElement('p'); empty.className = 'muted'; empty.textContent = 'No offers yet. We will expand the search radius after one minute if no provider responds.'; list.append(empty); }
        else visible.forEach((offer) => list.append(createOffer(offer)));
        renderMap(visible);
      }
    } catch (_) { const status = root.querySelector('strong'); if (status) status.textContent = 'Could not refresh offers. Trying again…'; }
  };
  const tick = () => {
    const output = root.querySelector('[data-request-countdown]');
    if (!output || !expiry) return;
    const seconds = Math.max(0, Math.floor((expiry.getTime() - Date.now()) / 1000));
    output.textContent = seconds ? `Request closes in ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}.` : 'Request expired.';
  };
  refresh(); tick(); window.setInterval(refresh, 5000); window.setInterval(tick, 1000);
});
