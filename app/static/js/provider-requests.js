document.addEventListener('DOMContentLoaded', () => {
  const root = document.querySelector('[data-provider-request-list]');
  if (!root) return;
  const token = document.querySelector('meta[name="csrf-token"]')?.content || '';
  const seen = new Set();
  const requestButton = document.querySelector('[data-browser-notifications]');
  requestButton?.addEventListener('click', async () => {
    if (!('Notification' in window)) { requestButton.textContent = 'Browser notifications unavailable'; return; }
    await Notification.requestPermission();
    requestButton.textContent = Notification.permission === 'granted' ? 'Browser notifications enabled' : 'Browser notifications blocked';
  });
  const sound = () => {
    try {
      const context = new AudioContext(); const oscillator = context.createOscillator(); const gain = context.createGain();
      oscillator.frequency.value = 780; gain.gain.value = .06; oscillator.connect(gain); gain.connect(context.destination);
      oscillator.start(); oscillator.stop(context.currentTime + .16); oscillator.onended = () => context.close();
    } catch (_) { /* Audio is optional if the browser blocks it. */ }
  };
  const sendAction = async (url, values = {}) => {
    const response = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'X-CSRFToken': token }, body: new URLSearchParams(values) });
    const data = await response.json();
    if (!response.ok) window.alert(data.message || 'This request is no longer available.');
    await refresh();
  };
  const makeCard = (item) => {
    const card = document.createElement('article'); card.className = 'provider-request-card'; card.dataset.offerId = item.id;
    const heading = document.createElement('div'); heading.className = 'request-card-heading';
    const title = document.createElement('h2'); title.textContent = item.category;
    const distance = document.createElement('span'); distance.className = 'availability-badge'; distance.textContent = `${item.distance_km} km away`;
    heading.append(title, distance); card.append(heading);
    const area = document.createElement('p'); area.className = 'provider-location'; area.textContent = item.locality; card.append(area);
    const description = document.createElement('p'); description.textContent = item.description; card.append(description);
    if (item.photo) { const image = document.createElement('img'); image.className = 'request-photo'; image.src = item.photo; image.alt = 'Customer shared a service photo'; image.width = 320; image.height = 220; image.loading = 'lazy'; card.append(image); }
    const budget = document.createElement('p'); budget.className = 'field-hint'; budget.textContent = item.budget === null ? 'Customer budget not set' : `Customer budget: ₹${Math.round(item.budget).toLocaleString('en-IN')}`; card.append(budget);
    const form = document.createElement('div'); form.className = 'provider-offer-form';
    const quoteLabel = document.createElement('label'); quoteLabel.textContent = 'Your quote (₹, optional)'; const quote = document.createElement('input'); quote.className = 'input'; quote.type = 'number'; quote.min = '0'; quote.step = '50'; quoteLabel.append(quote);
    const etaLabel = document.createElement('label'); etaLabel.textContent = 'Arrival in (minutes, optional)'; const eta = document.createElement('input'); eta.className = 'input'; eta.type = 'number'; eta.min = '1'; eta.max = '1440'; etaLabel.append(eta);
    const actions = document.createElement('div'); actions.className = 'booking-actions';
    const accept = document.createElement('button'); accept.className = 'button'; accept.textContent = 'Send offer'; accept.addEventListener('click', () => sendAction(item.accept_url, { quote: quote.value, arrival_minutes: eta.value }));
    const decline = document.createElement('button'); decline.className = 'button button-outline'; decline.textContent = 'Decline'; decline.addEventListener('click', () => sendAction(item.decline_url));
    const countdown = document.createElement('span'); countdown.className = 'field-hint'; countdown.dataset.deadline = item.response_deadline;
    actions.append(accept, decline, countdown); form.append(quoteLabel, etaLabel, actions); card.append(form); return card;
  };
  const refresh = async () => {
    try {
      const response = await fetch(root.dataset.pollUrl, { headers: { Accept: 'application/json' } });
      if (!response.ok) throw new Error();
      const data = await response.json();
      const next = new Set(data.requests.map((item) => item.id));
      data.requests.filter((item) => !seen.has(item.id)).forEach((item) => {
        sound(); if (window.Notification?.permission === 'granted') new Notification(`New ${item.category} request`, { body: `${item.locality} · ${item.distance_km} km away` });
      });
      next.forEach((id) => seen.add(id));
      if (!data.online) { root.replaceChildren(); const offline = document.createElement('p'); offline.className = 'empty-state'; offline.textContent = 'You are offline or your location heartbeat has expired. Go online from your provider dashboard.'; root.append(offline); return; }
      if (!data.requests.length) { root.replaceChildren(); const empty = document.createElement('p'); empty.className = 'empty-state'; empty.textContent = 'No open requests nearby right now.'; root.append(empty); return; }
      const current = new Map([...root.querySelectorAll('[data-offer-id]')].map((card) => [Number(card.dataset.offerId), card]));
      data.requests.forEach((item) => {
        const existing = current.get(item.id);
        if (existing) current.delete(item.id); else root.append(makeCard(item));
      });
      current.forEach((card) => card.remove());
    } catch (_) { root.dataset.error = 'true'; }
  };
  refresh(); window.setInterval(refresh, 5000);
  window.setInterval(() => root.querySelectorAll('[data-deadline]').forEach((element) => {
    const remaining = Math.max(0, Math.floor((new Date(element.dataset.deadline) - Date.now()) / 1000));
    element.textContent = remaining ? `Respond within ${remaining}s` : 'Response window ended';
  }), 1000);
});
