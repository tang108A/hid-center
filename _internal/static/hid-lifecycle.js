/* Last-tab close lifecycle. Refresh receives a grace period; no beforeunload prompt. */
(() => {
  'use strict';
  const base = 'http://127.0.0.1:8788';
  let tabId = '', token = '', timer = 0, registered = false, registering = false;

  function payload() {
    return new URLSearchParams({tab_id: tabId, token});
  }

  async function register() {
    if (registering || registered) return;
    registering = true;
    try {
      const response = await fetch(base + '/api/lifecycle/register', {
        method: 'POST', credentials: 'include',
        headers: {'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8'},
        body: 'source=hid-console'
      });
      if (!response.ok) return;
      const data = await response.json();
      tabId = data.tab_id;
      token = data.token;
      registered = true;
      if (timer) clearInterval(timer);
      timer = setInterval(heartbeat, Math.max(5, Number(data.heartbeat_seconds) || 15) * 1000);
    } catch (_) {
      // The console remains usable if the optional lifecycle service is unavailable.
    } finally {
      registering = false;
    }
  }

  async function heartbeat() {
    if (!registered) return;
    try {
      await fetch(base + '/api/lifecycle/heartbeat', {
        method: 'POST', credentials: 'omit', keepalive: true,
        headers: {'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8'},
        body: payload()
      });
    } catch (_) {}
  }

  window.addEventListener('pagehide', event => {
    // A page entering the back-forward cache has not been closed.
    if (event.persisted || !registered) return;
    const data = payload();
    if (navigator.sendBeacon && navigator.sendBeacon(base + '/api/lifecycle/closing', data)) return;
    fetch(base + '/api/lifecycle/closing', {
      method: 'POST', credentials: 'omit', keepalive: true,
      headers: {'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8'}, body: data
    }).catch(() => {});
  });

  window.addEventListener('pageshow', event => {
    if (event.persisted) heartbeat();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') {
      if (registered) heartbeat();
      else register();
    }
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', register, {once: true});
  } else {
    register();
  }
})();
