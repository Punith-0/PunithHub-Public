/* Keep a recoverable screen visible until the authenticated workspace is ready. */
(() => {
  let complete = false;
  const screen = document.getElementById('workspace-startup');
  function fail(message) {
    if (complete || !screen) return;
    screen.hidden = false;
    document.getElementById('workspace-startup-message').textContent = message ||
      'SignalLab could not finish loading. Retry, or return to the hub and reopen the project.';
    document.getElementById('workspace-retry').hidden = false;
  }
  const timer = setTimeout(() => fail('Loading is taking longer than expected. You can wait a moment or retry.'), 20000);
  window.SignalBoot = {
    fail,
    ready() { complete = true; clearTimeout(timer); if (screen) screen.hidden = true; }
  };
  window.addEventListener('error', () => fail());
  window.addEventListener('unhandledrejection', () => fail());
})();
