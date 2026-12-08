#!/usr/bin/env python3
"""
Roblox fishing macro (KDE Plasma).

Made by asukabunny/serenity2k5.
"""
import atexit
import math
import os
import random
import subprocess
import sys
import threading
import time
import uuid

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = os.path.expanduser("~/.cache/fishmacro_restore_token")

# ---- tunables ---------------------------------------------------------------
S = 0.5                  # capture scale (0.5 = half resolution; faster, still accurate)
SINGLE_MONITOR_ONLY = True  # enforce a single stream from the portal picker

# Bite detection (matches the SHAPE of bite.png; ignores the water behind it)
BITE_THRESHOLD = 0.55    # lower = more forgiving (icon scores ~0.9, anything else <0.4)
BITE_SCALES = (0.6, 0.7, 0.8, 0.9, 1.0, 1.15, 1.3, 1.5)   # sizes relative to bite.png
BITE_TIMEOUT = 15        # failsafe: seconds without a bite before clicking again

# Minigame
RING_THRESHOLD = 0.6
RING_COLOR_WEIGHT = 0.35 # blend weight (0.0 = grayscale only, 1.0 = color mask only)
RING_SCALES = (0.7, 0.85, 1.0, 1.2, 1.4)
RING_TIMEOUT = 5
RING_INNER, RING_OUTER = 1.55, 2.6   # ring band in multiples of the lifebuoy's half-width
EDGE_MARGIN = 0.06       # radians kept away from the green arc's edges
LATENCY = 0.04           # seconds: click + capture delay to compensate for (raise if late)
ROUND_COOLDOWN = 0.35     # pause after a minigame click

CAST_DELAY = (1.0, 1.6)
CATCH_DELAY = (1.5, 2.5)

# Selling: after every successful catch, click a fixed monitor position, then
# return the pointer to ORIGIN. Both positions are fractions of the monitor.
SELL_AFTER_CATCH = True
SELL_POSITION = (0.25, 0.68)  # change to the Sell All button's position (x, y)
ORIGIN = (0.5, 0.5)           # casting position; 0.5, 0.5 = monitor centre
# -----------------------------------------------------------------------------

ring_img = cv2.imread(os.path.join(HERE, "ring_center.png"))
bite_img = cv2.imread(os.path.join(HERE, "bite.png"))
if ring_img is None or bite_img is None:
    sys.exit("bite.png / ring_center.png must be in the same folder as fish.py")
ring_gray = cv2.cvtColor(ring_img, cv2.COLOR_BGR2GRAY)


