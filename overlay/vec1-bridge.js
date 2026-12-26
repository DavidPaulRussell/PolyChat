/* =========================================================================
 * PolyChat Studio Overlay - Photon / VEC1 renderer bridge
 * -------------------------------------------------------------------------
 * Injected into <head> by photon_overlay.py (served as /overlay-bridge.js).
 * It is the Photon equivalent of an Electron preload script:
 *
 *   - marks the page as running inside the Photon overlay (data-photon-overlay)
 *     so the colour-key + no-shadow CSS rules apply before first paint
 *   - exposes `window.polyOverlay`, the same small API the inline desktop
 *     bridge at the bottom of app/index.html expects
 *   - talks to the VEC1 loopback control plane over same-origin, token-guarded
 *     JSON endpoints (`/api/overlay/*`)
 *   - reports renderer geometry + app state back to the shell (hello /
 *     page-state) so the shell and its smoke test can verify hit-testing
 *
 * Per-pixel click-through is native in Photon mode: Win32 colour-key layering
 * makes every key-coloured pixel pass the mouse through to the desktop, so
 * `setMousePassthrough()` is a no-op here.
 * ========================================================================= */
(() => {
  'use strict';

  const root = document.documentElement;
  root.dataset.photonOverlay = '1';

  const tokenMeta = document.querySelector('meta[name="vec1-token"]');
  const TOKEN = tokenMeta ? tokenMeta.content : '';

  const stateListeners = new Set();
  const commandListeners = new Set();
  let state = {
    isDesktop: true,
    transport: 'photon-vec1',
    platform: 'win32',
    alwaysOnTop: true,
    locked: false,
    visible: true,
    ignoreMouse: false,
    hotkeys: {},
    registeredHotkeys: [],
    hotkeyFailures: [],
    commandSeq: 0,
    lastCommand: null,
  };
  let hasState = false;
  let firstState = true;
  let commandSeqSeen = 0;
  let lastStateKey = '';
  let pollTimer = null;

  async function api(path, options = {}) {
    const method = (options.method || 'GET').toUpperCase();
    const headers = { 'X-VEC1-Token': TOKEN };
    if (method !== 'GET') headers['Content-Type'] = 'application/json';
    const r = await fetch(path, {
      ...options,
      method,
      headers,
      cache: 'no-store',
      credentials: 'same-origin',
    });
    let data = null;
    try { data = await r.json(); } catch (_) { data = { error: r.statusText }; }
    if (!r.ok) {
      const err = new Error((data && (data.detail || data.error)) || r.statusText);
      err.status = r.status;
      throw err;
    }
    return data;
  }

  function ingest(next) {
    if (!next || typeof next !== 'object') return;
    const seq = typeof next.commandSeq === 'number' ? next.commandSeq : 0;
    const cmd = next.lastCommand || null;
    const prevSeq = commandSeqSeen;
    state = Object.assign({}, state, next);
    hasState = true;

    if (firstState) {
      firstState = false;
      commandSeqSeen = seq; // never replay a command queued before this page loaded
    } else if (seq > prevSeq) {
      commandSeqSeen = seq;
      if (cmd) {
        for (const fn of commandListeners) {
          try { fn(cmd); } catch (_) { /* listener errors must not break polling */ }
        }
        // Report the resulting page state promptly (e.g. the focused input)
        // instead of waiting for the next 1 s heartbeat.
        setTimeout(sendPageState, 150);
      }
    } else if (seq > commandSeqSeen) {
      commandSeqSeen = seq;
    }

    const key = JSON.stringify([
      state.alwaysOnTop, state.locked, state.visible, state.ignoreMouse,
      state.registeredHotkeys, state.hotkeyFailures,
    ]);
    if (key === lastStateKey) return;
    lastStateKey = key;
    for (const fn of stateListeners) {
      try { fn(state); } catch (_) { /* ignore */ }
    }
  }

  async function refresh() {
    try { ingest(await api('/api/overlay/state')); } catch (_) { /* shell shutting down */ }
  }

  function startPolling() {
    if (pollTimer) return;
    pollTimer = setInterval(refresh, 250);
    refresh();
  }

  /* ----------------------- geometry / page telemetry ---------------------- */

  function centerOf(selector) {
    const el = document.querySelector(selector);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return null;
    return { x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) };
  }

  function findEmptyPoint() {
    const w = window.innerWidth || 1;
    const h = window.innerHeight || 1;
    const shell = document.querySelector('.overlay-shell');
    const shellRect = shell ? shell.getBoundingClientRect() : null;
    const candidates = [
      { x: 24, y: Math.round(h * 0.45) },
      { x: Math.round(w * 0.06), y: Math.round(h * 0.35) },
      { x: 24, y: Math.round(h * 0.75) },
      { x: Math.round(w * 0.5), y: Math.max(90, Math.round(h * 0.15)) },
    ];
    for (const c of candidates) {
      const insideShell = shellRect
        && c.x >= shellRect.left && c.x <= shellRect.right
        && c.y >= shellRect.top && c.y <= shellRect.bottom;
      if (insideShell) continue;
      const el = document.elementFromPoint(c.x, c.y);
      if (!el || el === document.body || el === document.documentElement) return c;
    }
    return candidates[0];
  }

  function collectPageState() {
    const q = (sel) => document.querySelector(sel);
    const feed = document.getElementById('chatFeed');
    const loopText = document.getElementById('loopStatusText');
    return {
      href: location.href,
      title: document.title,
      viewport: { w: window.innerWidth, h: window.innerHeight, dpr: window.devicePixelRatio || 1 },
      msgs: feed ? feed.querySelectorAll('.msg').length : 0,
      userMsgs: feed ? feed.querySelectorAll('.msg.user').length : 0,
      assistantMsgs: feed ? feed.querySelectorAll('.msg.assistant').length : 0,
      pills: feed ? feed.querySelectorAll('.repo-att-pill').length : 0,
      loopText: loopText ? loopText.textContent : '',
      desktop: root.dataset.polyDesktop || '0',
      photonOverlay: root.dataset.photonOverlay || '0',
      lock: (document.body && document.body.dataset.polyLocked) || root.dataset.polyLocked || '0',
      passthrough: (document.body && document.body.dataset.polyPassthrough) || '',
      controls: !!(q('#polyControls') && q('#polyLockBtn') && q('#polyPinBtn') && q('#polyHideBtn')),
      pinText: q('#polyPinBtn') ? q('#polyPinBtn').textContent.trim() : '',
      lockText: q('#polyLockBtn') ? q('#polyLockBtn').textContent.trim() : '',
      ideOpen: !!(q('#ideModal') && q('#ideModal').classList.contains('open')),
      popoverOpen: !!q('.popover.open'),
      active: document.activeElement
        ? (document.activeElement.id || document.activeElement.tagName || '')
        : '',
      points: {
        dock: centerOf('.input-dock'),
        bubble: centerOf('#chatFeed .assistant-bubble'),
        pin: centerOf('#polyPinBtn'),
        empty: findEmptyPoint(),
      },
    };
  }

  let helloDone = false;
  function sendHello() {
    if (helloDone) return;
    helloDone = true;
    api('/api/overlay/hello', { method: 'POST', body: JSON.stringify(collectPageState()) }).catch(() => {});
  }
  function sendPageState() {
    if (document.readyState === 'loading') return;
    api('/api/overlay/page-state', { method: 'POST', body: JSON.stringify(collectPageState()) }).catch(() => {});
  }

  setInterval(sendPageState, 1000);
  // Focus changes matter to the shell (focus-input command, popovers); report
  // them promptly so page-state telemetry does not miss short-lived changes.
  document.addEventListener('focusin', () => setTimeout(sendPageState, 80), true);
  document.addEventListener('focusout', () => setTimeout(sendPageState, 80), true);
  window.addEventListener('load', () => {
    setTimeout(() => { sendPageState(); sendHello(); }, 900);
  });
  if (document.readyState !== 'loading') {
    // Script injected late (e.g. manual test): report shortly after.
    setTimeout(() => { sendPageState(); sendHello(); }, 900);
  }

  /* --------------------------- window.polyOverlay ------------------------- */

  const bridge = {
    isDesktop: true,
    platform: 'win32',
    transport: 'photon-vec1',

    // Colour-key layering already passes clicks through empty pixels.
    setMousePassthrough(_ignore) { /* no-op in Photon mode */ },

    getState() {
      return refresh().then(() => Object.assign({}, state));
    },

    setAlwaysOnTop(flag) {
      return api('/api/overlay/pin', {
        method: 'POST',
        body: JSON.stringify({ alwaysOnTop: !!flag }),
      }).then((s) => { ingest(s); return Object.assign({}, state); });
    },

    setLocked(flag) {
      return api('/api/overlay/lock', {
        method: 'POST',
        body: JSON.stringify({ locked: !!flag }),
      }).then((s) => { ingest(s); return Object.assign({}, state); });
    },

    hide() {
      return api('/api/overlay/hide', { method: 'POST', body: '{}' })
        .then((s) => { ingest(s); return Object.assign({}, state); })
        .catch(() => ({}));
    },

    quit() {
      return api('/api/overlay/quit', { method: 'POST', body: '{}' }).catch(() => ({}));
    },

    onState(callback) {
      if (typeof callback !== 'function') return () => {};
      stateListeners.add(callback);
      startPolling();
      if (hasState) {
        const snapshot = Object.assign({}, state);
        setTimeout(() => {
          if (stateListeners.has(callback)) {
            try { callback(snapshot); } catch (_) { /* ignore */ }
          }
        }, 0);
      }
      return () => stateListeners.delete(callback);
    },

    onCommand(callback) {
      if (typeof callback !== 'function') return () => {};
      commandListeners.add(callback);
      startPolling();
      return () => commandListeners.delete(callback);
    },
  };

  window.polyOverlay = bridge;

  startPolling();
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => setTimeout(sendPageState, 50));
  } else {
    setTimeout(sendPageState, 50);
  }
})();
