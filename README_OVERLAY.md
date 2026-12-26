# PolyChat Studio Overlay — Photon / VEC1 desktop shell

This workspace turns the original single-file PolyChat Studio page
(`polychat_studio_transparent_offline_24_language_repo_builder.html`) into a real
desktop overlay on Windows:

- **transparent** — empty pixels show the desktop and pass clicks through (per-pixel)
- **frameless** — borderless full-display renderer, no title bar or window chrome
- **always on top** — pinnable; the tray menu / control strip can unpin it
- **click-through lock** — one hotkey / tray item makes the whole window ignore the mouse
- **tray icon + global hotkeys + hide/show**

It uses the supplied **Photon / VEC1 Electron Substitute v0.6.2** package for the
control plane and renderer — **no Electron, no npm, no Node.js at runtime**
(`scripts/make-icons.js` is only a build-time icon generator).

## Run

```bat
START_OVERLAY.cmd
```

or

```powershell
py -3 -B photon_overlay.py
```

Requirements: Windows 10/11, Python 3.10+ (tested on 3.15.2), and Microsoft Edge,
Google Chrome or Chromium installed (found automatically; override with the
`PHOTON_BROWSER` or `VEC1_BROWSER` environment variable).

Automated end-to-end self-test (launches the real overlay, checks it, then quits):

```powershell
py -3 -B photon_overlay.py --smoke-test
```

It writes `smoke/photon-overlay-smoke.json` and exits `0` only if every check passes.

## Controls

| Control | What it does |
| --- | --- |
| `Ctrl+Shift+O` | Show / hide the overlay (raises it if it is visible but in the background) |
| `Ctrl+Shift+L` | Toggle click-through lock (whole overlay ignores the mouse until unlocked) |
| `Ctrl+Shift+Space` | Show/raise the overlay and focus the keyword input (or the IDE editor if the IDE is open) |
| Tray icon, left-click | Toggle show / hide |
| Tray icon, right-click | Show/Hide, Always on top, Click-through lock, Focus keyword input, Quit |
| Top-left strip | `● Pinned` / `○ Floating`, `Click-through lock: ON/OFF`, `Hide` |

While the overlay is visible, UI regions (chat bubbles, input dock, buttons,
open popovers, the IDE modal, the control strip) are opaque and receive the
mouse; every other pixel is transparent **and** click-through to whatever is
behind it. The click-through lock is the escape hatch for when you want the
entire overlay to be purely visual (unlock with `Ctrl+Shift+L` or the tray menu).

The VEC1 reference dashboard is served at `http://127.0.0.1:8765/vec1/` while the
overlay runs, and every overlay action is recorded in VEC1's hash-chained ledger
at `photon/VEC1/runtime_state/ledgers/events.jsonl`.

## How it works

```
app/index.html  +  overlay/vec1-bridge.js        (renderer plane)
        │
        ▼
Edge/Chrome/Chromium --kiosk renderer            (borderless, isolated profile,
        │                                         software compositing)
        ▼
VEC1 loopback control plane (photon/, sealed)    (127.0.0.1:8765, token-guarded)
        │  GET  /                    overlay page (title carries a launch nonce)
        │  GET  /overlay-bridge.js   window.polyOverlay bridge
        │  GET  /api/overlay/state   state + command queue
        │  POST /api/overlay/{lock,pin,hide,focus,quit,hello,page-state}
        ▼
photon_overlay.py Win32 window layer             (layered colour-key window,
        │                                         WS_EX_TOPMOST, WS_EX_TRANSPARENT,
        │                                         tray icon, global hotkeys)
        ▼
Transparent, frameless, always-on-top, per-pixel click-through desktop overlay
```

- The page paints its "transparent" background with `#010203` in Photon mode.
  The shell makes that exact colour a Win32 colour key (`SetLayeredWindowAttributes`)
  on a `WS_EX_LAYERED` window: key pixels are transparent and click-through,
  every other pixel is opaque UI.
- `WS_EX_TOPMOST` (via `SetWindowPos`) implements "Pinned"; clearing it implements
  "Floating".
- `WS_EX_TRANSPARENT` implements the whole-window click-through lock.
- `ShowWindow(SW_HIDE/SW_SHOW)` implements hide/show; the tray icon and global
  hotkeys keep working while hidden.
- A keeper thread re-asserts the overlay style bits if Chromium rewrites its
  window frame during startup.

