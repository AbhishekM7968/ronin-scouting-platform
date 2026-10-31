'use strict';
(() => {
  const connection = document.createElement('p');
  connection.className = 'ronin-connection';
  connection.setAttribute('role', 'status');
  connection.setAttribute('aria-live', 'polite');
  connection.hidden = true;
  const update = () => {
    connection.hidden = navigator.onLine;
    connection.textContent = 'Offline. Reconnect to load scouting or generate strategy. External forms and Lovat have their own submission status.';
  };
  document.body.prepend(connection);
  window.addEventListener('online', update);
  window.addEventListener('offline', update);
  update();
  // The browser's online signal is not proof the server or external apps are reachable.
  if ('serviceWorker' in navigator && window.isSecureContext) {
    navigator.serviceWorker.register('/service-worker.js', {scope: '/'}).catch(() => {});
  }
  let installPrompt;
  window.addEventListener('beforeinstallprompt', event => {
    event.preventDefault(); installPrompt = event;
    const nav = document.querySelector('nav[aria-label="Main navigation"]');
    if (!nav || nav.querySelector('[data-ronin-install]')) return;
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'ronin-install';
    button.dataset.roninInstall = ''; button.textContent = 'Install app';
    button.addEventListener('click', async () => {
      if (!installPrompt) return;
      button.disabled = true;
      try { await installPrompt.prompt(); await installPrompt.userChoice; }
      finally { installPrompt = null; button.remove(); }
    });
    nav.append(button);
  });
  window.addEventListener('appinstalled', () => {
    document.querySelector('[data-ronin-install]')?.remove(); installPrompt = null;
  });
})();
