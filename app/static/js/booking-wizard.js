document.addEventListener('DOMContentLoaded', () => {
  const form = document.querySelector('[data-booking-wizard]');
  if (!form) return;
  const screens = [...form.querySelectorAll('[data-wizard-screen]')];
  const items = [...document.querySelectorAll('[data-step-jump]')];
  const names = ['Location', 'Service', 'When', 'Describe', 'Choose how', 'Providers', 'Confirm'];
  const back = form.querySelector('[data-wizard-back]'), next = form.querySelector('[data-wizard-next]');
  const latInput = form.querySelector('[name="latitude"]'), lonInput = form.querySelector('[name="longitude"]');
  const progress = document.querySelector('[data-wizard-progress]');
  const summary = document.querySelector('[data-order-summary]');
  const whenInput = form.querySelector('[name="when"]');
  let step = 1, map, marker, providersMap;
  const byId = (name) => form.querySelector(`[name="${name}"]`);
  const checked = (name) => form.querySelector(`[name="${name}"]:checked`);
  const locationName = () => document.querySelector('[data-order-location]')?.textContent.trim() || form.dataset.locationLabel || 'Choose a location';
  const getWhen = () => {
    const choice = checked('when_choice');
    if (choice?.value === 'now') return 'As soon as possible';
    const date = whenInput.value;
    const day = choice?.value === 'today' ? 'Today' : choice?.value === 'tomorrow' ? 'Tomorrow' : date ? new Date(`${date}T12:00:00`).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' }) : 'Pick a date';
    const slot = checked('time_slot')?.value;
    return slot ? `${day} · ${slot}` : day;
  };
  const selectedProvider = () => checked('provider_id')?.closest('.nearby-provider-card');
  const formatPrice = (value) => `₹${Math.round(value).toLocaleString('en-IN')}`;
  const setStep = (target) => {
    if (target < 1 || target > 7) return;
    step = target;
    screens.forEach((screen) => { screen.hidden = Number(screen.dataset.wizardScreen) !== step; });
    items.forEach((item) => {
      const n = Number(item.dataset.stepJump);
      item.classList.toggle('is-current', n === step);
      item.classList.toggle('is-complete', n < step);
      item.setAttribute('aria-current', n === step ? 'step' : 'false');
      const circle = item.querySelector('.stepper-circle');
      if (circle) circle.innerHTML = n < step ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 4 4L19 6"/></svg>' : String(n);
      item.disabled = n > step;
    });
    back.disabled = step === 1;
    next.hidden = step === 7;
    document.querySelector('[data-footer-step]').textContent = `Step ${step} of 7`;
    document.querySelector('[data-mobile-step-label]').textContent = `Step ${step} of 7 · ${names[step - 1]}`;
    document.querySelector('[data-order-step]').textContent = `STEP ${step} OF 7`;
    progress.style.width = `${step / 7 * 100}%`;
    document.querySelector('.booking-progress-track').setAttribute('aria-valuenow', String(step));
    if (step === 6 && providersMap) window.setTimeout(() => providersMap.invalidateSize(), 80);
    updateSummary();
    const card = screens[step - 1];
    card.classList.remove('step-enter');
    window.requestAnimationFrame(() => card.classList.add('step-enter'));
  };
  const updateSummary = () => {
    const selectedOptions = [...form.querySelectorAll('[name="service_option"]:checked')];
    const selectedServices = selectedOptions.map((el) => el.value.trim()).filter(Boolean);
    const summaryServiceName = selectedServices.length === 0 ? 'Choose a service'
      : selectedServices.length === 1 ? selectedServices[0]
        : `${selectedServices[0]} + ${selectedServices.length - 1} more`;
    document.querySelector('[data-summary-service]').textContent = summaryServiceName;
    const mobileService = document.querySelector('[data-summary-mobile-service]');
    if (mobileService) mobileService.textContent = summaryServiceName;
    document.querySelector('[data-summary-location-name]').textContent = locationName();
    document.querySelector('[data-summary-when]').textContent = getWhen();
    const description = byId('description').value.trim();
    document.querySelector('[data-summary-description]').textContent = description || 'Add a short description';
    const provider = selectedProvider();
    const providerWrap = document.querySelector('[data-summary-provider-wrap]');
    providerWrap.hidden = !provider;
    if (provider) {
      const img = provider.querySelector('.nearby-provider-photo img');
      const name = provider.querySelector('.nearby-provider-name')?.childNodes[0]?.textContent.trim() || 'Local professional';
      const rating = provider.querySelector('.rating-stars')?.textContent.trim() || 'Verified';
      const mini = document.querySelector('[data-summary-provider]');
      mini.replaceChildren();
      const miniImage = document.createElement('img'); miniImage.src = img?.getAttribute('src') || ''; miniImage.alt = '';
      const miniText = document.createElement('span'), miniName = document.createElement('strong'), miniRating = document.createElement('small');
      miniName.textContent = name; miniRating.textContent = rating; miniText.append(miniName, miniRating); mini.append(miniImage, miniText);
      const min = Number(provider.dataset.priceMin), max = Number(provider.dataset.priceMax);
    }
    const price = document.querySelector('[data-summary-price]');
    if (selectedOptions.length) {
      const amounts = selectedOptions.map((option) => option.dataset.servicePrice.trim() === '' ? NaN : Number(option.dataset.servicePrice));
      price.textContent = amounts.every(Number.isFinite) ? formatPrice(amounts.reduce((total, amount) => total + amount, 0)) : 'Quote on request';
    } else if (provider) {
      const min = Number(provider.dataset.priceMin), max = Number(provider.dataset.priceMax);
      price.textContent = min ? `${formatPrice(min)}${max > min ? ` – ${formatPrice(max)}` : ''}` : 'Quote on request';
    } else {
      const min = Number(form.dataset.estimateMin), max = Number(form.dataset.estimateMax);
      price.textContent = Number.isFinite(min) && form.dataset.estimateMin !== ''
        ? `${formatPrice(min)}${Number.isFinite(max) && max > min ? ` – ${formatPrice(max)}` : ''}`
        : 'Quote on request';
    }
    const mobileCount = document.querySelector('[data-summary-mobile-count]');
    const mobileTotal = document.querySelector('[data-summary-mobile-total]');
    if (mobileCount && mobileTotal) {
      mobileCount.textContent = `${selectedOptions.length} service${selectedOptions.length === 1 ? '' : 's'}`;
      const startingPrice = price.textContent.match(/^₹[\d,]+/);
      mobileTotal.textContent = startingPrice ? `from ${startingPrice[0]}` : price.textContent;
    }
    const dateChoice = checked('when_choice')?.value;
    document.querySelector('[data-custom-date]').hidden = dateChoice !== 'pick';
    const selectedMode = checked('assign_mode')?.value;
    document.querySelectorAll('.assignment-card').forEach((card) => card.classList.toggle('is-selected', card.querySelector('input').value === selectedMode));
    document.querySelectorAll('.when-card').forEach((card) => card.classList.toggle('is-selected', card.querySelector('input').checked));
    if (step === 7) renderConfirmation(provider);
  };
  const renderConfirmation = (provider) => {
    const target = document.querySelector('[data-confirm-link]');
    target.replaceChildren();
    const details = [locationName(), getWhen(), byId('description').value.trim() || 'No extra job details', provider?.querySelector('.nearby-provider-name')?.childNodes[0]?.textContent.trim() || 'No provider chosen'];
    document.querySelector('[data-confirm-summary]').textContent = details.join(' · ');
    if (!provider) { target.textContent = 'Choose a provider in the previous step to continue.'; return; }
    const link = document.createElement('a');
    link.className = 'button button-large';
    link.textContent = 'Confirm booking';
    const dateChoice = checked('when_choice')?.value;
    const localDate = (offset) => { const value = new Date(); value.setDate(value.getDate() + offset); return `${value.getFullYear()}-${String(value.getMonth()+1).padStart(2,'0')}-${String(value.getDate()).padStart(2,'0')}`; };
    const date = dateChoice === 'today' ? localDate(0) : dateChoice === 'tomorrow' ? localDate(1) : whenInput.value;
    const params = new URLSearchParams({ latitude: latInput.value, longitude: lonInput.value, when: date,
      time_window: checked('time_slot')?.value || '', description: byId('description').value,
      assign_mode: checked('assign_mode')?.value || 'auto' });
    link.href = `/providers/${provider.querySelector('[name="provider_id"]').value}/book?${params}`;
    target.append(link);
  };
  const setLocation = (lat, lon, label) => {
    latInput.value = Number(lat).toFixed(7); lonInput.value = Number(lon).toFixed(7);
    if (marker && map) { marker.setLatLng([lat, lon]); map.setView([lat, lon], 13); }
    if (label) document.querySelector('[data-order-location]').textContent = label;
    updateSummary();
  };
  const mapEl = form.querySelector('[data-wizard-map]');
  if (mapEl && window.L) {
    const lat = Number(latInput.value) || Number(mapEl.dataset.lat), lon = Number(lonInput.value) || Number(mapEl.dataset.lon);
    map = L.map(mapEl, { scrollWheelZoom: false, minZoom: 7, maxBounds: L.latLngBounds([8.1, 74.8], [12.9, 77.5]), maxBoundsViscosity: 1 }).setView([lat, lon], 11);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18, attribution: '&copy; OpenStreetMap contributors' }).addTo(map);
    marker = L.marker([lat, lon], { draggable: true }).addTo(map);
    marker.on('dragend', () => { const p = marker.getLatLng(); setLocation(p.lat, p.lng, 'Pinned location'); });
    map.on('click', (event) => { marker.setLatLng(event.latlng); setLocation(event.latlng.lat, event.latlng.lng, 'Pinned location'); });
    window.setTimeout(() => map.invalidateSize(), 100);
  }
  const providersMapEl = form.querySelector('[data-providers-map]');
  if (providersMapEl && window.L) {
    providersMap = L.map(providersMapEl, { scrollWheelZoom: false }).setView([Number(latInput.value) || 10.5, Number(lonInput.value) || 76.3], 10);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18, attribution: '&copy; OpenStreetMap contributors' }).addTo(providersMap);
    form.querySelectorAll('.nearby-provider-card').forEach((card) => { const lat = Number(card.dataset.lat), lon = Number(card.dataset.lon); if (card.dataset.lat && Number.isFinite(lat) && Number.isFinite(lon)) L.marker([lat, lon]).bindPopup(document.createTextNode(card.querySelector('.nearby-provider-name').textContent)).addTo(providersMap); });
  }
  document.querySelectorAll('[data-step-jump]').forEach((item) => item.addEventListener('click', () => { const target = Number(item.dataset.stepJump); if (target < step) setStep(target); }));
  back.addEventListener('click', () => setStep(step - 1));
  next.addEventListener('click', () => {
    if (step === 1) {
      const url = new URL(window.location.href);
      const radius = checked('radius')?.value || '5';
      if (latInput.value && lonInput.value) { url.searchParams.set('latitude', latInput.value); url.searchParams.set('longitude', lonInput.value); }
      url.searchParams.set('radius', radius);
      if (url.search !== window.location.search) { window.location.assign(url); return; }
    }
    if (step === 3 && checked('when_choice')?.value === 'pick' && !whenInput.value) { whenInput.reportValidity(); return; }
    setStep(step + 1);
  });
  form.querySelectorAll('.nearby-provider-card').forEach((card) => card.addEventListener('click', () => { card.querySelector('input').checked = true; updateSummary(); }));
  form.querySelectorAll('input,textarea,select').forEach((input) => input.addEventListener('change', updateSummary));
  form.querySelectorAll('input[name="assign_mode"]').forEach((input) => input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      input.checked = true;
      input.dispatchEvent(new Event('change', { bubbles: true }));
    }
  }));
  form.querySelectorAll('[data-example-prompt]').forEach((button) => button.addEventListener('click', () => { const field = byId('description'); field.value = field.value ? `${field.value}${field.value.endsWith('.') ? ' ' : '. '}${button.dataset.examplePrompt}` : button.dataset.examplePrompt; field.focus(); updateSummary(); }));
  const photoInput = form.querySelector('[data-job-photo]'), preview = document.querySelector('[data-job-photo-preview]');
  photoInput?.addEventListener('change', () => {
    preview.replaceChildren();
    const file = photoInput.files?.[0];
    if (!file) { preview.hidden = true; return; }
    const image = document.createElement('img'); image.alt = 'Selected job photo preview'; image.src = URL.createObjectURL(file);
    const name = document.createElement('span'); name.textContent = file.name;
    preview.append(image, name); preview.hidden = false;
  });
  document.querySelectorAll('[data-provider-view]').forEach((button) => button.addEventListener('click', () => {
    const showMap = button.dataset.providerView === 'map';
    document.querySelectorAll('[data-provider-view]').forEach((item) => item.classList.toggle('is-active', item === button));
    providersMapEl.hidden = !showMap; document.querySelector('[data-provider-list]').hidden = showMap;
    if (showMap && providersMap) window.setTimeout(() => providersMap.invalidateSize(), 70);
  }));
  const addressButton = document.querySelector('[data-wizard-address-search]');
  addressButton?.addEventListener('click', async () => {
    const input = document.querySelector('[data-wizard-address]'), results = document.querySelector('[data-wizard-address-results]');
    if (!input.value.trim()) { input.focus(); return; }
    addressButton.disabled = true; addressButton.textContent = 'Searching…'; results.replaceChildren();
    try {
      const response = await fetch(`/api/location/search?q=${encodeURIComponent(input.value.trim())}`, { headers: { Accept: 'application/json' } });
      const data = await response.json();
      (data.results || []).filter((row) => Number(row.lat) >= 8.1 && Number(row.lat) <= 12.9 && Number(row.lon) >= 74.8 && Number(row.lon) <= 77.5).forEach((row) => {
        const button = document.createElement('button'); button.type = 'button'; button.className = 'address-result-option'; button.textContent = row.display_name;
        button.addEventListener('click', () => { setLocation(row.lat, row.lon, row.display_name.split(',').slice(0, 2).join(' · ')); results.replaceChildren(); input.value = row.display_name; }); results.append(button);
      });
      if (!results.children.length) results.textContent = 'No Kerala locations found. Move the pin on the map instead.';
    } catch (_) { results.textContent = 'Address search is unavailable. Move the pin on the map instead.'; }
    finally { addressButton.disabled = false; addressButton.textContent = 'Search'; }
  });
  document.addEventListener('localmate:location', (event) => {
    const p = event.detail;
    if (p) setLocation(p.lat, p.lon, p.label?.replace(/^Near you:?\s*/, '') || 'Near you');
  });
  document.addEventListener('localmate:location-label', (event) => {
    if (event.detail?.label) document.querySelector('[data-order-location]').textContent = event.detail.label.replace(/^Near you:?\s*/, '');
    updateSummary();
  });
  const small = window.matchMedia('(max-width: 760px)');
  const syncSummary = () => { summary.open = !small.matches; };
  syncSummary(); small.addEventListener?.('change', syncSummary);
  summary.addEventListener('toggle', () => summary.classList.toggle('is-expanded', summary.open));
  updateSummary();
});
