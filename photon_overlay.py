#!/usr/bin/env python3
"""PolyChat Studio Overlay - Photon / VEC1 desktop shell (Windows).

Turns the single-file PolyChat Studio page (app/index.html) into a real
transparent, frameless, always-on-top, per-pixel click-through desktop overlay
using the supplied Photon package (VEC1 Electron Substitute v0.6.2) instead of
Electron.

How the pieces fit together
---------------------------
  renderer plane   Microsoft Edge / Chrome / Chromium launched in isolated
                   profile + --kiosk (borderless full-display app window),
                   rendering the overlay page served from the loopback server.

  VEC control      The sealed Photon package (photon/) is verified with its own
  plane            release-integrity gate and started as a VECService: canonical
                   state, capabilities, hash-chained event ledger. Its loopback
                   server + strict Host/Origin/token guards are extended (from
                   outside the sealed tree, never by editing it) with:
                     GET  /                    overlay page
                     GET  /overlay-bridge.js   renderer bridge (window.polyOverlay)
                     GET  /api/overlay/state   overlay state + command queue
                     POST /api/overlay/{lock,pin,hide,focus,quit,hello,page-state}
                     GET  /vec1/               stock VEC1 dashboard
                   All stock /api/* VEC1 endpoints stay intact.

  window plane     Python/ctypes Win32 calls convert the kiosk window into a
                   layered window with colour key #010203:
                     - every #010203 pixel is transparent AND click-through
                     - every other pixel is opaque UI that captures the mouse
                     - WS_EX_TOPMOST keeps it above normal windows (toggleable)
                     - WS_EX_TRANSPARENT = "click-through lock" (whole window
                       ignores the mouse until unlocked by hotkey/tray)
                     - SW_HIDE / SW_SHOW for hide/show
                   A native tray icon + global hotkeys provide always-available
                   controls (the overlay itself is click-through when locked).

Run:   python -B photon_overlay.py             (or START_OVERLAY.cmd)
Test:  python -B photon_overlay.py --smoke-test
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import html
import importlib.util
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

sys.dont_write_bytecode = True

# --------------------------------------------------------------------------- #
#  Locations                                                                  #
# --------------------------------------------------------------------------- #
HERE = Path(__file__).resolve().parent
PHOTON_ROOT = HERE / "photon"
VEC1_ROOT = PHOTON_ROOT / "VEC1"
OVERLAY_DIR = HERE / "overlay"
OVERLAY_HTML = HERE / "app" / "index.html"
OVERLAY_BRIDGE_JS = OVERLAY_DIR / "vec1-bridge.js"
ASSETS_DIR = HERE / "assets"
SMOKE_DIR = HERE / "smoke"

APP_NAME = "PolyChat Studio Overlay"
APP_ID = "com.polychat.studio.overlay"
IS_WINDOWS = os.name == "nt"

# Win32 colour key = RGB(1, 2, 3) -> COLORREF (0x00BBGGRR) = 0x00030201.
# The page paints its "transparent" background with exactly this colour in
# Photon mode (html[data-photon-overlay="1"]); such pixels become transparent.
KEY_RGB = (1, 2, 3)
KEY_COLORREF = KEY_RGB[0] | (KEY_RGB[1] << 8) | (KEY_RGB[2] << 16)

HOTKEYS = {
    "toggleOverlay": "Ctrl+Shift+O",
    "toggleLock": "Ctrl+Shift+L",
    "focusInput": "Ctrl+Shift+Space",
}

OVERLAY_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)

# Chromium/Edge switches for the overlay renderer.
#  * --kiosk gives a borderless full-display client area (no in-window title bar)
#  * --disable-gpu / compositing / direct-composition are REQUIRED for the Win32
#    colour-key layered window to see Chromium's final pixels (GPU compositing
#    bypasses the layered redirection surface and the key colour stays black)
#  * the backgrounding/throttling switches keep the refinement loop running when
#    the overlay is unfocused or hidden
EDGE_FLAGS = [
    "--kiosk",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-extensions",
    "--disable-sync",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-default-apps",
    "--disable-popup-blocking",
    "--disable-pinch",
    "--hide-scrollbars",
    "--disable-gpu",
    "--disable-gpu-compositing",
    "--disable-direct-composition",
    "--disable-background-timer-throttling",
    "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows",
    "--disable-features=msEdgeFirstRunExperience,msEdgeOnRamp,msEdgeSidebarV2,msEdgeCollections,CalculateNativeWinOcclusion",
]


# --------------------------------------------------------------------------- #
#  Photon / VEC1 imports (read-only use of the sealed package)                #
# --------------------------------------------------------------------------- #
if not IS_WINDOWS:
    print("REFUSED: the Photon overlay window layer currently targets Windows (Win32 layered windows).", file=sys.stderr)
    raise SystemExit(3)

if not (VEC1_ROOT / "app.py").is_file():
    print(f"REFUSED: Photon package not found at {PHOTON_ROOT}. Extract VEC1_Design_Photon_v0.6.2_WindowsSafe-r1 into 'photon/'.", file=sys.stderr)
    raise SystemExit(3)

sys.path.insert(0, str(VEC1_ROOT))
try:
    from runtime import VERSION as VEC1_VERSION  # noqa: E402
    from runtime.service import VECService  # noqa: E402
    from runtime.release_integrity import verify_release  # noqa: E402
    from runtime.instance_lock import SingleInstanceLock, InstanceLockError  # noqa: E402
    from runtime.security import SecurityError  # noqa: E402
except Exception as exc:  # pragma: no cover - broken installation
    print(f"REFUSED: could not import Photon/VEC1 runtime modules: {exc}", file=sys.stderr)
    raise SystemExit(3)


def _load_vec1_app():
    """Load photon/VEC1/app.py as a module without running its main()."""
    spec = importlib.util.spec_from_file_location("photon_vec1_app", VEC1_ROOT / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


try:
    vec1_app = _load_vec1_app()
except Exception as exc:  # pragma: no cover
    print(f"REFUSED: could not load Photon/VEC1 app.py: {exc}", file=sys.stderr)
    raise SystemExit(3)


# --------------------------------------------------------------------------- #
#  Win32 constants + ctypes bindings                                          #
# --------------------------------------------------------------------------- #
GWL_STYLE = -16
GWL_EXSTYLE = -20

WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_SYSMENU = 0x00080000
WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000
WS_CLIPSIBLINGS = 0x04000000
WS_CLIPCHILDREN = 0x02000000

WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_WINDOWEDGE = 0x00000100
WS_EX_CLIENTEDGE = 0x00000200
WS_EX_DLGMODALFRAME = 0x00000001
WS_EX_STATICEDGE = 0x00020000

LWA_COLORKEY = 0x00000001
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
SWP_NOSENDCHANGING = 0x0400

HWND_TOPMOST = ctypes.c_void_p(-1)
HWND_NOTOPMOST = ctypes.c_void_p(-2)
HWND_MESSAGE = ctypes.c_void_p(-3)
GA_ROOT = 2
SW_HIDE = 0
SW_SHOW = 5
WM_CLOSE = 0x0010
WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_HOTKEY = 0x0312
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_APP = 0x8000
WM_QUIT_APP = WM_APP + 2

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000

NIM_ADD = 0
NIM_MODIFY = 1
NIM_DELETE = 2
NIF_MESSAGE = 0x1
NIF_ICON = 0x2
NIF_TIP = 0x4
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
SM_CXSCREEN = 0
SM_CYSCREEN = 1
SM_CXSMICON = 49
SM_CYSMICON = 50
SPI_GETWORKAREA = 0x0030
IDI_APPLICATION = 32512

MF_STRING = 0x0000
MF_CHECKED = 0x0008
MF_DISABLED = 0x0002
MF_GRAYED = 0x0001
MF_SEPARATOR = 0x0800
TPM_RETURNCMD = 0x0100
TPM_RIGHTBUTTON = 0x0002
TPM_NONOTIFY = 0x0080

DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWCP_DONOTROUND = 1
DWMWA_COLOR_NONE = 0xFFFFFFFE

LRESULT = ctypes.c_ssize_t
LONG_PTR = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
EnumWindowsProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.UINT),
        ("style", wt.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE),
        ("hIcon", wt.HICON),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HBRUSH),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
        ("hIconSm", wt.HICON),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("hWnd", wt.HWND),
        ("uID", wt.UINT),
        ("uFlags", wt.UINT),
        ("uCallbackMessage", wt.UINT),
        ("hIcon", wt.HICON),
        ("szTip", wt.WCHAR * 128),
        ("dwState", wt.DWORD),
        ("dwStateMask", wt.DWORD),
        ("szInfo", wt.WCHAR * 256),
        ("uVersion", wt.UINT),
        ("szInfoTitle", wt.WCHAR * 64),
        ("dwInfoFlags", wt.DWORD),
        ("guidItem", GUID),
        ("hBalloonIcon", wt.HICON),
    ]


def _proto(fn, restype, *argtypes):
    fn.restype = restype
    fn.argtypes = list(argtypes)


_proto(user32.GetWindowLongPtrW, LONG_PTR, wt.HWND, ctypes.c_int)
_proto(user32.SetWindowLongPtrW, LONG_PTR, wt.HWND, ctypes.c_int, LONG_PTR)
_proto(user32.SetLayeredWindowAttributes, wt.BOOL, wt.HWND, ctypes.c_uint32, ctypes.c_ubyte, ctypes.c_uint32)
_proto(user32.SetWindowPos, wt.BOOL, wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint)
_proto(user32.GetWindowRect, wt.BOOL, wt.HWND, ctypes.POINTER(wt.RECT))
_proto(user32.WindowFromPoint, wt.HWND, wt.POINT)
_proto(user32.GetAncestor, wt.HWND, wt.HWND, ctypes.c_uint)
_proto(user32.GetClassNameW, ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
_proto(user32.GetWindowTextLengthW, ctypes.c_int, wt.HWND)
_proto(user32.GetWindowTextW, ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
_proto(user32.IsWindowVisible, wt.BOOL, wt.HWND)
_proto(user32.IsWindow, wt.BOOL, wt.HWND)
_proto(user32.GetWindowThreadProcessId, wt.DWORD, wt.HWND, ctypes.POINTER(wt.DWORD))
_proto(user32.EnumWindows, wt.BOOL, EnumWindowsProc, wt.LPARAM)
_proto(user32.PostMessageW, wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
_proto(user32.ShowWindow, wt.BOOL, wt.HWND, ctypes.c_int)
_proto(user32.SetForegroundWindow, wt.BOOL, wt.HWND)
_proto(user32.GetForegroundWindow, wt.HWND)
_proto(user32.BringWindowToTop, wt.BOOL, wt.HWND)
_proto(user32.AttachThreadInput, wt.BOOL, wt.DWORD, wt.DWORD, wt.BOOL)
_proto(user32.SetFocus, wt.HWND, wt.HWND)
_proto(user32.GetSystemMetrics, ctypes.c_int, ctypes.c_int)
_proto(user32.SystemParametersInfoW, wt.BOOL, wt.UINT, wt.UINT, ctypes.c_void_p, wt.UINT)
_proto(user32.RegisterClassExW, wt.ATOM, ctypes.POINTER(WNDCLASSEXW))
_proto(user32.UnregisterClassW, wt.BOOL, wt.LPCWSTR, wt.HINSTANCE)
_proto(user32.CreateWindowExW, wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID)
_proto(user32.DestroyWindow, wt.BOOL, wt.HWND)
_proto(user32.DefWindowProcW, LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
_proto(user32.GetMessageW, wt.BOOL, ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT)
_proto(user32.TranslateMessage, wt.BOOL, ctypes.POINTER(wt.MSG))
_proto(user32.DispatchMessageW, LRESULT, ctypes.POINTER(wt.MSG))
_proto(user32.PostQuitMessage, None, ctypes.c_int)
_proto(user32.RegisterHotKey, wt.BOOL, wt.HWND, ctypes.c_int, wt.UINT, wt.UINT)
_proto(user32.UnregisterHotKey, wt.BOOL, wt.HWND, ctypes.c_int)
_proto(user32.GetCursorPos, wt.BOOL, ctypes.POINTER(wt.POINT))
_proto(user32.LoadImageW, wt.HANDLE, wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT)
_proto(user32.LoadIconW, wt.HICON, wt.HINSTANCE, ctypes.c_void_p)
_proto(user32.DestroyIcon, wt.BOOL, wt.HICON)
_proto(user32.CreatePopupMenu, wt.HMENU)
_proto(user32.AppendMenuW, wt.BOOL, wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR)
_proto(user32.TrackPopupMenu, ctypes.c_int, wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, ctypes.c_void_p)
_proto(user32.DestroyMenu, wt.BOOL, wt.HMENU)
_proto(shell32.Shell_NotifyIconW, wt.BOOL, wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW))
_proto(kernel32.GetModuleHandleW, wt.HMODULE, wt.LPCWSTR)
_proto(kernel32.GetCurrentThreadId, wt.DWORD)
_proto(dwmapi.DwmSetWindowAttribute, ctypes.c_long, wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD)

try:
    _proto(user32.SetProcessDpiAwarenessContext, wt.BOOL, ctypes.c_void_p)
except AttributeError:  # pragma: no cover - pre-Windows 10 1703
    user32.SetProcessDpiAwarenessContext = None


# --------------------------------------------------------------------------- #
#  Small Win32 helpers                                                        #
# --------------------------------------------------------------------------- #
def make_dpi_unaware():
    """Keep this process DPI-unaware so Win32 coordinates match the renderer's
    CSS pixel grid (Chromium is per-monitor DPI aware and scales itself)."""
    try:
        if user32.SetProcessDpiAwarenessContext:
            user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-1))  # DPI_AWARENESS_CONTEXT_UNAWARE
    except Exception:
        pass


def screen_size():
    return user32.GetSystemMetrics(SM_CXSCREEN), user32.GetSystemMetrics(SM_CYSCREEN)


def taskbar_gap_px():
    try:
        r = wt.RECT()
        if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(r), 0):
            _w, h = screen_size()
            return max(0, min(120, int(h - r.bottom)))
    except Exception:
        pass
    return 0


def get_style(hwnd):
    return int(user32.GetWindowLongPtrW(hwnd, GWL_STYLE)) & 0xFFFFFFFF


def get_exstyle(hwnd):
    return int(user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)) & 0xFFFFFFFF


def set_style(hwnd, value):
    user32.SetWindowLongPtrW(hwnd, GWL_STYLE, ctypes.c_ssize_t(value & 0xFFFFFFFF))


def set_exstyle(hwnd, value):
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ctypes.c_ssize_t(value & 0xFFFFFFFF))


def win_text(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 2)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def win_class(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def win_pid(hwnd):
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def win_rect(hwnd):
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (int(r.left), int(r.top), int(r.right), int(r.bottom))


def find_window_by_title(token):
    """Return the first visible top-level window whose title contains token."""
    found = []

    @EnumWindowsProc
    def _cb(hwnd, _lparam):
        try:
            if user32.IsWindowVisible(hwnd) and token in win_text(hwnd):
                found.append(hwnd)
                return False
        except Exception:
            pass
        return True

    user32.EnumWindows(_cb, 0)
    return found[0] if found else None


def point_hit(x, y):
    """What would receive a click at viewport coordinates (x, y)?"""
    p = wt.POINT(int(x), int(y))
    h = user32.WindowFromPoint(p)
    if not h:
        return {"hwnd": None, "class": None, "root": None, "root_class": None, "root_title": None, "root_pid": None}
    root = user32.GetAncestor(h, GA_ROOT)
    return {
        "hwnd": int(h),
        "class": win_class(h),
        "root": int(root) if root else None,
        "root_class": win_class(root) if root else None,
        "root_title": win_text(root) if root else None,
        "root_pid": win_pid(root) if root else None,
    }


def force_foreground(hwnd):
    """Bring hwnd to the foreground and give it keyboard focus."""
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    user32.ShowWindow(hwnd, SW_SHOW)
    if user32.GetForegroundWindow() == hwnd:
        return True
    fg = user32.GetForegroundWindow()
    cur = kernel32.GetCurrentThreadId()
    fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    tgt_tid = user32.GetWindowThreadProcessId(hwnd, None)
    attached = []
    for tid in {fg_tid, tgt_tid}:
        if tid and tid != cur and user32.AttachThreadInput(cur, tid, True):
            attached.append(tid)
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        user32.SetFocus(hwnd)
    finally:
        for tid in attached:
            user32.AttachThreadInput(cur, tid, False)
    return user32.GetForegroundWindow() == hwnd


def _set_window_z(hwnd, always_on_top, bounds=None, flags=0, rounds=6, delay=0.04):
    """Set the topmost state through SetWindowPos and verify it stuck.

    Chromium's window procedure occasionally rewrites/clears WS_EX_TOPMOST while
    its kiosk window is still settling, so a single SetWindowPos can report
    success without the style bit surviving. Retry until the bit matches (or
    the attempts run out) and report how many tries it took.
    """
    z = HWND_TOPMOST if always_on_top else HWND_NOTOPMOST
    ok, err = False, 0
    for attempt in range(1, max(1, int(rounds)) + 1):
        ctypes.set_last_error(0)
        if bounds is not None:
            x, y, w, h = bounds
            ok = bool(user32.SetWindowPos(hwnd, z, x, y, w, h, flags))
        else:
            ok = bool(user32.SetWindowPos(hwnd, z, 0, 0, 0, 0, flags))
        err = ctypes.get_last_error()
        if bool(get_exstyle(hwnd) & WS_EX_TOPMOST) == bool(always_on_top):
            return {"ok": ok, "error": err, "attempts": attempt, "topmost": bool(always_on_top)}
        if attempt < rounds:
            time.sleep(delay)
    return {"ok": ok, "error": err, "attempts": max(1, int(rounds)),
            "topmost": bool(get_exstyle(hwnd) & WS_EX_TOPMOST)}


def apply_overlay_style(hwnd, bounds, always_on_top=True, key=KEY_COLORREF):
    """Convert the kiosk Chromium window into a transparent layered overlay."""
    sw = get_style(hwnd)
    ew = get_exstyle(hwnd)
    style = sw & ~(WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU)
    style |= WS_POPUP | WS_VISIBLE | WS_CLIPCHILDREN | WS_CLIPSIBLINGS
    set_style(hwnd, style)
    ex = ew & ~(WS_EX_APPWINDOW | WS_EX_WINDOWEDGE | WS_EX_CLIENTEDGE | WS_EX_DLGMODALFRAME | WS_EX_STATICEDGE)
    ex |= WS_EX_LAYERED | WS_EX_TOOLWINDOW
    # WS_EX_TOPMOST is deliberately never written through SetWindowLongPtr:
    # Chromium's window procedure vetoes it there. Topmost is controlled only
    # by SetWindowPos(HWND_TOPMOST / HWND_NOTOPMOST) below.
    ex &= ~WS_EX_TOPMOST
    set_exstyle(hwnd, ex)
    ok_lwa = bool(user32.SetLayeredWindowAttributes(hwnd, key, 255, LWA_COLORKEY))
    err_lwa = ctypes.get_last_error()
    # Best-effort Windows 11 cosmetics: no rounded corners, no DWM border.
    try:
        pref = ctypes.c_int(DWMWCP_DONOTROUND)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(pref), ctypes.sizeof(pref))
        color = ctypes.c_uint32(DWMWA_COLOR_NONE)
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_BORDER_COLOR, ctypes.byref(color), ctypes.sizeof(color))
    except Exception:
        pass
    x, y, w, h = bounds
    # SWP_NOSENDCHANGING skips WM_WINDOWPOSCHANGING, where Chromium's window
    # procedure can rewrite hwndInsertAfter while its kiosk window settles.
    flags = SWP_FRAMECHANGED | SWP_SHOWWINDOW | SWP_NOSENDCHANGING
    ok_pos = bool(user32.SetWindowPos(hwnd, HWND_TOPMOST if always_on_top else HWND_NOTOPMOST,
                                      x, y, w, h, flags))
    err_pos = ctypes.get_last_error()
    # Second pass (non-activating) with verification + retries: Chromium may
    # drop WS_EX_TOPMOST for a moment right after the window first appears.
    z_result = _set_window_z(hwnd, always_on_top, bounds=(x, y, w, h),
                             flags=flags | SWP_NOACTIVATE, rounds=8, delay=0.05)
    return {
        "before_style": hex(sw), "after_style": hex(get_style(hwnd)),
        "before_exstyle": hex(ew), "after_exstyle": hex(get_exstyle(hwnd)),
        "lwa_ok": ok_lwa, "lwa_error": err_lwa, "pos_ok": ok_pos, "pos_error": err_pos,
        "z": z_result, "key_colorref": hex(key), "rect": win_rect(hwnd),
    }


# --------------------------------------------------------------------------- #
#  VEC1 loopback server extension (served from outside the sealed package)    #
# --------------------------------------------------------------------------- #
class OverlayHandler(vec1_app.Handler):
    """VEC1 Handler + the overlay page and /api/overlay/* endpoints.

    Stock VEC1 behaviour (Host guard, CSP/security headers, /api/health,
    /api/status, /api/electrons..., /api/shutdown) is inherited unchanged.
    Overlay POSTs use VEC1's own _guard_mutation(): same-origin Origin,
    JSON Content-Type and the per-launch X-VEC1-Token.
    """

    @property
    def shell(self):
        return self.server.overlay_shell

    def log_message(self, fmt, *args):
        # The renderer bridge polls /api/overlay/state 4x per second and posts
        # page-state 1x per second; don't flood the console with access logs.
        try:
            message = fmt % args
        except Exception:
            message = str(fmt)
        if "internal error" in message or os.environ.get("POLY_OVERLAY_DEBUG"):
            sys.stderr.write("[photon-overlay-http] " + message + "\n")
            sys.stderr.flush()

    def _overlay_headers(self, status, ctype, length):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), usb=(), serial=(), hid=(), clipboard-write=(self)")
        self.send_header("Content-Security-Policy", OVERLAY_CSP)
        self.end_headers()

    def _send_overlay_bytes(self, data, ctype):
        self._overlay_headers(200, ctype, len(data))
        if self.command != "HEAD":
            self.wfile.write(data)

    # ---- GET ------------------------------------------------------------
    def _get(self):
        p = urllib.parse.urlparse(self.path).path
        if p in ("/", "/overlay", "/overlay/"):
            return self._send_overlay_bytes(self.shell.overlay_html.encode("utf-8"), "text/html; charset=utf-8")
        if p == "/overlay-bridge.js":
            return self._send_overlay_bytes(self.shell.bridge_js, "text/javascript; charset=utf-8")
        if p == "/api/overlay/state":
            return self._json(self.shell.public_state())
        if p == "/vec1/":
            # Stock VEC1 reference dashboard (served with VEC1's own CSP; its
            # /app.js and /styles.css are served by the inherited _static).
            return vec1_app.Handler._static(self, "/")
        if p.startswith("/api/overlay/"):
            raise vec1_app.HttpError(404, "not found")
        return super()._get()

    # ---- POST -----------------------------------------------------------
    def _post(self):
        p = urllib.parse.urlparse(self.path).path
        if not p.startswith("/api/overlay/"):
            return super()._post()
        self._guard_mutation()
        body = self._read_json()
        if p == "/api/overlay/lock":
            if not isinstance(body.get("locked"), bool):
                raise ValueError("locked must be a boolean")
            self.shell.set_locked(body["locked"], source="renderer-api")
            return self._json(self.shell.public_state())
        if p == "/api/overlay/pin":
            if not isinstance(body.get("alwaysOnTop"), bool):
                raise ValueError("alwaysOnTop must be a boolean")
            self.shell.set_always_on_top(body["alwaysOnTop"], source="renderer-api")
            return self._json(self.shell.public_state())
        if p == "/api/overlay/hide":
            self.shell.hide(source="renderer-api")
            return self._json(self.shell.public_state())
        if p == "/api/overlay/focus":
            self.shell.focus_input(source="renderer-api")
            return self._json(self.shell.public_state())
        if p == "/api/overlay/quit":
            self._json({"ok": True, "detail": "shutting down"})
            self.shell.request_quit(source="renderer-api")
            return
        if p == "/api/overlay/hello":
            self.shell.record_page_report("hello", body)
            return self._json({"ok": True})
        if p == "/api/overlay/page-state":
            self.shell.record_page_report("page-state", body)
            return self._json({"ok": True})
        raise vec1_app.HttpError(404, "not found")


# --------------------------------------------------------------------------- #
#  Overlay shell controller                                                   #
# --------------------------------------------------------------------------- #
class PhotonOverlayShell:
    """Owns the VEC1 service/server, the Edge kiosk renderer and window state."""

    def __init__(self, preferred_port=0, smoke=False):
        self.preferred_port = int(preferred_port or 0)
        self.smoke = smoke
        self.lock = threading.RLock()
        self._window_lock = threading.RLock()
        self.lifecycle_lock = threading.Lock()
        self._shutdown_done = False
        self._started_at = time.time()

        self.service = None
        self.instance_lock = None
        self.server = None
        self.server_thread = None
        self.port = None
        self.url = None
        self.token = secrets.token_urlsafe(32)
        self.nonce = secrets.token_hex(5)
        self.window_title = f"{APP_NAME} [{self.nonce}]"
        self.taskbar_px = 0
        self.overlay_html = ""
        self.bridge_js = b""

        self.browser = None
        self.profile_dir = None
        self.edge_proc = None
        self._renderer_log = None
        self.hwnd = None
        self.renderer_pid = None
        self.win_info = {}
        self.style_info = {}
        self.ui = None

        self.state = {"alwaysOnTop": True, "locked": False, "visible": False}
        self.command_seq = 0
        self.last_command = None
        self.registered_hotkeys = []
        self.hotkey_failures = []
        self.page_hello = None
        self.page_state = {}
        self.renderer_ready = threading.Event()
        self.photon_release = {}
        self.electron_id = None
        self.tick = 0
        self.exit_code = 0
        self.logs = []

    # ---- logging ---------------------------------------------------------
    def log(self, message):
        line = f"[photon-overlay] {message}"
        self.logs.append(line)
        try:
            print(line, flush=True)
        except Exception:
            pass

    # ---- startup: lock + VEC1 service + server + renderer ---------------
    def _verify_release(self):
        report = verify_release(PHOTON_ROOT)
        if not report.get("ok"):
            print("REFUSED: Photon/VEC1 release integrity verification failed before startup.", file=sys.stderr)
            summary = {k: report.get(k) for k in ("errors", "missing", "unexpected", "mismatches", "symlinks")}
            print(json.dumps(summary, indent=2)[:6000], file=sys.stderr)
            raise SystemExit(4)
        self.photon_release = {
            "ok": True,
            "version": report.get("version"),
            "files_checked": report.get("files_checked"),
            "bytes_checked": report.get("bytes_checked"),
            "package_root": report.get("package_root"),
        }

    def _acquire_instance_lock(self):
        lock = SingleInstanceLock(PHOTON_ROOT / "VEC1" / "runtime_state" / ".vec1-shell.lock")
        try:
            lock.acquire()
        except InstanceLockError as exc:
            print(f"REFUSED: {exc}", file=sys.stderr)
            raise SystemExit(5)
        self.instance_lock = lock

    def _ensure_electron(self):
        existing = None
        for row in self.service.list_electrons():
            if row.get("name") == "PolyChat Overlay" and row.get("status") != "RETIRED":
                existing = row.get("electron_id")
                break
        if existing is None:
            state = self.service.create(name="PolyChat Overlay")
            existing = state["electron_id"]
        self.electron_id = existing

    def _log_event(self, event_type, payload):
        if not self.service or not self.electron_id:
            return
        try:
            with self.lock:
                self.tick += 1
                tick = self.tick
            self.service.ledger.append(self.electron_id, tick, event_type, payload)
        except Exception as exc:  # ledger trouble must never kill the overlay
            self.log(f"ledger append failed for {event_type}: {exc}")

    def _build_overlay_html(self):
        raw = OVERLAY_HTML.read_text(encoding="utf-8")
        title = html.escape(self.window_title)
        raw, n = re.subn(r"<title>.*?</title>", f"<title>{title}</title>", raw, count=1, flags=re.S)
        if n != 1:
            raise RuntimeError("app/index.html has no <title> element")
        inject = (
            f'<meta name="vec1-token" content="{self.token}">\n'
            f'<script src="/overlay-bridge.js"></script>\n'
            f'<style id="photon-overlay-vars">html[data-photon-overlay="1"]{{--photon-taskbar:{int(self.taskbar_px)}px}}</style>\n'
        )
        # The app contains literal "</head>" / "<body>" text inside a JavaScript
        # template string, so we must inject at the FIRST "</head>" (the real
        # end of the document head), never rfind().
        lower = raw.lower()
        idx = lower.find("</head>")
        body_idx = lower.find("<body")
        if idx < 0 or (body_idx >= 0 and idx > body_idx):
            raise RuntimeError("app/index.html has no document head end before <body>")
        served = raw[:idx] + inject + raw[idx:]
        if served.count('<script src="/overlay-bridge.js"></script>') != 1:
            raise RuntimeError("overlay bridge injection sanity check failed")
        return served

    def _start_http_server(self):
        ports = [self.preferred_port] if self.preferred_port else list(range(8765, 8795)) + [0]
        last_error = None
        server = None
        for port in ports:
            try:
                server = vec1_app.VECServer(("127.0.0.1", port), OverlayHandler, self.service, self.token)
                break
            except OSError as exc:
                last_error = exc
        if server is None:
            raise RuntimeError(f"no loopback port available for the Photon overlay server: {last_error}")
        server.overlay_shell = self
        self.server = server
        self.port = int(server.server_address[1])
        self.url = f"http://127.0.0.1:{self.port}/"
        self.server_thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.2}, name="photon-overlay-http", daemon=True
        )
        self.server_thread.start()

    def _find_browser(self):
        for env in ("PHOTON_BROWSER", "VEC1_BROWSER"):
            value = os.environ.get(env)
            if value and Path(value).is_file():
                return Path(value)
        for cand in vec1_app._browser_candidates():
            try:
                if Path(cand).is_file():
                    return Path(cand)
            except OSError:
                continue
        return None

    def _launch_renderer(self):
        browser = self._find_browser()
        if browser is None:
            raise RuntimeError(
                "No Edge/Chrome/Chromium executable found. Install Microsoft Edge or Google Chrome, "
                "or set PHOTON_BROWSER to the browser executable."
            )
        self.browser = browser
        self.profile_dir = self.service.state_root / "overlay_browser_profile"
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        args = [str(browser), f"--app={self.url}", f"--user-data-dir={self.profile_dir}", *EDGE_FLAGS]
        stderr_target = subprocess.DEVNULL
        if os.environ.get("POLY_OVERLAY_DEBUG"):
            args.append("--enable-logging=stderr")
            try:
                SMOKE_DIR.mkdir(parents=True, exist_ok=True)
                self._renderer_log = open(SMOKE_DIR / "renderer-stderr.log", "ab")
                stderr_target = self._renderer_log
            except OSError:
                stderr_target = subprocess.DEVNULL
        self.log(f"launching renderer {browser.name} (kiosk, isolated profile, software compositing)")
        self.edge_proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=stderr_target)

        # Find the window as soon as it exists (its <title> carries our nonce),
        # then immediately apply the layered style to keep the opaque flash short.
        deadline = time.time() + 45.0
        hwnd = None
        while time.time() < deadline:
            hwnd = find_window_by_title(self.nonce)
            if hwnd:
                break
            time.sleep(0.03)
        if not hwnd:
            raise RuntimeError(
                f"Chromium renderer window did not appear within 45s (browser={browser}, profile={self.profile_dir})."
            )

        self.hwnd = hwnd
        self.win_info = {
            "class": win_class(hwnd),
            "title": win_text(hwnd),
            "pid": win_pid(hwnd),
            "rect_before": list(win_rect(hwnd)),
            "style_before": hex(get_style(hwnd)),
            "exstyle_before": hex(get_exstyle(hwnd)),
        }
        self.renderer_pid = self.win_info["pid"] or (self.edge_proc.pid if self.edge_proc else None)
        sw, sh = screen_size()
        with self._window_lock:
            self.style_info = apply_overlay_style(hwnd, (0, 0, sw, sh), always_on_top=self.state["alwaysOnTop"])
            time.sleep(0.30)
            if (not (get_exstyle(hwnd) & WS_EX_LAYERED) or
                    bool(get_exstyle(hwnd) & WS_EX_TOPMOST) != bool(self.state["alwaysOnTop"])):
                # Chromium occasionally rewrites frame styles during its first paint.
                self.style_info = apply_overlay_style(hwnd, (0, 0, sw, sh), always_on_top=self.state["alwaysOnTop"])
                time.sleep(0.15)
            self.style_info["rect_after"] = list(win_rect(hwnd))
            self.style_info["style_final"] = hex(get_style(hwnd))
            self.style_info["exstyle_final"] = hex(get_exstyle(hwnd))
        with self.lock:
            self.state["visible"] = True
        self.log(f"renderer attached hwnd=0x{hwnd:X} pid={self.renderer_pid} rect={self.style_info['rect_after']} "
                 f"exstyle={self.style_info['exstyle_final']} z={self.style_info.get('z')}")
        self._log_event("overlay.started", {
            "renderer": "Edge/Chromium kiosk app window",
            "browser": str(browser),
            "hwnd": int(hwnd),
            "pid": self.renderer_pid,
            "url": self.url,
            "keyColor": list(KEY_RGB),
            "taskbarPx": self.taskbar_px,
            "vec1Version": VEC1_VERSION,
        })

    def prepare(self):
        make_dpi_unaware()
        self._verify_release()
        self._acquire_instance_lock()
        self.service = VECService(PHOTON_ROOT)
        self._ensure_electron()
        self.bridge_js = OVERLAY_BRIDGE_JS.read_bytes()
        self.taskbar_px = taskbar_gap_px()
        self.overlay_html = self._build_overlay_html()
        self._start_http_server()
        self.log(f"Photon/VEC1 v{VEC1_VERSION} control plane ready at {self.url} (ledger electron {self.electron_id})")
        self._launch_renderer()
        self._start_maintenance()

    # ---- window flag maintenance ----------------------------------------
    # Chromium re-applies parts of its own frame/z-order during startup and
    # can silently drop WS_EX_TOPMOST several seconds after the window appears.
    # A cheap keeper loop re-asserts the overlay style bits whenever they drift.
    def _start_maintenance(self):
        if os.environ.get("POLY_OVERLAY_NO_MAINT"):
            return

        def _loop():
            while not self._shutdown_done:
                try:
                    self._maintain_once()
                except Exception as exc:
                    self.log(f"window maintenance error: {exc!r}")
                time.sleep(0.35)
        threading.Thread(target=_loop, name="photon-overlay-window-keeper", daemon=True).start()

    def _maintain_once(self):
        with self._window_lock:
            with self.lock:
                hwnd = self.hwnd
                if not hwnd or self._shutdown_done:
                    return
                visible = self.state["visible"]
                top = self.state["alwaysOnTop"]
                locked = self.state["locked"]
            if not user32.IsWindow(hwnd):
                return
            st = get_style(hwnd)
            ex = get_exstyle(hwnd)
            want_style = st & ~(WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU)
            want_style |= WS_POPUP | WS_CLIPCHILDREN | WS_CLIPSIBLINGS | (WS_VISIBLE if visible else 0)
            want_ex = ex & ~(WS_EX_APPWINDOW | WS_EX_WINDOWEDGE | WS_EX_CLIENTEDGE | WS_EX_DLGMODALFRAME | WS_EX_STATICEDGE)
            want_ex |= WS_EX_LAYERED | WS_EX_TOOLWINDOW
            if locked:
                want_ex |= WS_EX_TRANSPARENT
            else:
                want_ex &= ~WS_EX_TRANSPARENT
            # Preserve the current TOPMOST bit in the SetWindowLongPtr write; the
            # desired topmost state is applied exclusively through SetWindowPos.
            want_ex = (want_ex & ~WS_EX_TOPMOST) | (ex & WS_EX_TOPMOST)
            topmost_now = bool(ex & WS_EX_TOPMOST)
            changed = False
            if want_style != st:
                set_style(hwnd, want_style)
                changed = True
            if want_ex != ex:
                set_exstyle(hwnd, want_ex)
                changed = True
            is_vis = bool(user32.IsWindowVisible(hwnd))
            if visible and not is_vis:
                user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
                changed = True
            elif not visible and is_vis:
                user32.ShowWindow(hwnd, SW_HIDE)
            if top != topmost_now:
                changed = True
            if changed:
                user32.SetLayeredWindowAttributes(hwnd, KEY_COLORREF, 255, LWA_COLORKEY)
                flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_NOSENDCHANGING
                if visible:
                    flags |= SWP_SHOWWINDOW
                result = _set_window_z(hwnd, top, None, flags, rounds=5, delay=0.05)
                final_ex = get_exstyle(hwnd)
                self.log(f"window flags re-asserted: style 0x{st:X}->0x{want_style:X} exstyle 0x{ex:X}->0x{final_ex:X} "
                         f"topmost {topmost_now}->{top} attempts={result.get('attempts')} ok={result.get('ok')}")

    # ---- window state / actions -----------------------------------------
    def _apply_window_flags(self):
        with self._window_lock:
            with self.lock:
                hwnd = self.hwnd
                top = self.state["alwaysOnTop"]
                locked = self.state["locked"]
                visible = self.state["visible"]
            if not hwnd or not user32.IsWindow(hwnd):
                return
            ex = get_exstyle(hwnd)
            want_ex = (ex & ~(WS_EX_TRANSPARENT | WS_EX_APPWINDOW)) | WS_EX_LAYERED | WS_EX_TOOLWINDOW
            if locked:
                want_ex |= WS_EX_TRANSPARENT
            # Keep the current TOPMOST bit; z-order is applied via SetWindowPos.
            want_ex = (want_ex & ~WS_EX_TOPMOST) | (ex & WS_EX_TOPMOST)
            if want_ex != ex:
                set_exstyle(hwnd, want_ex)
            flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_NOSENDCHANGING
            if visible:
                flags |= SWP_SHOWWINDOW
            result = _set_window_z(hwnd, top, None, flags, rounds=5, delay=0.05)
            final_ex = get_exstyle(hwnd)
            if bool(final_ex & WS_EX_TOPMOST) != bool(top) or not result.get("ok"):
                self.log(f"WARNING: window z-order update did not stick (top={top}, exstyle=0x{final_ex:X}, result={result})")

    def set_locked(self, flag, source="api"):
        flag = bool(flag)
        with self.lock:
            if self.state["locked"] == flag:
                return
            self.state["locked"] = flag
        self._apply_window_flags()
        self._log_event("overlay.lock", {"locked": flag, "source": source})

    def toggle_lock(self, source="hotkey"):
        self.set_locked(not self.public_state()["locked"], source=source)

    def set_always_on_top(self, flag, source="api"):
        flag = bool(flag)
        with self.lock:
            if self.state["alwaysOnTop"] == flag:
                return
            self.state["alwaysOnTop"] = flag
        self._apply_window_flags()
        self._log_event("overlay.pin", {"alwaysOnTop": flag, "source": source})

    def hide(self, source="api"):
        with self.lock:
            if not self.state["visible"]:
                return
            self.state["visible"] = False
            hwnd = self.hwnd
        if hwnd and user32.IsWindow(hwnd):
            user32.ShowWindow(hwnd, SW_HIDE)
        self._log_event("overlay.hide", {"source": source})

    def show(self, focus=True, source="api"):
        with self.lock:
            was_visible = self.state["visible"]
            self.state["visible"] = True
            hwnd = self.hwnd
        if not hwnd or not user32.IsWindow(hwnd):
            return
        user32.ShowWindow(hwnd, SW_SHOW)
        self._apply_window_flags()
        if focus:
            force_foreground(hwnd)
        if not was_visible:
            self._log_event("overlay.show", {"source": source})
        elif focus:
            self._log_event("overlay.summon", {"source": source})

    def toggle_visibility(self, source="hotkey"):
        with self.lock:
            visible = self.state["visible"]
            hwnd = self.hwnd
            foreground = bool(hwnd and user32.IsWindow(hwnd) and user32.GetForegroundWindow() == hwnd)
        if visible and foreground:
            self.hide(source=source)
        else:
            self.show(focus=True, source=source)

    def focus_input(self, source="api"):
        with self.lock:
            need_show = not self.state["visible"]
        if need_show:
            self.show(focus=False, source=source)
        hwnd = self.hwnd
        if hwnd and user32.IsWindow(hwnd):
            force_foreground(hwnd)
        with self.lock:
            self.command_seq += 1
            seq = self.command_seq
            self.last_command = "focus-input"
        self._log_event("overlay.focus_input", {"source": source, "commandSeq": seq})

    def record_page_report(self, kind, body):
        if not isinstance(body, dict):
            return
        with self.lock:
            if kind == "hello":
                self.page_hello = body
                self.renderer_ready.set()
            elif kind == "page-state":
                self.page_state = body

    # ---- state snapshot --------------------------------------------------
    def public_state(self):
        with self.lock:
            ledger_events = 0
            if self.service is not None:
                try:
                    ledger_events = int(self.service.ledger.health().get("events", 0))
                except Exception:
                    ledger_events = 0
            return {
                "isDesktop": True,
                "transport": "photon-vec1",
                "platform": "win32",
                "app": APP_NAME,
                "alwaysOnTop": self.state["alwaysOnTop"],
                "locked": self.state["locked"],
                "visible": self.state["visible"],
                "ignoreMouse": self.state["locked"],
                "hotkeys": dict(HOTKEYS),
                "registeredHotkeys": [dict(h) for h in self.registered_hotkeys],
                "hotkeyFailures": [dict(h) for h in self.hotkey_failures],
                "commandSeq": self.command_seq,
                "lastCommand": self.last_command,
                "vec1": {
                    "version": VEC1_VERSION,
                    "electronId": self.electron_id,
                    "ledgerEvents": ledger_events,
                    "url": self.url,
                    "dashboard": (self.url + "vec1/") if self.url else None,
                },
                "window": {
                    "hwnd": int(self.hwnd) if self.hwnd else None,
                    "pid": self.renderer_pid,
                    "title": self.window_title,
                    "browser": str(self.browser) if self.browser else None,
                    "taskbarPx": self.taskbar_px,
                    "keyColor": list(KEY_RGB),
                },
            }

    # ---- facts for diagnostics / smoke test ------------------------------
    def latest_page_state(self):
        with self.lock:
            return dict(self.page_state or {})

    def hello_state(self):
        with self.lock:
            return dict(self.page_hello or {})

    def window_facts(self):
        with self.lock:
            hwnd = self.hwnd
        if not hwnd or not user32.IsWindow(hwnd):
            return {"alive": False}
        ex = get_exstyle(hwnd)
        return {
            "alive": True,
            "hwnd": int(hwnd),
            "pid": win_pid(hwnd),
            "style": hex(get_style(hwnd)),
            "exstyle": hex(ex),
            "exstyle_bits": ex,
            "style_bits": get_style(hwnd),
            "rect": list(win_rect(hwnd)),
            "visible": bool(user32.IsWindowVisible(hwnd)),
            "foreground": bool(user32.GetForegroundWindow() == hwnd),
            "title": win_text(hwnd),
            "class": win_class(hwnd),
        }

    def hit_test(self, x, y):
        return point_hit(x, y)

    def screen(self):
        sw, sh = screen_size()
        return {"width": sw, "height": sh, "taskbarPx": self.taskbar_px, "dpiUnaware": True}

    def request_quit(self, source="api", code=None):
        if code is not None:
            self.exit_code = int(code)
        self._log_event("overlay.quit_requested", {"source": source})
        ui = self.ui
        alive = bool(ui is not None and ui.hwnd and user32.IsWindow(ui.hwnd))
        self.log(f"quit requested (source={source}, code={self.exit_code}, ui_alive={alive})")
        if alive:
            ctypes.set_last_error(0)
            ok = bool(user32.PostMessageW(ui.hwnd, WM_QUIT_APP, 0, 0))
            self.log(f"WM_QUIT_APP posted to 0x{int(ui.hwnd):X} ok={ok} err={ctypes.get_last_error()}")
            if not ok:
                threading.Thread(target=self._shutdown_and_exit_fallback, daemon=True).start()
        else:
            threading.Thread(target=self._shutdown_and_exit_fallback, daemon=True).start()

    def _shutdown_and_exit_fallback(self):
        self.shutdown()
        os._exit(self.exit_code)

    # ---- shutdown --------------------------------------------------------
    def shutdown(self):
        with self.lifecycle_lock:
            if self._shutdown_done:
                return
            self._shutdown_done = True
        self.log("shutting down overlay")
        try:
            self._log_event("overlay.stopped", {"uptimeSec": round(time.time() - self._started_at, 2)})
        except Exception:
            pass
        ui = self.ui
        if ui is not None:
            try:
                ui.destroy()
            except Exception as exc:
                self.log(f"tray/hotkey cleanup error: {exc}")
        hwnd = self.hwnd
        if hwnd and user32.IsWindow(hwnd):
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            deadline = time.time() + 2.0
            while time.time() < deadline and user32.IsWindow(hwnd):
                time.sleep(0.05)
        pids = set()
        if self.renderer_pid:
            pids.add(int(self.renderer_pid))
        if self.edge_proc is not None:
            pids.add(int(self.edge_proc.pid))
        for pid in pids:
            try:
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            except Exception:
                pass
        if self.server is not None:
            try:
                self.server.shutdown()
            except Exception:
                pass
            try:
                self.server.server_close()
            except Exception:
                pass
        if self.server_thread is not None:
            try:
                self.server_thread.join(timeout=3)
            except Exception:
                pass
        if self.instance_lock is not None:
            try:
                self.instance_lock.release()
            except Exception:
                pass
            self.instance_lock = None
        if self._renderer_log is not None:
            try:
                self._renderer_log.close()
            except Exception:
                pass
            self._renderer_log = None
        self.log("overlay stopped")


# --------------------------------------------------------------------------- #
#  Tray icon + global hotkeys (hidden Win32 message window)                   #
# --------------------------------------------------------------------------- #
class ShellUI:
    """Native tray icon + global hotkeys, driven by a hidden message window."""

    CLASS_NAME = "PolyChatPhotonOverlayUI"
    TRAY_ID = 1

    # (id, action, visible accelerator, modifiers, virtual-key)
    HOTKEYS = [
        (101, "toggleOverlay", HOTKEYS["toggleOverlay"], MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, 0x4F),  # O
        (102, "toggleLock", HOTKEYS["toggleLock"], MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, 0x4C),        # L
        (103, "focusInput", HOTKEYS["focusInput"], MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, 0x20),        # Space
    ]

    def __init__(self, shell: PhotonOverlayShell):
        self.shell = shell
        self.hwnd = None
        self.hinst = None
        self._wndproc_ref = None
        self._class_atom = 0
        self.registered_ids = []
        self.tray_added = False
        self.hicon = None
        self._owns_icon = False
        self._nid = None
        self.WM_TRAY = WM_APP + 1

    def start(self):
        hinst = kernel32.GetModuleHandleW(None)
        self.hinst = hinst
        self._wndproc_ref = WNDPROC(self._wndproc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.style = 0
        wc.lpfnWndProc = self._wndproc_ref
        wc.cbClsExtra = 0
        wc.cbWndExtra = 0
        wc.hInstance = hinst
        wc.hIcon = None
        wc.hCursor = None
        wc.hbrBackground = None
        wc.lpszMenuName = None
        wc.lpszClassName = self.CLASS_NAME
        wc.hIconSm = None
        atom = user32.RegisterClassExW(ctypes.byref(wc))
        if not atom:
            raise ctypes.WinError(ctypes.get_last_error())
        self._class_atom = atom
        hwnd = user32.CreateWindowExW(0, self.CLASS_NAME, "PolyChatOverlayUI", 0, 0, 0, 0, 0, None, None, hinst, None)
        if not hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        self.hwnd = hwnd

        registered, failures = [], []
        for hk_id, action, label, mods, vk in self.HOTKEYS:
            ok = bool(user32.RegisterHotKey(self.hwnd, hk_id, mods, vk))
            if ok:
                self.registered_ids.append(hk_id)
                registered.append({"action": action, "accelerator": label})
            else:
                failures.append({"action": action, "accelerator": label})
        with self.shell.lock:
            self.shell.registered_hotkeys = registered
            self.shell.hotkey_failures = failures
        if failures:
            self.shell.log("hotkey registration failures: " + ", ".join(f["accelerator"] for f in failures))
        self._add_tray_icon()
        self.shell.log(f"shell integration ready (tray={'on' if self.tray_added else 'off'}, hotkeys={len(registered)}/3)")

    # ---- tray icon -------------------------------------------------------
    def _tooltip(self):
        return ("PolyChat Studio Overlay (Photon/VEC1)\n"
                "Left-click: show/hide\n"
                "Ctrl+Shift+O show/hide | Ctrl+Shift+L lock | Ctrl+Shift+Space focus input")[:127]

    def _add_tray_icon(self):
        icon_path = ASSETS_DIR / "icon.ico"
        try:
            cx = user32.GetSystemMetrics(SM_CXSMICON) or 16
            cy = user32.GetSystemMetrics(SM_CYSMICON) or 16
            h = user32.LoadImageW(None, str(icon_path), IMAGE_ICON, cx, cy, LR_LOADFROMFILE)
            if h:
                self.hicon = h
                self._owns_icon = True
        except Exception:
            pass
        if not self.hicon:
            self.hicon = user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))
            self._owns_icon = False
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = self.TRAY_ID
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = self.WM_TRAY
        nid.hIcon = self.hicon
        nid.szTip = self._tooltip()
        self._nid = nid
        ok = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self._nid)))
        if not ok:
            time.sleep(0.5)
            ok = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self._nid)))
        self.tray_added = ok
        if not ok:
            self.shell.log(f"tray icon registration failed (winerr={ctypes.get_last_error()})")

    def _remove_tray_icon(self):
        if self.tray_added and self._nid is not None:
            try:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
            except Exception:
                pass
        self.tray_added = False
        if self._owns_icon and self.hicon:
            try:
                user32.DestroyIcon(self.hicon)
            except Exception:
                pass
        self._owns_icon = False
        self.hicon = None

    # ---- context menu ----------------------------------------------------
    def _show_menu(self):
        state = self.shell.public_state()
        menu = user32.CreatePopupMenu()
        if not menu:
            return
        try:
            def add(flags, item_id, text):
                user32.AppendMenuW(menu, flags, item_id, text)

            add(MF_STRING | MF_DISABLED | MF_GRAYED, 0, f"{APP_NAME} - Photon/VEC1 v{VEC1_VERSION}")
            add(MF_SEPARATOR, 0, None)
            add(MF_STRING, 1, "Hide overlay" if state["visible"] else "Show overlay")
            add(MF_STRING | (MF_CHECKED if state["alwaysOnTop"] else 0), 2, "Always on top")
            add(MF_STRING | (MF_CHECKED if state["locked"] else 0), 3, "Click-through lock (ignore mouse)")
            add(MF_STRING, 4, "Focus keyword input")
            add(MF_SEPARATOR, 0, None)
            add(MF_STRING | MF_DISABLED | MF_GRAYED, 0, "Ctrl+Shift+O show/hide   Ctrl+Shift+L lock")
            add(MF_STRING | MF_DISABLED | MF_GRAYED, 0, "Ctrl+Shift+Space focus input")
            add(MF_STRING | MF_DISABLED | MF_GRAYED, 0, f"VEC1 ledger: {state['vec1']['ledgerEvents']} events")
            add(MF_SEPARATOR, 0, None)
            add(MF_STRING, 5, "Quit PolyChat Overlay")
            pt = wt.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(self.hwnd)
            cmd = int(user32.TrackPopupMenu(
                menu, TPM_RETURNCMD | TPM_RIGHTBUTTON | TPM_NONOTIFY, pt.x, pt.y, 0, self.hwnd, None
            ))
            user32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        finally:
            user32.DestroyMenu(menu)
        if cmd == 1:
            self.shell.toggle_visibility(source="tray")
        elif cmd == 2:
            self.shell.set_always_on_top(not state["alwaysOnTop"], source="tray")
        elif cmd == 3:
            self.shell.set_locked(not state["locked"], source="tray")
        elif cmd == 4:
            self.shell.focus_input(source="tray")
        elif cmd == 5:
            self.shell.request_quit(source="tray")

    # ---- window procedure / message loop ---------------------------------
    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == self.WM_TRAY:
                event = int(lparam) & 0xFFFF
                if event == WM_LBUTTONUP:
                    self.shell.toggle_visibility(source="tray")
                elif event == WM_RBUTTONUP:
                    self._show_menu()
                return 0
            if msg == WM_HOTKEY:
                hk_id = int(wparam)
                if hk_id == 101:
                    self.shell.toggle_visibility(source="hotkey")
                elif hk_id == 102:
                    self.shell.toggle_lock(source="hotkey")
                elif hk_id == 103:
                    self.shell.focus_input(source="hotkey")
                return 0
            if msg == WM_QUIT_APP:
                self.shell.log("WM_QUIT_APP received by UI message window")
                self.shell.exit_code = int(self.shell.exit_code)
                self.shell.shutdown()
                user32.PostQuitMessage(0)
                return 0
            if msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                self._remove_tray_icon()
                user32.PostQuitMessage(0)
                return 0
        except Exception as exc:  # never let an exception unwind through a C callback
            self.shell.log(f"message window error (msg=0x{int(msg):X}): {exc!r}")
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def run(self):
        msg = wt.MSG()
        while True:
            ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if ret == 0 or ret == -1:
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def destroy(self):
        self._remove_tray_icon()
        hwnd = self.hwnd
        if hwnd and user32.IsWindow(hwnd):
            for hk_id in self.registered_ids:
                try:
                    user32.UnregisterHotKey(hwnd, hk_id)
                except Exception:
                    pass
            self.registered_ids = []
            user32.DestroyWindow(hwnd)
        self.hwnd = None


# --------------------------------------------------------------------------- #
#  Entry point                                                                #
# --------------------------------------------------------------------------- #
def _print_banner(shell: PhotonOverlayShell):
    print("", flush=True)
    print("  PolyChat Studio Overlay - Photon/VEC1 desktop shell", flush=True)
    print(f"  VEC1 v{VEC1_VERSION} control plane : {shell.url}", flush=True)
    print(f"  renderer                : {shell.browser.name} kiosk (isolated profile)", flush=True)
    print(f"  VEC1 dashboard          : {shell.url}vec1/", flush=True)
    print("  hotkeys : Ctrl+Shift+O show/hide | Ctrl+Shift+L click-through lock | Ctrl+Shift+Space focus input", flush=True)
    print("  tray    : left-click toggles visibility, right-click opens the menu (Quit lives there)", flush=True)
    print("  note    : empty pixels pass mouse clicks to the desktop; UI pixels capture them", flush=True)
    print("", flush=True)


def _start_watchdog_if_requested(shell: PhotonOverlayShell):
    """Diagnostic only: POLY_OVERLAY_WATCHDOG=<seconds> dumps every thread's
    stack to smoke/thread-dump.txt and force-exits if a run hangs."""
    raw = os.environ.get("POLY_OVERLAY_WATCHDOG", "").strip()
    if not raw:
        return
    try:
        seconds = max(3.0, float(raw))
    except ValueError:
        seconds = 15.0
    import faulthandler

    def _watch():
        time.sleep(seconds)
        dump = SMOKE_DIR / "thread-dump.txt"
        try:
            with dump.open("a", encoding="utf-8") as f:
                f.write(f"\n===== watchdog dump at {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
                faulthandler.dump_traceback(file=f, all_threads=True)
                try:
                    f.write("state=" + json.dumps(shell.public_state(), default=str)[:3000] + "\n")
                    ps = shell.latest_page_state() or {}
                    f.write("page_state=" + json.dumps(ps, default=str)[:3000] + "\n")
                except Exception as exc:
                    f.write(f"(state dump failed: {exc})\n")
            shell.log(f"watchdog: wrote thread dump to {dump}")
        except Exception as exc:
            shell.log(f"watchdog dump error: {exc}")
        time.sleep(0.5)
        for pid in {shell.renderer_pid, shell.edge_proc.pid if shell.edge_proc else None}:
            if pid:
                try:
                    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                except Exception:
                    pass
        os._exit(99)

    threading.Thread(target=_watch, name="photon-overlay-watchdog", daemon=True).start()


def main(argv=None):
    parser = argparse.ArgumentParser(description="PolyChat Studio Overlay - Photon/VEC1 desktop shell")
    parser.add_argument("--port", type=int, default=0, help="fixed loopback port for the overlay server (default: 8765-8794)")
    parser.add_argument("--smoke-test", action="store_true", help="run the automated overlay self-test and exit")
    ns = parser.parse_args(argv)

    if not (0 <= ns.port <= 65535):
        print("REFUSED: port out of range.", file=sys.stderr)
        return 2
    for path, what in ((OVERLAY_HTML, "app/index.html"), (OVERLAY_BRIDGE_JS, "overlay/vec1-bridge.js")):
        if not path.is_file():
            print(f"REFUSED: missing {what} ({path}).", file=sys.stderr)
            return 3

    shell = PhotonOverlayShell(preferred_port=ns.port, smoke=ns.smoke_test)
    ui = ShellUI(shell)
    exit_code = 0
    try:
        shell.prepare()
        shell.ui = ui
        ui.start()
        _print_banner(shell)
        if ns.smoke_test:
            SMOKE_DIR.mkdir(parents=True, exist_ok=True)
            _start_watchdog_if_requested(shell)
            from scripts.photon_smoke import run_smoke  # local helper module
            threading.Thread(target=run_smoke, args=(shell,), name="photon-overlay-smoke", daemon=True).start()
        ui.run()
        exit_code = int(shell.exit_code)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        if code not in (0, 4, 5):
            print(f"startup failed: {exc}", file=sys.stderr)
        shell.exit_code = code
        exit_code = code
    except KeyboardInterrupt:
        exit_code = 0
    except Exception as exc:
        print(f"OVERLAY STARTUP FAILED: {exc}", file=sys.stderr)
        shell.exit_code = 1
        exit_code = 1
    finally:
        try:
            shell.shutdown()
        except Exception as exc:
            print(f"shutdown warning: {exc}", file=sys.stderr)
        if ns.smoke_test and (SMOKE_DIR / "photon-overlay-smoke.json").is_file() and exit_code == 0:
            try:
                report = json.loads((SMOKE_DIR / "photon-overlay-smoke.json").read_text(encoding="utf-8"))
                if not report.get("ok"):
                    exit_code = 1
            except Exception:
                exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
