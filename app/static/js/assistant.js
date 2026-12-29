document.addEventListener('DOMContentLoaded', () => {
  const toggle = document.querySelector('[data-assistant-toggle]');
  const panel = document.querySelector('[data-assistant-panel]');
  const close = document.querySelector('[data-assistant-close]');
  const form = document.querySelector('[data-assistant-form]');
  const messages = document.querySelector('[data-assistant-messages]');
  if (!toggle || !panel || !form || !messages) return;
  const addMessage = (text, kind) => { const item = document.createElement('p'); item.className = `assistant-message assistant-message-${kind}`; item.textContent = text; messages.append(item); messages.scrollTop = messages.scrollHeight; };
  toggle.addEventListener('click', () => {
    const opening = panel.hidden; panel.hidden = !opening; toggle.setAttribute('aria-expanded', String(opening));
    if (opening) form.querySelector('input')?.focus();
  });
  close?.addEventListener('click', () => { panel.hidden = true; toggle.setAttribute('aria-expanded', 'false'); toggle.focus(); });
  panel.addEventListener('keydown', (event) => { if (event.key === 'Escape') close?.click(); });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const input = form.querySelector('input[name="message"]'); const message = input.value.trim();
    if (!message) return;
    addMessage(message, 'user'); input.value = '';
    const submit = form.querySelector('button'); submit.disabled = true;
    try {
      const response = await fetch('/api/assistant/chat', { method: 'POST', headers: {
        'Content-Type': 'application/json', 'Accept': 'application/json',
        'X-CSRFToken': document.querySelector('meta[name="csrf-token"]')?.content || '',
      }, body: JSON.stringify({ message, language: document.documentElement.lang === 'ml' ? 'ml' : 'en' }) });
      const data = await response.json();
      addMessage(data.message || 'I could not find an answer just now. Try a service and locality.', 'bot');
      data.providers?.forEach((provider) => {
        const card = document.createElement('article'); card.className = 'assistant-provider';
        const title = document.createElement('strong'); title.textContent = provider.name;
        const detail = document.createElement('span'); detail.textContent = `${provider.rating === null ? 'New' : `★ ${provider.rating} (${provider.review_count} reviews)`}${provider.distance_km === null ? '' : ` · ${provider.distance_km} km`}${provider.online ? ' · Online' : ''}`;
        const link = document.createElement('a'); link.href = provider.profile_url; link.textContent = 'View profile';
        card.append(title, detail, link); messages.append(card);
      });
      if (data.request_url) {
        const link = document.createElement('a'); link.className = 'button button-small'; link.href = data.request_url;
        link.textContent = document.documentElement.lang === 'ml' ? 'അഭ്യർത്ഥന തുടങ്ങുക' : 'Start a request';
        messages.append(link);
      }
      if (Array.isArray(data.suggestions) && data.suggestions.length) {
        const row = document.createElement('div'); row.className = 'assistant-suggestions';
        data.suggestions.forEach((item) => {
          if (item.url) {
            const link = document.createElement('a'); link.className = 'assistant-chip'; link.href = item.url; link.textContent = item.label;
            row.append(link);
          } else if (item.message) {
            const btn = document.createElement('button'); btn.type = 'button'; btn.className = 'assistant-chip'; btn.textContent = item.label;
            btn.addEventListener('click', () => {
              const inputField = form.querySelector('input[name="message"]');
              if (inputField) { inputField.value = item.message; form.requestSubmit(); }
            });
            row.append(btn);
          }
        });
        messages.append(row);
      }
      if (!response.ok) addMessage('Please wait a moment and try again.', 'bot');
      messages.scrollTop = messages.scrollHeight;
    } catch (_) { addMessage('The assistant could not connect. Please try again.', 'bot'); }
    finally { submit.disabled = false; input.focus(); }
  });
});