# ============================ screen capture (PipeWire) =======================
def portal_session(want_pointer):
    """Open a portal session for a single monitor stream (+ pointer control if wanted).
    Returns (fd, node_id, (w, h), keepalive, move_fn_or_None)."""
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib

    NAME, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
    SC = "org.freedesktop.portal.ScreenCast"
    RD = "org.freedesktop.portal.RemoteDesktop"
    token_file = TOKEN_FILE + ("_rd" if want_pointer else "")
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    sender = bus.get_unique_name()[1:].replace(".", "_")
    loop = GLib.MainLoop()
    V = GLib.Variant

    def request(iface, method, make_params):
        token = "fm" + uuid.uuid4().hex[:8]
        box = {}

        def on_resp(conn, snd, path, i, sig, params, *_):
            box["r"] = params.unpack()
            loop.quit()

        sub = bus.signal_subscribe(NAME, "org.freedesktop.portal.Request", "Response",
                                   f"{PATH}/request/{sender}/{token}", None,
                                   Gio.DBusSignalFlags.NONE, on_resp)
        bus.call_sync(NAME, PATH, iface, method, make_params(token), None,
                      Gio.DBusCallFlags.NONE, -1, None)
        GLib.timeout_add_seconds(180, loop.quit)
        loop.run()
        bus.signal_unsubscribe(sub)
        if "r" not in box or box["r"][0] != 0:
            raise RuntimeError(f"Screen share / remote control was cancelled or denied ({method})")
        return box["r"][1]

    main_iface = RD if want_pointer else SC
    res = request(main_iface, "CreateSession", lambda t: V("(a{sv})", ({
        "handle_token": V("s", t), "session_handle_token": V("s", "fishmacro")},)))
    session = res["session_handle"]

    restore = None
    if os.path.exists(token_file):
        restore = open(token_file).read().strip() or None

    def persist_opts(opts):
        opts["persist_mode"] = V("u", 2)
        if restore:
            opts["restore_token"] = V("s", restore)
        return opts

    if want_pointer:
        request(RD, "SelectDevices", lambda t: V("(oa{sv})", (session, persist_opts(
            {"handle_token": V("s", t), "types": V("u", 2)}))))   # 2 = pointer

    def select(t):
        opts = {
            "handle_token": V("s", t),
            "types": V("u", 1),        # 1 = Monitor
            "multiple": V("b", False), # single monitor only
            "cursor_mode": V("u", 1),
        }
        if not want_pointer:
            persist_opts(opts)
        return V("(oa{sv})", (session, opts))
    request(SC, "SelectSources", select)

    res = request(main_iface, "Start",
                  lambda t: V("(osa{sv})", (session, "", {"handle_token": V("s", t)})))
    if res.get("restore_token"):
        os.makedirs(os.path.dirname(token_file), exist_ok=True)
        open(token_file, "w").write(res["restore_token"])

    streams = res.get("streams", [])
    if not streams:
        raise RuntimeError("No monitor stream returned by portal")
    if SINGLE_MONITOR_ONLY and len(streams) > 1:
        raise RuntimeError(f"Expected 1 monitor stream, got {len(streams)}")

    node, props = streams[0]
    size = tuple(props.get("size", (1920, 1080)))

    var, fds = bus.call_with_unix_fd_list_sync(
        NAME, PATH, SC, "OpenPipeWireRemote", V("(oa{sv})", (session, {})),
        GLib.VariantType("(h)"), Gio.DBusCallFlags.NONE, -1, None, None)
    fd = fds.get(var.unpack()[0])

    move = None
    if want_pointer:
        def move(x, y):
            """Move the pointer to (x, y) in the monitor stream's own pixel coordinates."""
            bus.call_sync(NAME, PATH, RD, "NotifyPointerMotionAbsolute",
                          V("(oa{sv}udd)", (session, {}, node, float(x), float(y))),
                          None, Gio.DBusCallFlags.NONE, -1, None)
    return fd, node, size, (bus, session), move


class Capture:
    """Background reader that always holds the newest frame (BGR, scaled by S) for one monitor."""

    def __init__(self):
        try:
            fd, node, (w, h), self._keep, self._move = portal_session(True)
        except Exception as e:                       # remote control unavailable/denied
            print(f"Pointer control unavailable ({e}). Selling is disabled; "
                  "capture only.")
            fd, node, (w, h), self._keep, self._move = portal_session(False)
        self.stream_w, self.stream_h = w, h
        self.w, self.h = int(w * S) // 2 * 2, int(h * S) // 2 * 2
        cmd = ["gst-launch-1.0", "-q", "pipewiresrc", f"fd={fd}", f"path={node}",
               "always-copy=true", "do-timestamp=true", "!", "videoscale", "!",
               f"video/x-raw,width={self.w},height={self.h}", "!", "videoconvert", "!",
               "video/x-raw,format=BGRx", "!", "fdsink", "fd=1", "sync=false"]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, pass_fds=(fd,))
        atexit.register(self.proc.terminate)
        self._lock = threading.Lock()
        self._frame = None
        self._t = 0.0
        threading.Thread(target=self._reader, daemon=True).start()
        end = time.time() + 15
        while self._frame is None and time.time() < end:
            time.sleep(0.05)
        if self._frame is None:
            sys.exit("No frames received from PipeWire. Is gst-plugin-pipewire installed, "
                     "and did you accept the screen-share dialog?")
        print(f"Capturing single monitor {self.w}x{self.h} (scale {S}); "
              f"pointer control {'ON' if self._move else 'OFF'}")

    def _reader(self):
        n = self.w * self.h * 4
        while True:
            buf = self.proc.stdout.read(n)
            if len(buf) < n:
                break
            arr = np.frombuffer(buf, np.uint8).reshape(self.h, self.w, 4)
            frame = cv2.cvtColor(arr, cv2.COLOR_BGRA2BGR)
            with self._lock:
                self._frame, self._t = frame, time.time()

    def get(self):
        """Return (arrival_time, frame)."""
        with self._lock:
            return self._t, self._frame

    @property
    def can_move(self):
        return self._move is not None

    def move_to_frame_pos(self, x, y):
        """Move the pointer to a position given in captured-frame pixels."""
        self._move(x * self.stream_w / self.w, y * self.stream_h / self.h)

    def move_to_fraction(self, fx, fy):
        """Move the pointer to a fraction (0-1) of the captured monitor."""
        self._move(fx * self.stream_w, fy * self.stream_h)


