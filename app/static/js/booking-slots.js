document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('[data-slot-picker]').forEach((form) => {
    const date = form.querySelector('#booking-date');
    const time = form.querySelector('#booking-time');
    const hidden = form.querySelector('input[name="scheduled_start"]');
    const status = form.querySelector('[data-slot-status]');
    const load = async () => {
      hidden.value = '';
      time.replaceChildren(new Option('Loading available times…', ''));
      time.disabled = true;
      if (!date.value) { if (status) status.textContent = ''; return; }
      try {
        const response = await fetch(`/api/providers/${form.dataset.providerId}/slots?date=${encodeURIComponent(date.value)}`, { headers: { Accept: 'application/json' } });
        const result = await response.json();
        if (!response.ok) throw new Error('Could not load times. Try selecting the date again.');
        time.replaceChildren(new Option(result.slots.length ? 'Select a time' : 'No open times on this date', ''));
        result.slots.forEach((iso) => {
          const value = iso.slice(0, 16);
          const [hour, minute] = value.slice(11).split(':').map(Number);
          const label = new Date(2000, 0, 1, hour, minute).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
          time.add(new Option(label, value));
        });
        time.disabled = result.slots.length === 0;
        if (status) status.textContent = result.slots.length ? `${result.slots.length} open time${result.slots.length === 1 ? '' : 's'}.` : 'Try another date or contact the provider.';
      } catch (error) {
        time.replaceChildren(new Option('Times unavailable', ''));
        if (status) status.textContent = error.message;
      }
    };
    date.addEventListener('change', load);
    if (date.value) load();
    time.addEventListener('change', () => { hidden.value = time.value ? `${date.value}T${time.value.slice(11)}` : ''; });
    form.addEventListener('submit', (event) => {
      if (!hidden.value) { event.preventDefault(); time.focus(); if (status) status.textContent = 'Choose an available time before requesting a booking.'; }
    });
  });
});
