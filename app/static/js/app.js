document.addEventListener('DOMContentLoaded', () => {
  const profileMenus = [...document.querySelectorAll('.profile-menu')];
  document.querySelectorAll('.table-wrap table').forEach((table) => {
    const labels = [...table.querySelectorAll('thead th')].map((heading) => heading.textContent.trim());
    table.querySelectorAll('tbody tr').forEach((row) => [...row.children].forEach((cell, index) => {
      if (cell.tagName === 'TD' && row.children.length === labels.length) cell.dataset.label = labels[index];
    }));
  });
  document.querySelectorAll('[data-otp-group]').forEach((group) => {
    const inputs = [...group.querySelectorAll('.otp-digit')];
    const hidden = group.parentElement.querySelector('input[type="hidden"]');
    const sync = () => { if (hidden) hidden.value = inputs.map((input) => input.value).join(''); };
    const form = group.closest('form');
    const verifyButton = form?.querySelector('[data-otp-submit]');
    let submitted = false;
    const submitIfComplete = () => {
      if (!submitted && inputs.length === 6 && inputs.every((input) => /^\d$/.test(input.value))) {
        submitted = true;
        if (form && verifyButton) form.requestSubmit(verifyButton);
      }
    };
    sync();
    inputs.forEach((input, index) => {
      input.addEventListener('input', () => {
        const digits = input.value.replace(/\D/g, '');
        if (digits.length > 1) {
          const chunk = digits.slice(0, inputs.length - index).split('');
          chunk.forEach((digit, offset) => { inputs[index + offset].value = digit; });
          input.value = chunk[0] || '';
        } else input.value = digits.slice(-1);
        sync();
        submitIfComplete();
        if (!submitted && input.value && index < inputs.length - 1) inputs[index + 1].focus();
      });
      input.addEventListener('keydown', (event) => {
        if (/^\d$/.test(event.key) && !event.ctrlKey && !event.metaKey && !event.altKey) {
          event.preventDefault();
          input.value = event.key;
          input.dispatchEvent(new Event('input', { bubbles: true }));
          return;
        }
        if (event.key === 'Backspace' && !input.value && index > 0) inputs[index - 1].focus();
        if (event.key === 'ArrowLeft' && index > 0) inputs[index - 1].focus();
        if (event.key === 'ArrowRight' && index < inputs.length - 1) inputs[index + 1].focus();
      });
      input.addEventListener('paste', (event) => {
        const digits = event.clipboardData?.getData('text').replace(/\D/g, '').slice(0, inputs.length);
        if (!digits) return;
        event.preventDefault();
        digits.split('').forEach((digit, offset) => { if (inputs[offset]) inputs[offset].value = digit; });
        sync();
        submitIfComplete();
        inputs[Math.min(digits.length, inputs.length) - 1]?.focus();
      });
    });
    group.dataset.otpHandlersAttached = 'true';
    if (group.dataset.devAutosubmit === 'true') submitIfComplete();
  });
  document.querySelectorAll('[data-password-toggle]').forEach((button) => {
    const input = button.parentElement.querySelector('input');
    button.addEventListener('click', () => {
      if (!input) return;
      const showing = input.type === 'password';
      input.type = showing ? 'text' : 'password';
      button.textContent = showing ? 'Hide' : 'Show';
      button.setAttribute('aria-label', `${showing ? 'Hide' : 'Show'} password`);
    });
  });
  document.querySelectorAll('[data-district-select]').forEach((districtSelect) => {
    const localitySelect = districtSelect.form?.querySelector('[data-locality-select]');
    if (!localitySelect) return;
    const update = () => {
      const district = districtSelect.value;
      let selectedVisible = false;
      [...localitySelect.options].forEach((option) => {
        const visible = !option.dataset.district || !district || option.dataset.district === district;
        option.hidden = !visible; option.disabled = !visible;
        if (option.selected && visible) selectedVisible = true;
      });
      if (!selectedVisible) localitySelect.value = '';
    };
    districtSelect.addEventListener('change', update);
    update();
  });
  document.querySelectorAll('[data-search-map-toggle]').forEach((button) => {
    const mapElement = document.querySelector('[data-search-map]');
    const results = document.querySelector('.marketplace-results');
    const pagination = document.querySelector('.pagination');
    const offlineToggle = document.querySelector('[data-show-offline]');
    let map;
    let markerLayer;
    let points = [];
    const drawMarkers = () => {
      if (!markerLayer) return;
      markerLayer.clearLayers();
      const visible = points.filter((point) => point.online || offlineToggle?.checked);
      const bounds = [];
      const groups = new Map();
      visible.forEach((point) => {
        const cell = `${Math.floor(point.lat * 500)},${Math.floor(point.lon * 500)}`;
        if (!groups.has(cell)) groups.set(cell, []);
        groups.get(cell).push(point);
      });
      groups.forEach((group) => {
        const lat = group.reduce((sum, point) => sum + point.lat, 0) / group.length;
        const lon = group.reduce((sum, point) => sum + point.lon, 0) / group.length;
        const onlineGroup = group.some((point) => point.online);
        const marker = window.L.circleMarker([lat, lon], { radius: Math.min(14, 7 + group.length),
          color: onlineGroup ? '#176b45' : '#737a75', fillColor: onlineGroup ? '#2f9a62' : '#9da39e', fillOpacity: .9, weight: 2 }).addTo(markerLayer);
        const popup = document.createElement('div');
        group.forEach((point) => {
        const card = point.card;
        const detail = document.createElement('article'); detail.className = 'map-provider-mini';
        const title = document.createElement('strong'); title.textContent = point.name; detail.append(title);
        const state = document.createElement('small'); state.textContent = point.online ? 'Online now' : 'Offline'; detail.append(state);
        if (card) {
          const rating = card.querySelector('.marketplace-rating')?.textContent.trim();
          const distance = card.querySelector('.distance-label')?.textContent.trim();
          if (rating) { const ratingLine = document.createElement('small'); ratingLine.textContent = rating; detail.append(ratingLine); }
          if (distance) { const distanceLine = document.createElement('small'); distanceLine.textContent = distance; detail.append(distanceLine); }
          const link = card.querySelector('h2 a')?.cloneNode(true);
          if (link) { link.textContent = 'View profile'; detail.append(link); }
        }
        popup.append(detail);
        });
        marker.bindPopup(popup); bounds.push([lat, lon]);
      });
      if (bounds.length > 1) map.fitBounds(bounds, { padding: [24, 24] });
    };
    offlineToggle?.addEventListener('change', drawMarkers);
    button.addEventListener('click', () => {
      const showing = button.getAttribute('aria-pressed') !== 'true';
      button.setAttribute('aria-pressed', String(showing));
      button.textContent = showing ? 'Show list' : 'Show map';
      if (results) results.hidden = showing;
      if (pagination) pagination.hidden = showing;
      if (!mapElement) return;
      mapElement.hidden = !showing;
      if (!showing) return;
      if (!window.L) { mapElement.textContent = 'Map tiles are unavailable. Use the provider list to browse results.'; return; }
      if (!map) {
        points = [...document.querySelectorAll('[data-provider-result]')].map((card) => ({
          lat: Number(card.dataset.mapLat), lon: Number(card.dataset.mapLon), name: card.dataset.providerName,
          online: card.dataset.online === 'true', card,
        })).filter((point) => Number.isFinite(point.lat) && Number.isFinite(point.lon));
        const keralaBounds = window.L.latLngBounds([8.1, 74.8], [12.9, 77.5]);
        const storedLoc = (() => { try { return JSON.parse(localStorage.getItem('localmate-location') || 'null'); } catch (_) { return null; } })();
        const userLat = Number(document.querySelector('input[name="latitude"]')?.value || storedLoc?.lat);
        const userLon = Number(document.querySelector('input[name="longitude"]')?.value || storedLoc?.lon);
        const inKerala = Number.isFinite(userLat) && Number.isFinite(userLon) && userLat >= 8.1 && userLat <= 12.9 && userLon >= 74.8 && userLon <= 77.5;
        const center = inKerala ? { lat: userLat, lon: userLon } : { lat: 10.5, lon: 76.3 };
        map = window.L.map(mapElement, { scrollWheelZoom: false, minZoom: 7, maxBounds: keralaBounds, maxBoundsViscosity: 1.0 }).setView([center.lat, center.lon], inKerala ? 12 : 7);
        window.L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
          maxZoom: 18, attribution: '&copy; OpenStreetMap contributors',
        }).addTo(map);
        markerLayer = window.L.layerGroup().addTo(map);
        drawMarkers();
        const refreshMapSize = () => map.invalidateSize();
        window.addEventListener('resize', refreshMapSize);
        window.addEventListener('load', refreshMapSize);
        document.fonts?.ready?.then(refreshMapSize);
      }
      window.setTimeout(() => map.invalidateSize(), 60);
      window.setTimeout(() => map.invalidateSize(), 260);
    });
  });
  profileMenus.forEach((menu) => {
    const summary = menu.querySelector('summary');
    summary?.addEventListener('click', (event) => {
      event.preventDefault();
      const opening = !menu.open;
      profileMenus.forEach((other) => { other.open = false; });
      menu.open = opening;
    });
    menu.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') { menu.open = false; summary?.focus(); }
      if (event.key === 'ArrowDown' && menu.open) {
        event.preventDefault();
        menu.querySelector('.profile-menu-panel a, .profile-menu-panel button')?.focus();
      }
    });
    menu.querySelector('.profile-menu-panel')?.addEventListener('keydown', (event) => {
      if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
      const items = [...menu.querySelectorAll('.profile-menu-panel a, .profile-menu-panel button')];
      const index = items.indexOf(document.activeElement);
      if (index >= 0) {
        event.preventDefault();
        items[(index + (event.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length]?.focus();
      }
    });
  });
  document.addEventListener('click', (event) => profileMenus.forEach((menu) => {
    if (!menu.contains(event.target)) menu.open = false;
  }));
  if ('serviceWorker' in navigator && location.protocol.startsWith('http')) {
    const hadController = Boolean(navigator.serviceWorker.controller);
    if (hadController) {
      let refreshing = false;
      navigator.serviceWorker.addEventListener('controllerchange', () => {
        if (refreshing) return;
        refreshing = true;
        location.reload();
      });
    }
    navigator.serviceWorker.register('/service-worker.js', { updateViaCache: 'none' })
      .then((registration) => registration.update())
      .catch(() => {});
  }
  const toggle = document.querySelector('.menu-toggle');
  const nav = document.querySelector('#primary-nav');
  if (toggle && nav) {
    toggle.addEventListener('click', () => {
      const expanded = toggle.getAttribute('aria-expanded') === 'true';
      toggle.setAttribute('aria-expanded', String(!expanded));
      toggle.setAttribute('aria-label', expanded ? 'Open menu' : 'Close menu');
      nav.classList.toggle('open', !expanded);
    });
    nav.addEventListener('click', (event) => {
      if (event.target.closest('a')) {
        nav.classList.remove('open');
        toggle.setAttribute('aria-expanded', 'false');
        toggle.setAttribute('aria-label', 'Open menu');
      }
    });
  }
  document.querySelectorAll('.toast-close').forEach((button) => {
    button.addEventListener('click', () => button.closest('.toast')?.remove());
  });
  document.querySelectorAll('.toast').forEach((toast) => {
    window.setTimeout(() => toast.remove(), 6500);
  });
  document.querySelectorAll('[data-filter-toggle]').forEach((button) => {
    button.addEventListener('click', () => {
      const sidebar = document.getElementById(button.getAttribute('aria-controls'));
      const open = button.getAttribute('aria-expanded') !== 'true';
      button.setAttribute('aria-expanded', String(open));
      sidebar?.classList.toggle('drawer-open', open);
      document.body.classList.toggle('filter-drawer-open', open);
    });
  });
  document.querySelectorAll('[data-filter-close]').forEach((button) => {
    button.addEventListener('click', () => {
      const sidebar = button.closest('.filter-sidebar');
      sidebar?.classList.remove('drawer-open');
      document.querySelectorAll('[data-filter-toggle]').forEach((toggle) => toggle.setAttribute('aria-expanded', 'false'));
      document.body.classList.remove('filter-drawer-open');
    });
  });
  document.addEventListener('click', (event) => {
    if (document.body.classList.contains('filter-drawer-open') && event.target === document.body) {
      document.querySelector('[data-filter-close]')?.click();
    }
  });
  document.querySelectorAll('[data-loading-form]').forEach((form) => {
    form.addEventListener('submit', () => {
      const results = document.querySelector('[data-results-content]');
      if (results) results.classList.add('is-loading');
    });
  });
  document.querySelectorAll('[data-auto-submit]').forEach((control) => {
    control.addEventListener('change', () => control.form?.requestSubmit());
  });
  const isPointInKerala = (lat, lon) => Number.isFinite(lat) && Number.isFinite(lon) && lat >= 8.1 && lat <= 12.9 && lon >= 74.8 && lon <= 77.5;
  const haversineKm = (lat1, lon1, lat2, lon2) => {
    const rad = Math.PI / 180;
    const dLat = (lat2 - lat1) * rad;
    const dLon = (lon2 - lon1) * rad;
    const a = Math.sin(dLat / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLon / 2) ** 2;
    return 6371 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  };
  const updateCardDistances = (point) => {
    if (!point || !Number.isFinite(point.lat) || !Number.isFinite(point.lon)) return;
    document.querySelectorAll('[data-provider-card], [data-provider-result]').forEach((card) => {
      const slot = card.querySelector('[data-distance-slot]');
      if (!slot) return;
      const pLat = Number(card.dataset.mapLat);
      const pLon = Number(card.dataset.mapLon);
      if (!Number.isFinite(pLat) || !Number.isFinite(pLon) || (pLat === 0 && pLon === 0)) return;
      const km = haversineKm(point.lat, point.lon, pLat, pLon);
      slot.textContent = `· ${km.toFixed(1)} km away`;
      slot.hidden = false;
    });
  };
  const setChip = (text, source) => {
    const chipEl = document.querySelector('[data-location-chip]');
    const chipLabel = document.querySelector('[data-location-chip-label]');
    if (chipLabel && text) chipLabel.textContent = text;
    if (chipEl) {
      const label = source === 'gps' ? 'GPS' : (source === 'pin' ? 'Pin' : 'Not set');
      chipEl.title = `Location: ${label}`;
      chipEl.dataset.locationSource = source || 'none';
    }
  };
  const setStatusText = (text) => {
    const status = document.querySelector('[data-location-status]');
    if (status) status.textContent = text;
    const firstStatus = document.querySelector('[data-first-location-status]');
    if (firstStatus) firstStatus.textContent = text;
    const modalSt = document.querySelector('[data-location-modal-status]');
    if (modalSt) modalSt.textContent = text;
  };
  const geolocationErrorMessage = (error) => {
    const code = error && typeof error.code === 'number' ? error.code : 0;
    if (code === 1) {
      return 'Location permission is blocked. Click the lock/site-info icon in your browser address bar and allow Location for this site, or tap your place on the map below.';
    }
    if (code === 2) {
      return 'Location is unavailable. Your browser or Windows location service may be turned off — try Chrome or Edge, or tap your place on the map below.';
    }
    if (code === 3) {
      return 'Location request timed out. Tap your place on the Kerala map below.';
    }
    return 'Could not detect your location. Tap your place on the Kerala map below.';
  };
  const reverseGeocode = async (point) => {
    if (!point) return;
    try {
      const resp = await fetch(`/api/location/reverse?lat=${encodeURIComponent(point.lat)}&lon=${encodeURIComponent(point.lon)}`, { headers: { Accept: 'application/json' } });
      if (!resp.ok) return;
      const data = await resp.json();
      const label = data.in_kerala === false ? 'Outside Kerala' : `Near you: ${data.short_name || 'Kerala'}`;
      setChip(label, point.source);
      document.dispatchEvent(new CustomEvent('localmate:location-label', { detail: { label } }));
      const updated = { ...point, label, in_kerala: data.in_kerala !== false };
      try { localStorage.setItem('localmate-location', JSON.stringify(updated)); } catch (_) {}
      if (data.in_kerala === false) {
        setStatusText('Your location is outside Kerala. Showing Kerala services — pick a district below.');
        openManualFallback();
      } else if (data.short_name) {
        setStatusText(`Near you · ${data.short_name} (${point.source === 'gps' ? 'GPS' : 'Pin'})`);
      }
    } catch (_) { /* Keep fallback label. */ }
  };
  const saveLocation = (lat, lon, accuracy, source = 'gps', skipReverse = false) => {
    const numLat = Number(lat), numLon = Number(lon);
    const inKerala = isPointInKerala(numLat, numLon);
    const point = {
      lat: numLat,
      lon: numLon,
      accuracy: accuracy ? Math.round(accuracy) : null,
      in_kerala: inKerala,
      source: source === 'pin' ? 'pin' : 'gps',
      label: inKerala ? 'Near you' : 'Outside Kerala',
    };
    try { localStorage.setItem('localmate-location', JSON.stringify(point)); } catch (_) {}
    document.querySelectorAll('input[name="latitude"]').forEach((el) => { el.value = point.lat.toFixed(7); });
    document.querySelectorAll('input[name="longitude"]').forEach((el) => { el.value = point.lon.toFixed(7); });
    setChip(point.label, point.source);
    updateCategoryLinks(point);
    updateLocationLinks(point);
    updateCardDistances(point);
    document.dispatchEvent(new CustomEvent('localmate:location', { detail: point }));
    if (!inKerala) {
      setStatusText('Your location is outside Kerala. Showing Kerala services — pick a district below.');
      openManualFallback();
    } else if (!skipReverse) {
      reverseGeocode(point);
    }
    return point;
  };
  const readStoredLocation = () => {
    try {
      const saved = JSON.parse(localStorage.getItem('localmate-location') || 'null');
      if (saved && Number.isFinite(Number(saved.lat)) && Number.isFinite(Number(saved.lon))) {
        return {
          lat: Number(saved.lat),
          lon: Number(saved.lon),
          accuracy: saved.accuracy,
          label: saved.label,
          in_kerala: saved.in_kerala,
          source: saved.source || 'gps',
        };
      }
    } catch (_) {}
    return null;
  };
  const updateCategoryLinks = (point) => {
    if (!point) return;
    document.querySelectorAll('[data-category-link], .category-card[href*="/search"], .category-card[href*="/book/service"]').forEach((link) => {
      try {
        const url = new URL(link.href, window.location.origin);
        url.searchParams.set('latitude', point.lat.toFixed(7));
        url.searchParams.set('longitude', point.lon.toFixed(7));
        if (url.pathname.includes('/search')) url.searchParams.set('sort', 'nearest');
        link.href = url.pathname + url.search;
      } catch (_) {}
    });
  };
  const updateLocationLinks = (point) => {
    if (!point) return;
    document.querySelectorAll('a[href]').forEach((link) => {
      try {
        const url = new URL(link.href, window.location.origin);
        if (url.origin !== window.location.origin || !(/^\/search$|^\/book\/service\//.test(url.pathname) || /^\/providers\/\d+\/book$/.test(url.pathname) || url.pathname.startsWith('/dispatch/'))) return;
        url.searchParams.set('latitude', point.lat.toFixed(7));
        url.searchParams.set('longitude', point.lon.toFixed(7));
        link.href = url.pathname + url.search + url.hash;
      } catch (_) {}
    });
  };
  const openManualFallback = (scope) => {
    const details = (scope || document).querySelector('[data-manual-location]');
    if (details) details.open = true;
  };
  const savedLocation = readStoredLocation();
  if (savedLocation) {
    document.querySelectorAll('input[name="latitude"]').forEach((el) => { if (!el.value) el.value = savedLocation.lat.toFixed(7); });
    document.querySelectorAll('input[name="longitude"]').forEach((el) => { if (!el.value) el.value = savedLocation.lon.toFixed(7); });
    setChip(savedLocation.label || (isPointInKerala(savedLocation.lat, savedLocation.lon) ? 'Near you' : 'Outside Kerala'), savedLocation.source);
    updateCategoryLinks(savedLocation);
    updateLocationLinks(savedLocation);
    updateCardDistances(savedLocation);
    setStatusText(
      isPointInKerala(savedLocation.lat, savedLocation.lon)
        ? `Near you · ${savedLocation.label || 'location saved'}${savedLocation.accuracy ? ` (±${savedLocation.accuracy} m)` : ''}.`
        : 'Your location is outside Kerala. Showing Kerala services — pick a district below.'
    );
    if (!isPointInKerala(savedLocation.lat, savedLocation.lon)) openManualFallback();
  } else {
    setChip('Near you', 'none');
  }
  const firstScreen = document.querySelector('[data-first-location-screen]');
  if (firstScreen && !savedLocation) firstScreen.hidden = false;
  document.querySelector('[data-first-location-allow]')?.addEventListener('click', () => {
    requestBrowserLocation({ openPickerOnFailure: true, onSuccess: () => { if (firstScreen) firstScreen.hidden = true; } });
  });
  document.querySelector('[data-first-location-map]')?.addEventListener('click', () => openLocationModal('Choose a pin anywhere in Kerala, then save it.'));
  // Header location chip modal with Kerala-bounded pin picker
  const chip = document.querySelector('[data-location-chip]');
  const modal = document.querySelector('[data-location-modal]');
  const modalClose = document.querySelector('[data-location-modal-close]');
  const modalMapEl = document.querySelector('[data-location-modal-map]');
  const modalGps = document.querySelector('[data-location-modal-gps]');
  const modalSave = document.querySelector('[data-location-modal-save]');
  let modalMap = null, modalMarker = null, pendingPin = null;
  const ensureLeaflet = () => new Promise((resolve) => {
    if (window.L) return resolve(window.L);
    const css = document.createElement('link');
    css.rel = 'stylesheet';
    css.href = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css';
    document.head.append(css);
    const script = document.createElement('script');
    script.src = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';
    script.onload = () => resolve(window.L);
    script.onerror = () => resolve(null);
    document.head.append(script);
  });
  const initModalMap = async () => {
    const L = await ensureLeaflet();
    if (!L || !modalMapEl) { setStatusText('Map unavailable. Refresh GPS or pick a district manually.'); return; }
    const current = readStoredLocation();
    const startLat = current && isPointInKerala(current.lat, current.lon) ? current.lat : 10.5;
    const startLon = current && isPointInKerala(current.lat, current.lon) ? current.lon : 76.3;
    pendingPin = { lat: startLat, lon: startLon };
    if (!modalMap) {
      const keralaBounds = L.latLngBounds([8.1, 74.8], [12.9, 77.5]);
      modalMap = L.map(modalMapEl, { scrollWheelZoom: false, minZoom: 7, maxBounds: keralaBounds, maxBoundsViscosity: 1.0 }).setView([startLat, startLon], current && isPointInKerala(current.lat, current.lon) ? 12 : 7);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18, attribution: '&copy; OpenStreetMap contributors' }).addTo(modalMap);
      modalMarker = L.marker([startLat, startLon], { draggable: true }).addTo(modalMap);
      modalMarker.on('dragend', () => { const pt = modalMarker.getLatLng(); pendingPin = { lat: pt.lat, lon: pt.lng }; });
      modalMap.on('click', (e) => { modalMarker.setLatLng(e.latlng); pendingPin = { lat: e.latlng.lat, lon: e.latlng.lng }; });
    } else {
      modalMarker.setLatLng([startLat, startLon]);
      modalMap.setView([startLat, startLon], current && isPointInKerala(current.lat, current.lon) ? 12 : 7);
    }
    window.setTimeout(() => modalMap.invalidateSize(), 60);
    window.setTimeout(() => modalMap.invalidateSize(), 260);
  };
  const openLocationModal = (message) => {
    if (!modal) return;
    modal.hidden = false;
    if (message) setStatusText(message);
    initModalMap();
  };
  const requestBrowserLocation = ({ onSuccess, onError, openPickerOnFailure = true } = {}) => {
    if (!navigator.geolocation) {
      const msg = 'Location is not supported by this browser. Try Chrome or Edge, or tap your place on the Kerala map below.';
      console.warn('LocalMate geolocation error: unsupported');
      setStatusText(msg);
      if (openPickerOnFailure) openLocationModal(msg);
      onError?.({ code: 0, message: msg });
      return;
    }
    setStatusText('We use your location to show nearby professionals. Finding your location…');
    const handleSuccess = (pos) => {
      const point = saveLocation(pos.coords.latitude, pos.coords.longitude, pos.coords.accuracy, 'gps');
      if (modalMap && modalMarker && isPointInKerala(point.lat, point.lon)) {
        pendingPin = { lat: point.lat, lon: point.lon };
        modalMarker.setLatLng([point.lat, point.lon]);
        modalMap.setView([point.lat, point.lon], 13);
      }
      if (isPointInKerala(point.lat, point.lon)) {
        setStatusText(`Near you · accuracy about ${point.accuracy} m (GPS).`);
      }
      onSuccess?.(point);
    };
    const handleFinalError = (err) => {
      console.warn('LocalMate geolocation error:', err && err.code, err && err.message);
      const msg = geolocationErrorMessage(err);
      setStatusText(msg);
      openManualFallback();
      if (openPickerOnFailure) openLocationModal(msg);
      onError?.(err);
    };
    navigator.geolocation.getCurrentPosition(
      handleSuccess,
      (err) => {
        console.warn('LocalMate high-accuracy geolocation error:', err && err.code, err && err.message);
        if (err && err.code === 1) {
          handleFinalError(err);
          return;
        }
        setStatusText('Retrying location with lower accuracy…');
        navigator.geolocation.getCurrentPosition(
          handleSuccess,
          handleFinalError,
          { enableHighAccuracy: false, timeout: 15000, maximumAge: 60000 }
        );
      },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 }
    );
  };
  chip?.addEventListener('click', () => {
    openLocationModal('Finding your location…');
    requestBrowserLocation({ openPickerOnFailure: true });
  });
  modalClose?.addEventListener('click', () => { if (modal) modal.hidden = true; });
  modal?.addEventListener('click', (e) => { if (e.target === modal) modal.hidden = true; });
  modalGps?.addEventListener('click', () => {
    requestBrowserLocation({ openPickerOnFailure: true });
  });
  modalSave?.addEventListener('click', () => {
    if (pendingPin) saveLocation(pendingPin.lat, pendingPin.lon, null, 'pin');
    if (modal) modal.hidden = true;
    if (firstScreen) firstScreen.hidden = true;
  });
  document.querySelectorAll('[data-geolocate]').forEach((button) => {
    button.addEventListener('click', () => {
      const form = button.closest('form');
      requestBrowserLocation({
        openPickerOnFailure: true,
        onSuccess: () => {
          if (form && form.dataset.autoSubmitOnGeo !== 'false') form.requestSubmit();
        },
        onError: () => {
          openManualFallback(form);
        },
      });
    });
  });
  document.querySelectorAll('[data-geolocate-inline]').forEach((button) => {
    button.addEventListener('click', () => {
      button.disabled = true;
      button.textContent = 'Finding location…';
      requestBrowserLocation({
        openPickerOnFailure: true,
        onSuccess: (point) => {
          button.textContent = `⌖ Near you (±${point.accuracy || 0} m)`;
          button.disabled = false;
        },
        onError: () => {
          button.textContent = 'Choose on map · Retry';
          button.disabled = false;
        },
      });
    });
  });
  // Automatically request location once per session on first load when not yet saved
  if (chip && !savedLocation) {
    let askedThisSession = false;
    try { askedThisSession = sessionStorage.getItem('localmate-location-tried') === 'yes'; } catch (_) { askedThisSession = false; }
    if (!askedThisSession) {
      try { sessionStorage.setItem('localmate-location-tried', 'yes'); } catch (_) {}
      setStatusText('We use your location to show nearby professionals. Please allow browser location access.');
      requestBrowserLocation({ openPickerOnFailure: true, onSuccess: () => { if (firstScreen) firstScreen.hidden = true; } });
    }
  }
  document.querySelectorAll('select[name="locality"]').forEach((locality) => {
    locality.addEventListener('change', () => {
      const form = locality.closest('form');
      const latitude = form?.querySelector('input[name="latitude"]');
      const longitude = form?.querySelector('input[name="longitude"]');
      if (latitude) latitude.value = '';
      if (longitude) longitude.value = '';
      const status = form?.querySelector('[data-location-status]');
      if (status && locality.value) status.textContent = 'Using saved coordinates for ' + locality.value + '.';
    });
  });
  const resendButton = document.querySelector('[data-resend-button][disabled]');
  if (resendButton) {
    let seconds = Number(document.querySelector('[data-resend-seconds]')?.textContent || 0);
    const countdown = document.querySelector('[data-resend-seconds]');
    const status = document.querySelector('[data-resend-status]');
    const timer = window.setInterval(() => {
      seconds = Math.max(0, seconds - 1);
      if (countdown) countdown.textContent = String(seconds);
      if (seconds === 0) {
        resendButton.disabled = false;
        resendButton.textContent = 'Resend code';
        if (status) status.textContent = 'You can request a new code now.';
        window.clearInterval(timer);
      }
    }, 1000);
  }
});
