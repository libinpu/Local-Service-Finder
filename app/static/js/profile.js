document.addEventListener('DOMContentLoaded', () => {
  const lat = document.querySelector('input[name="latitude"]');
  const lon = document.querySelector('input[name="longitude"]');
  const accuracy = document.querySelector('input[name="location_accuracy"]');
  const status = document.querySelector('[data-location-status]');
  document.querySelectorAll('[data-provider-map][data-editable="true"]').forEach((map) => map.addEventListener('localmap:changed', () => {
    if (accuracy) accuracy.value = '';
    if (status) status.textContent = 'Marker adjusted. Accuracy is not measured for a manually placed point.';
  }));
  const applyPosition = (position) => {
    const point = { lat: position.coords.latitude, lng: position.coords.longitude };
    if (lat) lat.value = point.lat.toFixed(7);
    if (lon) lon.value = point.lng.toFixed(7);
    if (accuracy) accuracy.value = String(Math.round(position.coords.accuracy * 10) / 10);
    document.dispatchEvent(new CustomEvent('localmap:set', {
      detail: { mapId: document.querySelector('[data-provider-map][data-editable="true"]')?.id, point },
    }));
    if (status) status.textContent = `Location accuracy: ${Math.round(position.coords.accuracy)} metres.`;
  };
  document.querySelector('[data-geolocate-profile]')?.addEventListener('click', () => {
    if (!navigator.geolocation) { if (status) status.textContent = 'Location is unavailable. Enter a locality and adjust the point on the map.'; return; }
    if (status) status.textContent = 'Finding your precise location…';
    const options = { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 };
    navigator.geolocation.getCurrentPosition((position) => {
      const metres = Math.round(position.coords.accuracy);
      if (metres > 500 && !window.confirm(`Location accuracy is about ${metres} metres. Use this point anyway, or cancel and adjust the marker on the map.`)) {
        if (status) status.textContent = 'Adjust the marker on the map or retry location.';
        return;
      }
      applyPosition(position);
    }, () => navigator.geolocation.getCurrentPosition(applyPosition, () => {
      if (status) status.textContent = 'Location permission was denied or unavailable. Enter your locality and adjust the map point manually.';
    }, options), options);
  });

  document.querySelectorAll('[data-address-search-button]').forEach((button) => button.addEventListener('click', async () => {
    const root = button.closest('.address-search');
    const input = root?.querySelector('[data-address-search]');
    const output = root?.querySelector('[data-address-results]');
    if (!input || !output || input.value.trim().length < 3) return;
    button.disabled = true;
    output.textContent = 'Searching…';
    try {
      const response = await fetch(`/api/location/search?q=${encodeURIComponent(input.value.trim())}`, { headers: { Accept: 'application/json' } });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.message || 'Please wait before searching again.');
      output.replaceChildren();
      payload.results.forEach((item) => {
        const choice = document.createElement('button');
        choice.type = 'button'; choice.className = 'address-choice'; choice.textContent = item.display_name;
        choice.addEventListener('click', () => {
          const point = { lat: item.lat, lng: item.lon };
          if (lat) lat.value = point.lat.toFixed(7);
          if (lon) lon.value = point.lng.toFixed(7);
          if (accuracy) accuracy.value = '';
          const addressField = document.querySelector('input[name="address"]');
          if (addressField) addressField.value = item.display_name.slice(0, 255);
          document.dispatchEvent(new CustomEvent('localmap:set', {
            detail: { mapId: document.querySelector('[data-provider-map][data-editable="true"]')?.id, point },
          }));
          input.value = item.display_name;
          output.replaceChildren();
          if (status) status.textContent = 'Map point updated from the selected address.';
        });
        output.append(choice);
      });
      if (!payload.results.length) output.textContent = payload.message || 'No matching addresses found.';
    } catch (error) { output.textContent = error.message || 'Address search is temporarily unavailable.'; }
    finally { button.disabled = false; }
  }));

  document.querySelectorAll('form[enctype="multipart/form-data"]').forEach((form) => {
    form.addEventListener('submit', async (event) => {
      const files = [...form.querySelectorAll('input[type="file"]')].filter((input) => input.files?.length);
      if (!files.length || !window.createImageBitmap) return;
      event.preventDefault();
      for (const input of files) {
        const transfer = new DataTransfer();
        for (const original of input.files) {
          if (original.size > 5 * 1024 * 1024) { input.setCustomValidity('Each image must be 5 MB or smaller.'); input.reportValidity(); return; }
          try {
            const bitmap = await createImageBitmap(original);
            const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
            const canvas = document.createElement('canvas');
            canvas.width = Math.max(1, Math.round(bitmap.width * scale));
            canvas.height = Math.max(1, Math.round(bitmap.height * scale));
            canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height);
            const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.84));
            if (blob) transfer.items.add(new File([blob], original.name.replace(/\.[^.]+$/, '.jpg'), { type: 'image/jpeg' }));
            bitmap.close();
          } catch (_) { transfer.items.add(original); }
        }
        input.files = transfer.files;
      }
      form.submit();
    }, { once: true });
  });
});
