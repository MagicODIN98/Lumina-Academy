(() => {
  const root = document.documentElement;
  const storageKey = 'lumina-theme';

  function applyTheme(theme) {
    root.dataset.theme = theme;
    root.dataset.bsTheme = theme;
  }

  try {
    applyTheme(localStorage.getItem(storageKey) === 'dark' ? 'dark' : 'light');
  } catch {
    applyTheme('light');
  }

  document.addEventListener('DOMContentLoaded', () => {
    const button = document.querySelector('[data-theme-toggle]');
    if (!button) return;

    function updateButton() {
      button.textContent = root.dataset.theme === 'dark' ? 'Modo claro' : 'Modo oscuro';
    }

    button.addEventListener('click', () => {
      const theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
      applyTheme(theme);
      try {
        localStorage.setItem(storageKey, theme);
      } catch {
        // El cambio sigue activo en la página actual.
      }
      updateButton();
    });

    updateButton();
    button.hidden = false;
  });
})();