def click():
    subprocess.run(["ydotool", "click", "0xC0"], check=False, capture_output=True)


# ============================ helpers =========================================
def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def circ_mean(angles):
    return math.atan2(np.mean(np.sin(angles)), np.mean(np.cos(angles)))


# ============================ bite detection ==================================
def features(img):
    """Return (navy+gold map, gold-only map). Water and scenery are ignored."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    # slate-blue fill: hue ~110 (water is ~99), mid-dark value
    slate = (h >= 104) & (h <= 118) & (s >= 70) & (s <= 135) & (v >= 85) & (v <= 135)
    # near-black outline around every shape
    outline = (v <= 75) & (h >= 90) & (h <= 125)
    # gold triangles: saturated orange-yellow, bright (the pale glow has S < ~115)
    gold = (h >= 14) & (h <= 30) & (s > 85) & (v > 165)
    return ((slate | outline | gold) * 255).astype(np.uint8), (gold * 255).astype(np.uint8)


_bite_all, _bite_gold = features(bite_img)


def _scaled(m, k):
    return cv2.resize(m, None, fx=k * S, fy=k * S, interpolation=cv2.INTER_AREA)


_bite_tpls = [(_scaled(_bite_all, k), _scaled(_bite_gold, k)) for k in BITE_SCALES]


def _match(f, t):
    if t.shape[0] > f.shape[0] or t.shape[1] > f.shape[1]:
        return 0.0
    return cv2.minMaxLoc(cv2.matchTemplate(f, t, cv2.TM_CCOEFF_NORMED))[1]


def bite_score(frame):
    """0-1. Needs BOTH the gold glow and the full icon shape, so the plain cast
    indicator (same glyph, no glow) scores low."""
    f_all, f_gold = features(frame)
    gold_scores = [_match(f_gold, g) for _, g in _bite_tpls]
    i = int(np.argmax(gold_scores))
    return min(gold_scores[i], _match(f_all, _bite_tpls[i][0]))


def wait_for_bite(cap, timeout):
    end, last = time.time() + timeout, 0.0
    while time.time() < end:
        t, frame = cap.get()
        if t == last:
            time.sleep(0.005)
            continue
        last = t
        if bite_score(frame) >= BITE_THRESHOLD:
            return True
    return False


# ============================ minigame ========================================
def ring_center_features(img):
    """Color feature map tailored to ring_center.png:
- lifebuoy red/coral segments & warm gold/tan rim
- bright white/cream lifebuoy segments
- dark outline around the lifebuoy
- aqua/turquoise badge background
    """
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    red_gold = (((h <= 25) | (h >= 170)) & (s >= 65) & (v >= 85)) | (
        (h >= 12) & (h <= 32) & (s >= 55) & (v >= 110)
    )
    white = (s <= 55) & (v >= 165)
    dark_outline = v <= 65
    aqua = (h >= 82) & (h <= 104) & (s >= 55) & (v >= 115)
    return ((red_gold | white | dark_outline | aqua) * 255).astype(np.uint8)


_ring_color_tpl = ring_center_features(ring_img)
_ring_pair_tpls = [
    (
        cv2.resize(ring_gray, None, fx=k * S, fy=k * S, interpolation=cv2.INTER_AREA),
        cv2.resize(_ring_color_tpl, None, fx=k * S, fy=k * S, interpolation=cv2.INTER_AREA),
    )
    for k in RING_SCALES
]


def find_ring(frame):
    """Locate the lifebuoy in the ring centre. Returns (cx, cy, half_width) or None."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    color_map = ring_center_features(frame)
    w_col = max(0.0, min(1.0, RING_COLOR_WEIGHT))
    w_gray = 1.0 - w_col
    best = (0.0, None)
    for g_tpl, c_tpl in _ring_pair_tpls:
        if g_tpl.shape[0] > gray.shape[0] or g_tpl.shape[1] > gray.shape[1]:
            continue
        g_score = cv2.minMaxLoc(cv2.matchTemplate(gray, g_tpl, cv2.TM_CCOEFF_NORMED))[1]
        c_score = cv2.minMaxLoc(cv2.matchTemplate(color_map, c_tpl, cv2.TM_CCOEFF_NORMED))[1]
        score = w_gray * g_score + w_col * c_score
        if score > best[0]:
            _, _, _, loc = cv2.minMaxLoc(cv2.matchTemplate(gray, g_tpl, cv2.TM_CCOEFF_NORMED))
            best = (score, (loc[0] + g_tpl.shape[1] // 2, loc[1] + g_tpl.shape[0] // 2, g_tpl.shape[1] / 2))
    return best[1] if best[0] >= RING_THRESHOLD else None


MIN_GREEN, MIN_RED = int(120 * S * S), int(40 * S * S)


def ring_masks(frame, cx, cy, half):
    r_in, r_out = half * RING_INNER, half * RING_OUTER
    R = int(r_out) + 2
    x0, y0 = max(cx - R, 0), max(cy - R, 0)
    crop = frame[y0:cy + R, x0:cx + R]
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    ys, xs = np.mgrid[0:crop.shape[0], 0:crop.shape[1]]
    dx, dy = xs + x0 - cx, ys + y0 - cy
    dist = np.hypot(dx, dy)
    band = (dist >= r_in) & (dist <= r_out)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    green = band & (h >= 28) & (h <= 50) & (s > 90) & (v > 140)
    red = band & ((h <= 8) | (h >= 172)) & (s > 110) & (v > 110)
    return np.arctan2(dy, dx), green, red, (x0, y0)


def ring_state(frame, cx, cy, half):
    """Return (bobber_angle, green_centre_angle, green_half_width) or None."""
    if cx < 5 or cy < 5:
        return None
    ang, green, red, _ = ring_masks(frame, cx, cy, half)
    if green.sum() < MIN_GREEN or red.sum() < MIN_RED:
        return None
    g_ang = ang[green]
    g_mid = circ_mean(g_ang)
    g_half = float(np.max(np.abs(wrap(g_ang - g_mid))))
    return circ_mean(ang[red]), g_mid, g_half


def wait_for_ring(cap, timeout):
    end, last = time.time() + timeout, 0.0
    while time.time() < end:
        t, frame = cap.get()
        if t == last:
            time.sleep(0.005)
            continue
        last = t
        ring = find_ring(frame)
        if ring:
            return ring
    return None


def minigame(cap, ring):
    cx, cy, half = [int(v) if i < 2 else v for i, v in enumerate(ring)]
    rounds, lost_since = 0, None
    last_t, prev, rate = 0.0, None, 0.0     # prev = (time, relative angle)
    while True:
        t, frame = cap.get()
        if t == last_t:
            time.sleep(0.003)
            continue
        last_t = t
        st = ring_state(frame, cx, cy, half)
        if st is None:
            r = find_ring(frame)
            if r:
                cx, cy, half = int(r[0]), int(r[1]), r[2]
                lost_since = None
                continue
            lost_since = lost_since or time.time()
            if time.time() - lost_since > 1.5:
                return rounds
            continue
        lost_since = None
        bob, mid, gh = st
        rel = wrap(bob - mid)                # bobber position relative to green centre

        if prev is not None and t - prev[0] > 0.004:
            inst = wrap(rel - prev[1]) / (t - prev[0])
            rate = 0.6 * inst + 0.4 * rate
        prev = (t, rel)
        ahead = (time.time() - t) + LATENCY
        pred = rel + rate * ahead

        if abs(pred) <= max(gh - EDGE_MARGIN, 0.05):
            click()
            rounds += 1
            print(f"  round {rounds}: clicked (speed {rate:+.2f} rad/s)")
            time.sleep(ROUND_COOLDOWN)
            prev, rate = None, 0.0


# ============================ selling =========================================
def sell_all(cap):
    """Click the hardcoded Sell All position, then return to ORIGIN."""
    if not cap.can_move:
        print("Pointer control is off - skipping sell")
        return
    cap.move_to_fraction(*SELL_POSITION)
    time.sleep(0.3)
    click()
    print("  sold (fixed position)")
    time.sleep(0.5)
    cap.move_to_fraction(*ORIGIN)
    time.sleep(0.3)


# ============================ main ============================================
def main():
    cap = Capture()
    print("Hover the mouse over the game window. Starting in 5s... Ctrl+C to stop.")
    time.sleep(5)
    catches = 0
    while True:
        click()                                         # cast
        time.sleep(random.uniform(*CAST_DELAY))
        if not wait_for_bite(cap, BITE_TIMEOUT):
            print(f"No bite for {BITE_TIMEOUT}s - failsafe: recasting")
            continue
        click()                                         # hook the fish
        ring = wait_for_ring(cap, RING_TIMEOUT)
        if not ring:
            print("Minigame didn't appear")
            time.sleep(1.5)
            continue
        n = minigame(cap, ring)
        catches += 1
        print(f"Catch #{catches} done ({n} rounds)")
        time.sleep(random.uniform(*CATCH_DELAY))
        if SELL_AFTER_CATCH:
            sell_all(cap)


def debug():
    cap = Capture()
    last = 0.0
    while True:
        t, f = cap.get()
        if t == last:
            time.sleep(0.01)
            continue
        last = t
        line = f"bite={bite_score(f):.2f} (need {BITE_THRESHOLD})"
        ring = find_ring(f)
        line += f"  ring={'none' if not ring else tuple(round(v) for v in ring)}"
        if ring:
            st = ring_state(f, int(ring[0]), int(ring[1]), ring[2])
            if st:
                line += f"  bobber={st[0]:+.2f} green={st[1]:+.2f}±{st[2]:.2f}"
        print(line)
        time.sleep(0.15)


def snap():
    cap = Capture()
    time.sleep(1)
    _, f = cap.get()
    cv2.imwrite("/tmp/fish_frame.png", f)
    print("Saved /tmp/fish_frame.png  (should show the single monitor the game is on)")
    ring = find_ring(f)
    if ring:
        cx, cy, half = int(ring[0]), int(ring[1]), ring[2]
        _, green, red, (x0, y0) = ring_masks(f, cx, cy, half)
        out = f.copy()
        sub = out[y0:y0 + green.shape[0], x0:x0 + green.shape[1]]
        sub[green] = (255, 0, 255)
        sub[red] = (0, 0, 0)
        cv2.circle(out, (cx, cy), int(half * RING_INNER), (255, 255, 255), 1)
        cv2.circle(out, (cx, cy), int(half * RING_OUTER), (255, 255, 255), 1)
        cv2.imwrite("/tmp/fish_ring.png", out)
        print("Saved /tmp/fish_ring.png  (magenta = green arc, black = bobber)")
    else:
        print("Ring not found in this frame (open the minigame first to check it).")
    print(f"bite score now: {bite_score(f):.2f}")


if __name__ == "__main__":
    try:
        if "--debug" in sys.argv:
            debug()
        elif "--snap" in sys.argv:
            snap()
        else:
            main()
    except KeyboardInterrupt:
        print("\nStopped.")