### Why `--kiosk` and `--disable-gpu`

With the Win32 colour key, Chromium's GPU compositing path bypasses the layered
window redirection surface, so the key colour shows as a solid background. The
shell therefore launches the renderer with `--kiosk` and
`--disable-gpu --disable-gpu-compositing --disable-direct-composition`, which
gives a borderless full-display window whose software-composited pixels respect
the colour key. `--window-size` / `--window-position` are not honoured by the
kiosk window; the overlay covers the primary display and its UI is laid out to
hug the bottom of the screen above the taskbar.

## What changed in the HTML

The original attachment is untouched. The overlay-enabled copy is
`app/index.html`:

1. **Desktop overlay CSS** (before `</style>`):
   - `.poly-controls` control strip, hidden by default and shown only when
     `html[data-poly-desktop="1"]` is set; amber styling when locked.
   - Desktop-only user-select rules and a hidden chat scrollbar.
   - Photon mode rules under `html[data-photon-overlay="1"]`: background
     `#010203` for the colour key, shadows removed (a colour key cannot express
     soft alpha), dock/modal lifted above the taskbar via `--photon-taskbar`.
2. **Control strip markup** (after the toast):
   `#polyControls` with `#polyPinBtn`, `#polyLockBtn`, `#polyHideBtn`.
3. **Overlay bridge script** (last `<script>`): does nothing in a normal browser
   (`window.polyOverlay` is undefined). Inside the shell it sets
   `data-poly-desktop="1"`, renders the control strip labels, syncs state from
   the shell, wires the buttons to `window.polyOverlay`, and handles the
   `focus-input` command.

Everything else in the page (24-language generator, repo builder, IDE, trace
drawer, audit export, offline behaviour) is unchanged.

`overlay/vec1-bridge.js` is injected into `<head>` at serve time by the shell
(never written into the sealed Photon package). It is the Photon equivalent of
an Electron preload: it marks the page for Photon CSS, exposes
`window.polyOverlay` (`getState`, `setAlwaysOnTop`, `setLocked`, `hide`, `quit`,
`onState`, `onCommand`, plus a no-op `setMousePassthrough`), polls
`/api/overlay/state` every 250 ms, and reports page geometry/state back to the
shell.

## Files

| Path | Role |
| --- | --- |
| `photon_overlay.py` | Overlay shell: VEC1 service/server extension, Edge kiosk launcher, Win32 layered window, tray, hotkeys, CLI |
| `START_OVERLAY.cmd` | Double-click launcher |
| `app/index.html` | Overlay-enabled PolyChat Studio page |
| `overlay/vec1-bridge.js` | Injected renderer bridge (`window.polyOverlay`) |
| `photon/` | Supplied Photon/VEC1 package — **sealed, unmodified**; verified by `verify_release` at startup |
| `assets/icon.ico`, `icon.png`, `tray*.png` | Icons generated by `scripts/make-icons.js` |
| `scripts/photon_smoke.py` | End-to-end self-test (74 checks) |
| `scripts/make-icons.js` | Build-time icon generator (Node; not needed at runtime) |
| `smoke/` | Latest smoke-test report and logs |

## Notes and limits

- **Windows only** (Win32 layered windows, tray icon, hotkeys).
- **Full-display overlay**: the renderer is a borderless kiosk window covering the
  primary display; the UI itself is transparent around the bubbles, input dock
  and panels. It is not a small floating window that you drag around.
- **No soft shadows/alpha** on the overlay UI: the colour key is binary
  (transparent or opaque). Anti-aliased edges blend into the key colour.
- **Software compositing** is required for colour-key transparency (see above).
- **Single instance**: the shell takes VEC1's `runtime_state` instance lock; a
  second launch refuses with exit code 5.
- **Sealed vendor package**: `photon_overlay.py` never modifies `photon/`; it
  imports VEC1's service modules and extends the loopback server from outside.
  At startup (and in the smoke test) `verify_release` checks every one of the
  7,377 package files; any change under `photon/` makes it refuse to start.
- **Hotkeys**: if another application already owns one of the three shortcuts,
  the overlay still starts; the failure is listed in
  `GET /api/overlay/state` (`hotkeyFailures`) and the tray menu still works.
- **Normal browser use**: opening `app/index.html` (or the original attachment)
  in a browser still renders the ordinary page; the control strip stays hidden
  and the overlay script exits immediately.
