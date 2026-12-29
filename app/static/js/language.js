document.addEventListener('DOMContentLoaded', () => {
  const toggle = document.querySelector('[data-language-toggle]');
  const root = document.documentElement;
  const storageKey = 'localmate-language';
  let language = localStorage.getItem(storageKey) === 'ml' ? 'ml' : 'en';
  const apply = async () => {
    root.lang = language === 'ml' ? 'ml' : 'en';
    root.dataset.language = language;
    toggle.textContent = language === 'ml' ? 'English' : 'മലയാളം';
    toggle.setAttribute('aria-label', language === 'ml' ? 'Switch to English' : 'ഭാഷ മലയാളത്തിലേക്ക് മാറ്റുക');
    document.body.classList.toggle('language-malayalam', language === 'ml');
    try {
      const response = await fetch(`${root.dataset.i18nBase}/${language}.json`, { headers: { Accept: 'application/json' } });
      if (!response.ok) return;
      const messages = await response.json();
      document.querySelectorAll('[data-i18n]').forEach((element) => {
        const value = messages[element.dataset.i18n]; if (value) element.textContent = value;
      });
      document.querySelectorAll('[data-i18n-html]').forEach((element) => {
        const value = messages[element.dataset.i18nHtml]; if (value) element.innerHTML = value;
      });
      document.querySelectorAll('[data-name-ml]').forEach((element) => {
        if (!element.dataset.nameEn) element.dataset.nameEn = element.textContent.trim();
        element.textContent = language === 'ml' && element.dataset.nameMl ? element.dataset.nameMl : element.dataset.nameEn;
      });
    } catch (_) { /* Keep the English markup if static translation JSON is unavailable. */ }
  };
  apply();
  toggle?.addEventListener('click', () => {
    language = language === 'en' ? 'ml' : 'en';
    localStorage.setItem(storageKey, language);
    apply();
  });
});
