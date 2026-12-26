"""End-to-end smoke test for the Photon / VEC1 desktop overlay.

Launched by `python -B photon_overlay.py --smoke-test` in a worker thread while
the real overlay (Edge kiosk renderer + layered Win32 window + VEC1 loopback
server + tray/hotkey message window) is running. It exercises the real page in
the real renderer, the real HTTP guards, WindowFromPoint hit-testing, the
layered/topmost style bits, lock/pin/hide/show transitions and the VEC1 ledger,
then writes smoke/photon-overlay-smoke.json and asks the shell to quit.
"""
from __future__ import annotations

import http.client
import json
import re
import sys
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

WM_HOTKEY = 0x0312
WM_LBUTTONUP = 0x0202


def run_smoke(shell):
    mod = sys.modules[shell.__class__.__module__]
    smoke_dir = mod.SMOKE_DIR
    origin = f"http://127.0.0.1:{shell.port}"
    checks = []
    facts = {}
    started = time.time()
    report_path = smoke_dir / "photon-overlay-smoke.json"

    def check(cid, ok, detail=""):
        ok = bool(ok)
        checks.append({"id": cid, "ok": ok, "detail": str(detail)[:1500]})
        print(f"[smoke] {'PASS' if ok else 'FAIL'} {cid}" + (f": {detail}" if detail else ""), flush=True)
        return ok

    def get_json(path, timeout=8):
        req = urllib.request.Request(shell.url.rstrip("/") + path, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                return r.status, (json.loads(raw.decode("utf-8")) if raw else None), dict(r.headers)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                obj = json.loads(raw.decode("utf-8"))
            except Exception:
                obj = {"raw": raw.decode("utf-8", "replace")}
            return e.code, obj, dict(e.headers)

    def get_bytes(path, timeout=8):
        req = urllib.request.Request(shell.url.rstrip("/") + path, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def post_json(path, payload, token=None, origin_header=None, content_type="application/json", raw_body=None):
        headers = {"Content-Type": content_type}
        if token is not None:
            headers["X-VEC1-Token"] = token
        if origin_header is not None:
            headers["Origin"] = origin_header
        if raw_body is not None:
            data = raw_body if isinstance(raw_body, bytes) else raw_body.encode("utf-8")
        else:
            data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(shell.url.rstrip("/") + path, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                raw = r.read()
                return r.status, (json.loads(raw.decode("utf-8")) if raw else None), dict(r.headers)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                obj = json.loads(raw.decode("utf-8"))
            except Exception:
                obj = {"raw": raw.decode("utf-8", "replace")}
            return e.code, obj, dict(e.headers)

    def raw_request(method, path, headers=None, body=None, timeout=8):
        conn = http.client.HTTPConnection("127.0.0.1", shell.port, timeout=timeout)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            raw = resp.read()
            return resp.status, raw, {k.lower(): v for k, v in resp.getheaders()}
        finally:
            conn.close()

    def wait_until(fn, timeout, interval=0.12):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            try:
                last = fn()
                if last:
                    return True, last
            except Exception as exc:  # keep polling; caller records the outcome
                last = exc
            time.sleep(interval)
        return False, last

    def state():
        return get_json("/api/overlay/state")[1]

    def page_state():
        return shell.latest_page_state()

    def wait_page(pred, timeout=5.0):
        ok, val = wait_until(lambda: pred(page_state()) and page_state(), timeout, 0.15)
        return ok, (val if isinstance(val, dict) else page_state())

    def wait_facts(pred, timeout=3.0):
        ok, val = wait_until(lambda: pred(shell.window_facts()) and shell.window_facts(), timeout, 0.08)
        return ok, (val if isinstance(val, dict) else shell.window_facts())

    def scaled(point):
        sx = facts["screen"]["width"] / float(facts["viewport"]["w"])
        sy = facts["screen"]["height"] / float(facts["viewport"]["h"])
        return int(round(point["x"] * sx)), int(round(point["y"] * sy))

    try:
        smoke_dir.mkdir(parents=True, exist_ok=True)
        token = shell.token
        u = shell.ui
        ui_hwnd = u.hwnd if u is not None else None
        facts["hints"] = {
            "url": shell.url,
            "token_present": bool(token),
            "electron_id": shell.electron_id,
            "edge_flags": list(mod.EDGE_FLAGS),
        }

        # ------------------------------------------------------------------ #
        # 1. Loopback server: page, bridge, VEC1 inheritance, guards          #
        # ------------------------------------------------------------------ #
        status, body, headers = get_bytes("/")
        html_text = body.decode("utf-8", "replace")
        h_lower = {k.lower(): v for k, v in headers.items()}
        check("http.page.status", status == 200, f"status={status} bytes={len(body)}")
        check("http.page.content_type", "text/html" in h_lower.get("content-type", ""), h_lower.get("content-type"))
        csp = h_lower.get("content-security-policy", "")
        check("http.page.security_headers",
              "default-src 'self'" in csp and h_lower.get("x-frame-options") == "DENY"
              and h_lower.get("referrer-policy") == "no-referrer"
              and h_lower.get("cache-control") == "no-store",
              f"csp={csp[:120]} xfo={h_lower.get('x-frame-options')} cache={h_lower.get('cache-control')}")
        check("http.page.injected_bridge",
              '<meta name="vec1-token"' in html_text and '<script src="/overlay-bridge.js"></script>' in html_text
              and shell.nonce in html_text and '--photon-taskbar' in html_text,
              f"token_meta={'<meta name=\"vec1-token\"' in html_text} nonce_in_title={shell.nonce in html_text}")
        check("http.page.original_app_intact",
              "handleStep1ChatSubmit('bookings rooms guests sql api')" in html_text
              and "DESKTOP OVERLAY BRIDGE" in html_text
              and 'id="polyControls"' in html_text,
              f"html_bytes={len(html_text)}")

        status, bridge_body, headers_b = get_bytes("/overlay-bridge.js")
        check("http.bridge.status_body",
              status == 200 and bridge_body == shell.bridge_js
              and "text/javascript" in {k.lower(): v for k, v in headers_b.items()}.get("content-type", ""),
              f"status={status} bytes={len(bridge_body)} exact={bridge_body == shell.bridge_js}")

        status, health, _ = get_json("/api/health")
        check("http.vec1.health", status == 200 and health.get("ok") is True
              and health.get("version") == shell.photon_release.get("version"),
              f"status={status} health={health}")

        status, st, _ = get_json("/api/overlay/state")
        facts["initial_state"] = st
        check("http.state.get",
              status == 200 and st.get("transport") == "photon-vec1" and st.get("isDesktop") is True
              and st.get("alwaysOnTop") is True and st.get("locked") is False and st.get("visible") is True
              and st.get("ignoreMouse") is False and isinstance(st.get("hotkeys"), dict)
              and len(st.get("hotkeys", {})) == 3,
              f"status={status} transport={st.get('transport')} alwaysOnTop={st.get('alwaysOnTop')} "
              f"locked={st.get('locked')} visible={st.get('visible')} hotkeys={st.get('hotkeys')}")

        status, raw, _ = raw_request("GET", "/api/overlay/state", headers={"Host": "evil.example"})
        check("guard.host_421", status == 421, f"status={status} body={raw[:160]!r}")

        status, raw, _ = raw_request("POST", "/api/overlay/lock", headers={"Content-Type": "application/json"}, body=b'{"locked": true}')
        check("guard.token_required", status == 403, f"status={status} body={raw[:160]!r}")

        status, obj, _ = post_json("/api/overlay/lock", {"locked": True}, token=token, origin_header="http://evil.example")
        check("guard.origin_refused", status == 403, f"status={status} body={str(obj)[:160]}")

        status, obj, _ = post_json("/api/overlay/lock", {"locked": True}, token=token, origin_header=origin, content_type="text/plain")
        check("guard.content_type_415", status == 415, f"status={status} body={str(obj)[:160]}")

        status, obj, _ = post_json("/api/overlay/lock", {"locked": "yes"}, token=token, origin_header=origin)
        check("api.lock.boolean_validation", status == 400, f"status={status} body={str(obj)[:160]}")

        status, obj, _ = post_json("/api/overlay/lock", None, token=token, origin_header=origin, raw_body="[]")
        check("api.body.object_validation", status == 400, f"status={status} body={str(obj)[:160]}")

        status, obj, _ = get_json("/api/overlay/lock")
        check("api.get_on_mutation_404", status == 404, f"status={status} body={str(obj)[:120]}")

        status, body, _ = get_bytes("/vec1/")
        vec1_text = body.decode("utf-8", "replace")
        check("http.vec1.dashboard",
              status == 200 and "Electron Substitute" in vec1_text and "__VEC1_SESSION_TOKEN__" not in vec1_text
              and token in vec1_text,
              f"status={status} bytes={len(body)} token_substituted={token in vec1_text}")
        status, body, _ = get_bytes("/styles.css")
        check("http.vec1.stylesheet", status == 200 and len(body) > 100, f"status={status} bytes={len(body)}")

        # ------------------------------------------------------------------ #
        # 2. Renderer boot + page state                                       #
        # ------------------------------------------------------------------ #
        import os
        hello_timeout = float(os.environ.get("POLY_SMOKE_HELLO_TIMEOUT", "30"))
        ready = shell.renderer_ready.wait(hello_timeout)
        hello = shell.hello_state()
        facts["hello"] = hello
        check("renderer.hello_received", ready and bool(hello), f"ready={ready} keys={sorted(hello)[:12]}")
        if not (ready and hello):
            wf_early = shell.window_facts()
            facts["window"] = wf_early
            ex_early = wf_early.get("exstyle_bits", 0)
            st_early = wf_early.get("style_bits", 0)
            check("window.alive_and_class", wf_early.get("alive") and "Chrome" in str(wf_early.get("class")),
                  f"alive={wf_early.get('alive')} class={wf_early.get('class')} pid={wf_early.get('pid')}")
            check("window.frameless_style",
                  (st_early & mod.WS_CAPTION) == 0 and (st_early & mod.WS_THICKFRAME) == 0
                  and (st_early & mod.WS_POPUP) != 0,
                  f"style={wf_early.get('style')}")
            check("window.layered_topmost",
                  (ex_early & mod.WS_EX_LAYERED) != 0 and (ex_early & mod.WS_EX_TOPMOST) != 0
                  and (ex_early & mod.WS_EX_TRANSPARENT) == 0,
                  f"exstyle={wf_early.get('exstyle')}")
            raise RuntimeError("renderer bridge never reported hello; page-state checks skipped")
        check("renderer.hello.identity",
              hello.get("href", "").startswith(shell.url) and hello.get("title") == shell.window_title
              and hello.get("photonOverlay") == "1" and hello.get("desktop") == "1"
              and hello.get("controls") is True,
              f"href={hello.get('href')} title={hello.get('title')} photonOverlay={hello.get('photonOverlay')} "
              f"desktop={hello.get('desktop')} controls={hello.get('controls')}")
        viewport = hello.get("viewport") or {}
        check("renderer.viewport",
              isinstance(viewport.get("w"), int) and viewport["w"] >= 800
              and isinstance(viewport.get("h"), int) and viewport["h"] >= 600,
              f"viewport={viewport}")

        ok_boot, ps = wait_page(
            lambda p: p.get("msgs", 0) >= 2 and p.get("pills", 0) >= 1
            and bool(re.search(r"Pass\s+\d+", p.get("loopText", ""))),
            timeout=12.0,
        )
        facts["page_boot"] = {
            "msgs": ps.get("msgs"), "userMsgs": ps.get("userMsgs"), "assistantMsgs": ps.get("assistantMsgs"),
            "pills": ps.get("pills"), "loopText": ps.get("loopText"), "desktop": ps.get("desktop"),
            "photonOverlay": ps.get("photonOverlay"), "controls": ps.get("controls"),
            "pinText": ps.get("pinText"), "lockText": ps.get("lockText"), "lock": ps.get("lock"),
            "passthrough": ps.get("passthrough"), "ideOpen": ps.get("ideOpen"), "active": ps.get("active"),
        }
        check("renderer.page_booted", ok_boot, f"msgs={ps.get('msgs')} pills={ps.get('pills')} loop={ps.get('loopText')!r}")
        check("renderer.page.datasets",
              ps.get("photonOverlay") == "1" and ps.get("desktop") == "1" and ps.get("controls") is True
              and ps.get("lock") == "0",
              f"photonOverlay={ps.get('photonOverlay')} desktop={ps.get('desktop')} controls={ps.get('controls')} lock={ps.get('lock')}")
        check("renderer.controls.initial_labels",
              ps.get("pinText") == "\u25cf Pinned" and ps.get("lockText") == "Click-through lock: OFF",
              f"pin={ps.get('pinText')!r} lock={ps.get('lockText')!r}")

        screen = shell.screen()
        vp = ps.get("viewport") or viewport
        facts["screen"] = screen
        facts["viewport"] = vp
        sx = screen["width"] / float(vp["w"])
        sy = screen["height"] / float(vp["h"])
        check("renderer.viewport_scaled",
              abs(sx - sy) <= 0.02 and sx > 0.5,
              f"screen={screen['width']}x{screen['height']} viewport={vp['w']}x{vp['h']} dpr={vp.get('dpr')} scale={sx:.4f}/{sy:.4f}")

        # ------------------------------------------------------------------ #
        # 3. Window: style bits, layered key, topmost, geometry               #
        # ------------------------------------------------------------------ #
        wf = shell.window_facts()
        facts["window"] = wf
        check("window.alive_and_class", wf.get("alive") and wf.get("class") == "Chrome_WidgetWin_1",
              f"alive={wf.get('alive')} class={wf.get('class')} pid={wf.get('pid')}")
        check("window.title", wf.get("title") == shell.window_title, f"title={wf.get('title')!r}")
        style_bits = wf.get("style_bits", 0)
        ex_bits = wf.get("exstyle_bits", 0)
        check("window.frameless_style",
              (style_bits & mod.WS_CAPTION) == 0 and (style_bits & mod.WS_THICKFRAME) == 0
              and (style_bits & mod.WS_POPUP) != 0 and (style_bits & mod.WS_VISIBLE) != 0,
              f"style={wf.get('style')} has_caption={bool(style_bits & mod.WS_CAPTION)} "
              f"has_thickframe={bool(style_bits & mod.WS_THICKFRAME)} popup={bool(style_bits & mod.WS_POPUP)}")
        check("window.layered_topmost",
              (ex_bits & mod.WS_EX_LAYERED) != 0 and (ex_bits & mod.WS_EX_TOPMOST) != 0
              and (ex_bits & mod.WS_EX_TOOLWINDOW) != 0 and (ex_bits & mod.WS_EX_TRANSPARENT) == 0
              and (ex_bits & mod.WS_EX_APPWINDOW) == 0 and (ex_bits & mod.WS_EX_WINDOWEDGE) == 0,
              f"exstyle={wf.get('exstyle')} layered={bool(ex_bits & mod.WS_EX_LAYERED)} topmost={bool(ex_bits & mod.WS_EX_TOPMOST)} "
              f"transparent={bool(ex_bits & mod.WS_EX_TRANSPARENT)} appwindow={bool(ex_bits & mod.WS_EX_APPWINDOW)}")
        rect = wf.get("rect") or [0, 0, 0, 0]
        check("window.fullscreen_bounds",
              rect[0] == 0 and rect[1] == 0 and rect[2] - rect[0] == screen["width"] and rect[3] - rect[1] == screen["height"],
              f"rect={rect} screen={screen['width']}x{screen['height']}")
        check("window.visible", wf.get("visible") is True, f"visible={wf.get('visible')} foreground={wf.get('foreground')}")
        check("window.taskbar_gap", isinstance(screen.get("taskbarPx"), int) and 0 <= screen["taskbarPx"] <= 120,
              f"taskbarPx={screen.get('taskbarPx')}")

        # ------------------------------------------------------------------ #
        # 4. Colour-key hit testing: UI captures, empty pixels pass through   #
        # ------------------------------------------------------------------ #
        points = ps.get("points") or {}
        facts["points"] = points
        hwnd = wf["hwnd"]

        def hit(name):
            pt = points.get(name)
            if not pt:
                return {"error": f"missing point {name}"}
            px, py = scaled(pt)
            h = shell.hit_test(px, py)
            h["physical"] = [px, py]
            return h

        hits = {name: hit(name) for name in ("dock", "bubble", "pin", "empty")}
        facts["hits_unlocked"] = hits
        for name in ("dock", "bubble", "pin"):
            h = hits[name]
            check(f"hit.ui.{name}",
                  h.get("root") == hwnd,
                  f"viewport={points.get(name)} physical={h.get('physical')} root_is_overlay={h.get('root') == hwnd} "
                  f"class={h.get('class')} root_class={h.get('root_class')}")
        he = hits["empty"]
        check("hit.empty.passthrough",
              he.get("error") is None and he.get("root") != hwnd and he.get("root_pid") != wf.get("pid"),
              f"viewport={points.get('empty')} physical={he.get('physical')} root_is_overlay={he.get('root') == hwnd} "
              f"root_class={he.get('root_class')} root_pid={he.get('root_pid')} overlay_pid={wf.get('pid')}")

        # ------------------------------------------------------------------ #
        # 5. Click-through lock (API + page UI + Win32 WS_EX_TRANSPARENT)     #
        # ------------------------------------------------------------------ #
        seq_before_lock = state().get("commandSeq")
        status, obj, _ = post_json("/api/overlay/lock", {"locked": True}, token=token, origin_header=origin)
        check("api.lock.on", status == 200 and obj.get("locked") is True and obj.get("ignoreMouse") is True,
              f"status={status} locked={obj.get('locked') if isinstance(obj, dict) else obj} "
              f"ignoreMouse={obj.get('ignoreMouse') if isinstance(obj, dict) else None}")
        ok_tr, wf_tr = wait_facts(lambda f: (f.get("exstyle_bits", 0) & mod.WS_EX_TRANSPARENT) != 0 and f)
        facts["window_locked"] = wf_tr
        check("lock.win32_transparent_bit_set", ok_tr, f"exstyle={wf_tr.get('exstyle')}")
        h_lock = hit("dock")
        h_lock_pin = hit("pin")
        facts["hits_locked"] = {"dock": h_lock, "pin": h_lock_pin}
        check("lock.hit.dock_passes_through", h_lock.get("root") != hwnd,
              f"physical={h_lock.get('physical')} root_is_overlay={h_lock.get('root') == hwnd} root_class={h_lock.get('root_class')}")
        check("lock.hit.pin_passes_through", h_lock_pin.get("root") != hwnd,
              f"physical={h_lock_pin.get('physical')} root_is_overlay={h_lock_pin.get('root') == hwnd} root_class={h_lock_pin.get('root_class')}")
        ok_ps, ps = wait_page(lambda p: p.get("lock") == "1" and p.get("lockText") == "Click-through lock: ON", timeout=5.0)
        check("lock.page_ui_reflects_lock", ok_ps, f"lock={ps.get('lock')} lockText={ps.get('lockText')!r}")
        check("lock.hotkey_state_unchanged", state().get("commandSeq") == seq_before_lock and state().get("locked") is True,
              f"commandSeq {seq_before_lock} -> {state().get('commandSeq')}")

        status, obj, _ = post_json("/api/overlay/lock", {"locked": False}, token=token, origin_header=origin)
        check("api.lock.off", status == 200 and obj.get("locked") is False and obj.get("ignoreMouse") is False,
              f"status={status} locked={obj.get('locked') if isinstance(obj, dict) else obj}")
        ok_un, wf_un = wait_facts(lambda f: (f.get("exstyle_bits", 0) & mod.WS_EX_TRANSPARENT) == 0 and f)
        check("lock.win32_transparent_bit_cleared", ok_un, f"exstyle={wf_un.get('exstyle')}")
        h_dock = hit("dock")
        check("unlock.hit.dock_captures", h_dock.get("root") == hwnd,
              f"root_is_overlay={h_dock.get('root') == hwnd} class={h_dock.get('class')}")
        ok_ps, ps = wait_page(lambda p: p.get("lock") == "0" and p.get("lockText") == "Click-through lock: OFF", timeout=5.0)
        check("unlock.page_ui_reflects_unlock", ok_ps, f"lock={ps.get('lock')} lockText={ps.get('lockText')!r}")

        # ------------------------------------------------------------------ #
        # 6. Always on top toggle (pin)                                       #
        # ------------------------------------------------------------------ #
        status, obj, _ = post_json("/api/overlay/pin", {"alwaysOnTop": False}, token=token, origin_header=origin)
        check("api.pin.off", status == 200 and obj.get("alwaysOnTop") is False,
              f"status={status} alwaysOnTop={obj.get('alwaysOnTop') if isinstance(obj, dict) else obj}")
        ok_pin_off, wf_pin_off = wait_facts(lambda f: (f.get("exstyle_bits", 0) & mod.WS_EX_TOPMOST) == 0 and f)
        facts["window_unpinned"] = {"exstyle": wf_pin_off.get("exstyle"), "style": wf_pin_off.get("style")}
        check("pin.win32_topmost_cleared", ok_pin_off,
              f"exstyle={wf_pin_off.get('exstyle')} topmost={bool(wf_pin_off.get('exstyle_bits', 0) & mod.WS_EX_TOPMOST)}")
        ok_ps, ps = wait_page(lambda p: p.get("pinText") == "\u25cb Floating", timeout=5.0)
        check("pin.page_ui_floating", ok_ps, f"pinText={ps.get('pinText')!r}")

        status, obj, _ = post_json("/api/overlay/pin", {"alwaysOnTop": True}, token=token, origin_header=origin)
        check("api.pin.on", status == 200 and obj.get("alwaysOnTop") is True,
              f"status={status} alwaysOnTop={obj.get('alwaysOnTop') if isinstance(obj, dict) else obj}")
        ok_pin_on, wf_pin_on = wait_facts(lambda f: (f.get("exstyle_bits", 0) & mod.WS_EX_TOPMOST) != 0 and f)
        check("pin.win32_topmost_set", ok_pin_on,
              f"exstyle={wf_pin_on.get('exstyle')} topmost={bool(wf_pin_on.get('exstyle_bits', 0) & mod.WS_EX_TOPMOST)}")
        ok_ps, ps = wait_page(lambda p: p.get("pinText") == "\u25cf Pinned", timeout=5.0)
        check("pin.page_ui_pinned", ok_ps, f"pinText={ps.get('pinText')!r}")

        # ------------------------------------------------------------------ #
        # 7. Tray icon + global hotkey registration                           #
        # ------------------------------------------------------------------ #
        st = state()
        reg = st.get("registeredHotkeys") or []
        fails = st.get("hotkeyFailures") or []
        facts["hotkeys"] = {"registered": reg, "failures": fails, "declared": st.get("hotkeys")}
        check("hotkeys.registered",
              len(reg) == 3 and not fails
              and {r.get("action") for r in reg} == {"toggleOverlay", "toggleLock", "focusInput"}
              and {r.get("accelerator") for r in reg} == set(st.get("hotkeys", {}).values()),
              f"registered={reg} failures={fails}")
        check("tray.icon_added", shell.ui is not None and shell.ui.tray_added is True,
              f"tray_added={getattr(shell.ui, 'tray_added', None)}")
        check("ui.message_window", bool(ui_hwnd) and bool(mod.user32.IsWindow(ui_hwnd)), f"ui_hwnd=0x{ui_hwnd:X}" if ui_hwnd else "no hwnd")

        # ------------------------------------------------------------------ #
        # 8. Focus keyword input command (renderer command queue)             #
        # ------------------------------------------------------------------ #
        ps_before = page_state()
        active_before = ps_before.get("active")
        st_before = state()
        seq0 = st_before.get("commandSeq", 0)
        status, obj, _ = post_json("/api/overlay/focus", {}, token=token, origin_header=origin)
        facts["focus"] = {"active_before": active_before, "http_status": status, "state": obj}
        check("api.focus.command_queued",
              status == 200 and obj.get("commandSeq") == seq0 + 1 and obj.get("lastCommand") == "focus-input",
              f"status={status} commandSeq={obj.get('commandSeq') if isinstance(obj, dict) else obj} "
              f"lastCommand={obj.get('lastCommand') if isinstance(obj, dict) else None}")
        ok_active, ps_after = wait_page(lambda p: p.get("active") == "chatInput", timeout=5.0)
        facts["focus"]["page_state_active"] = ps_after.get("active")
        check("focus.page_input_active", ok_active, f"active_before={active_before!r} active_after={ps_after.get('active')!r}")
        ok_fg, wf_fg = wait_facts(lambda f: f.get("foreground") is True and f, timeout=2.5)
        check("focus.window_foreground", ok_fg, f"foreground={wf_fg.get('foreground')}")

        # ------------------------------------------------------------------ #
        # 9. Hide / show: HTTP hide, hotkey show, tray toggle, hotkey lock    #
        # ------------------------------------------------------------------ #
        status, obj, _ = post_json("/api/overlay/hide", {}, token=token, origin_header=origin)
        check("api.hide", status == 200 and obj.get("visible") is False,
              f"status={status} visible={obj.get('visible') if isinstance(obj, dict) else obj}")
        ok_hid, wf_hid = wait_facts(lambda f: f.get("visible") is False and f, timeout=2.5)
        check("hide.win32_not_visible", ok_hid, f"visible={wf_hid.get('visible')}")
        h_hidden = hit("dock")
        check("hide.hit_passes_through", h_hidden.get("root") != hwnd,
              f"root_is_overlay={h_hidden.get('root') == hwnd} root_class={h_hidden.get('root_class')}")

        mod.user32.PostMessageW(ui_hwnd, WM_HOTKEY, 101, 0)
        ok_show, wf_show = wait_facts(lambda f: f.get("visible") is True and f, timeout=3.0)
        check("hotkey.toggle_overlay.show", ok_show and state().get("visible") is True,
              f"visible={wf_show.get('visible')} state_visible={state().get('visible')} foreground={wf_show.get('foreground')}")
        h_shown = hit("dock")
        check("show.hit.dock_captures", h_shown.get("root") == hwnd, f"root_is_overlay={h_shown.get('root') == hwnd}")
        ok_fg2, wf_fg2 = wait_facts(lambda f: f.get("foreground") is True and f, timeout=2.5)
        check("show.window_foreground", ok_fg2, f"foreground={wf_fg2.get('foreground')}")

        # Hotkey lock toggle (and unlock again)
        mod.user32.PostMessageW(ui_hwnd, WM_HOTKEY, 102, 0)
        ok_lk, wf_lk = wait_facts(lambda f: (f.get("exstyle_bits", 0) & mod.WS_EX_TRANSPARENT) != 0 and f, timeout=2.5)
        check("hotkey.toggle_lock.on", ok_lk and state().get("locked") is True,
              f"exstyle={wf_lk.get('exstyle')} state_locked={state().get('locked')}")
        mod.user32.PostMessageW(ui_hwnd, WM_HOTKEY, 102, 0)
        ok_ulk, wf_ulk = wait_facts(lambda f: (f.get("exstyle_bits", 0) & mod.WS_EX_TRANSPARENT) == 0 and f, timeout=2.5)
        check("hotkey.toggle_lock.off", ok_ulk and state().get("locked") is False,
              f"exstyle={wf_ulk.get('exstyle')} state_locked={state().get('locked')}")

        # Tray left-click toggles visibility
        status, obj, _ = post_json("/api/overlay/hide", {}, token=token, origin_header=origin)
        ok_hid2, wf_hid2 = wait_facts(lambda f: f.get("visible") is False and f, timeout=2.5)
        check("hide.second", status == 200 and ok_hid2, f"visible={wf_hid2.get('visible')}")
        mod.user32.PostMessageW(ui_hwnd, u.WM_TRAY, u.TRAY_ID, WM_LBUTTONUP)
        ok_tray, wf_tray = wait_facts(lambda f: f.get("visible") is True and f, timeout=3.0)
        check("tray.left_click_shows", ok_tray and state().get("visible") is True,
              f"visible={wf_tray.get('visible')} state_visible={state().get('visible')}")

        # Hotkey hide (only when the overlay owns the foreground, which is the
        # path that hides; otherwise the hotkey correctly raises it instead).
        wf_now = shell.window_facts()
        if wf_now.get("foreground"):
            mod.user32.PostMessageW(ui_hwnd, WM_HOTKEY, 101, 0)
            ok_hk_hide, wf_hk_hide = wait_facts(lambda f: f.get("visible") is False and f, timeout=2.5)
            check("hotkey.toggle_overlay.hide_when_foreground", ok_hk_hide, f"visible={wf_hk_hide.get('visible')}")
            mod.user32.PostMessageW(ui_hwnd, WM_HOTKEY, 101, 0)
            ok_hk_show, wf_hk_show = wait_facts(lambda f: f.get("visible") is True and f, timeout=3.0)
            check("hotkey.toggle_overlay.re-show", ok_hk_show, f"visible={wf_hk_show.get('visible')}")
        else:
            check("hotkey.toggle_overlay.hide_when_foreground", True, "skipped: overlay did not hold foreground")

        # ------------------------------------------------------------------ #
        # 10. VEC1 ledger + electron + final release integrity                #
        # ------------------------------------------------------------------ #
        status, events_obj, _ = get_json("/api/events?limit=500")
        events = events_obj.get("events", []) if isinstance(events_obj, dict) else []
        ours = [e for e in events if e.get("electron_id") == shell.electron_id]
        types = [e.get("event_type") for e in ours]
        facts["ledger"] = {"total_tail": len(events), "ours": len(ours), "types": types[-24:]}
        expected_types = {"overlay.started", "overlay.lock", "overlay.pin", "overlay.hide", "overlay.show", "overlay.focus_input"}
        check("vec1.ledger.events",
              status == 200 and expected_types.issubset(set(types))
              and all(e.get("seq") and e.get("event_hash") and e.get("prev_hash") for e in ours),
              f"status={status} ours={len(ours)} types={sorted(set(types))}")

        ledger_report = shell.service.ledger.verify()
        check("vec1.ledger.verify", ledger_report.get("ok") is True, f"events={ledger_report.get('events')} head={str(ledger_report.get('head'))[:16]}...")

        status, electrons, _ = get_json("/api/electrons")
        mine = [e for e in (electrons.get("electrons") or []) if e.get("electron_id") == shell.electron_id]
        check("vec1.electron.registered",
              status == 200 and len(mine) == 1 and mine[0].get("name") == "PolyChat Overlay" and mine[0].get("integrity") == "OK",
              f"electron={mine[0] if mine else None}")

        # Page state should be settled and unlocked at the end.
        ok_final, ps_final = wait_page(
            lambda p: p.get("lock") == "0" and p.get("pinText") == "\u25cf Pinned"
            and p.get("lockText") == "Click-through lock: OFF",
            timeout=5.0,
        )
        facts["final_page_state"] = {
            k: ps_final.get(k) for k in ("photonOverlay", "desktop", "controls", "lock", "pinText", "lockText",
                                         "msgs", "pills", "loopText", "active", "ideOpen", "popoverOpen")
        }
        check("final.page_ui_settled", ok_final, f"lock={ps_final.get('lock')} pinText={ps_final.get('pinText')!r}")

        t0 = time.time()
        release = mod.verify_release(mod.PHOTON_ROOT)
        facts["release_integrity"] = {
            "ok": release.get("ok"), "files_checked": release.get("files_checked"),
            "unexpected": (release.get("unexpected") or [])[:5], "missing": (release.get("missing") or [])[:5],
            "mismatches": (release.get("mismatches") or [])[:5], "seconds": round(time.time() - t0, 2),
        }
        check("photon.release_integrity_after_run", release.get("ok") is True,
              f"ok={release.get('ok')} files={release.get('files_checked')} unexpected={len(release.get('unexpected') or [])} "
              f"missing={len(release.get('missing') or [])} mismatches={len(release.get('mismatches') or [])} "
              f"sec={facts['release_integrity']['seconds']}")

    except Exception as exc:
        check("smoke.exception", False, f"{type(exc).__name__}: {exc}")
        facts["traceback"] = traceback.format_exc()[-4000:]
    finally:
        ok = bool(checks) and all(c["ok"] for c in checks)
        report = {
            "ok": ok,
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "durationSec": round(time.time() - started, 2),
            "passed": sum(1 for c in checks if c["ok"]),
            "failed": sum(1 for c in checks if not c["ok"]),
            "checks": checks,
            "facts": facts,
            "logs": list(shell.logs),
        }
        try:
            smoke_dir.mkdir(parents=True, exist_ok=True)
            tmp = report_path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(report_path)
        except Exception as exc:
            print(f"[smoke] could not write report: {exc}", file=sys.stderr, flush=True)
        failed = [c["id"] for c in checks if not c["ok"]]
        print(f"[smoke] RESULT {'PASS' if ok else 'FAIL'} ({report['passed']} passed, {report['failed']} failed) "
              f"in {report['durationSec']}s" + (f" failed={failed}" if failed else ""), flush=True)
        try:
            shell.request_quit(source="smoke-test", code=0 if ok else 1)
        except Exception:
            pass
