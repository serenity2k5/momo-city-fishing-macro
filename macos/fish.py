#!/usr/bin/env python3
"""
Roblox fishing macro (macos edition)

Made by asukabunny/serenity2k5.


Install:
    python3 -m pip install opencv-python numpy mss

Permissions (System Settings -> Privacy & Security): give your terminal app
Screen Recording AND Accessibility, then fully quit and reopen the terminal.

Run:
    python3 fish.py            run the macro
    python3 fish.py --debug    live numbers (bite score, ring, angles)
    python3 fish.py --snap     save what the script sees to /tmp/fish_*.png
    python3 fish.py --setup    FIRST: record where to cast from + where Sell All is
    python3 fish.py --sell     test just the Sell All click
"""
import ctypes
import ctypes.util
import json
import math
import os
import random
import sys
import threading
import time

import cv2
import mss
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))

# ---- tunables ---------------------------------------------------------------
MONITOR_INDEX = 1        # 1 = primary display, 2 = second, ...
S = 0.5                  # capture scale (0.5 = half resolution; lower = faster)

# Bite detection (matches the SHAPE of bite.png; ignores the water behind it)
BITE_THRESHOLD = 0.55    # lower = more forgiving (icon scores ~0.9, anything else <0.4)
BITE_SCALES = (0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.15, 1.3, 1.5, 1.75, 2.0)   # sizes relative to bite.png
BITE_TIMEOUT = 15        # failsafe: seconds without a bite before clicking again

# Minigame
RING_THRESHOLD = 0.60
RING_SCALES = (0.5, 0.6, 0.7, 0.85, 1.0, 1.2, 1.4, 1.7, 2.0)
RING_TIMEOUT = 5
RING_INNER, RING_OUTER = 2.7, 3.5    # ring band in multiples of the (tight-cropped) lifebuoy's half-width
EDGE_MARGIN = 0.12       # radians kept away from the green arc's edges
LATENCY = 0.06           # seconds: click + capture delay to compensate for (raise if late)
ROUND_COOLDOWN = 0.9     # pause after a minigame click

CAST_DELAY = (1.0, 1.6)
CATCH_DELAY = (1.5, 2.5)

# Selling: after every successful catch, click the saved "Sell All" spot, then put the
# pointer back at the saved cast spot (or ORIGIN) so the next cast clicks there.
SELL_AFTER_CATCH = True
SELL_POS = None          # optional manual spot as a fraction of the monitor, e.g. (0.31, 0.62);
                         # normally you just run --setup and it's saved to positions.json
ORIGIN = (0.5, 0.5)      # where to cast from, as a fraction of the monitor (x, y)
# -----------------------------------------------------------------------------

ring_img = cv2.imread(os.path.join(HERE, "ring_center.png"))
bite_img = cv2.imread(os.path.join(HERE, "bite.png"))
if ring_img is None or bite_img is None:
    sys.exit("bite.png / ring_center.png must be in the same folder as fish.py")
ring_gray = cv2.cvtColor(ring_img, cv2.COLOR_BGR2GRAY)


# ============================ mouse (CoreGraphics via ctypes) =================
_cg = ctypes.CDLL(ctypes.util.find_library("CoreGraphics"))
_cf = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))


class CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


_cg.CGEventCreateMouseEvent.restype = ctypes.c_void_p
_cg.CGEventCreateMouseEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32,
                                        CGPoint, ctypes.c_uint32]
_cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
_cg.CGEventCreate.restype = ctypes.c_void_p
_cg.CGEventCreate.argtypes = [ctypes.c_void_p]
_cg.CGEventGetLocation.restype = CGPoint
_cg.CGEventGetLocation.argtypes = [ctypes.c_void_p]
_cf.CFRelease.argtypes = [ctypes.c_void_p]

LEFT_DOWN, LEFT_UP, MOUSE_MOVED = 1, 2, 5


def _mouse_event(kind, x, y):
    ev = _cg.CGEventCreateMouseEvent(None, kind, CGPoint(x, y), 0)
    _cg.CGEventPost(0, ev)          # 0 = kCGHIDEventTap
    _cf.CFRelease(ev)


def _cursor_pos():
    ev = _cg.CGEventCreate(None)
    p = _cg.CGEventGetLocation(ev)
    _cf.CFRelease(ev)
    return p.x, p.y


def click():
    x, y = _cursor_pos()
    _mouse_event(LEFT_DOWN, x, y)
    time.sleep(0.03)
    _mouse_event(LEFT_UP, x, y)


# ============================ screen capture (mss) ============================
class Capture:
    """Background reader that always holds the newest frame (BGR, scaled by S)."""

    def __init__(self):
        with mss.mss() as sct:
            self.mon = dict(sct.monitors[MONITOR_INDEX])
            probe = sct.grab(self.mon)
        # Retina: grabbed pixels are larger than the point coordinates the mouse uses
        self.stream_w, self.stream_h = probe.width, probe.height
        self.w, self.h = int(probe.width * S) // 2 * 2, int(probe.height * S) // 2 * 2
        self._lock = threading.Lock()
        self._frame, self._t = None, 0.0
        threading.Thread(target=self._reader, daemon=True).start()
        end = time.time() + 5
        while self._frame is None and time.time() < end:
            time.sleep(0.05)
        if self._frame is None:
            sys.exit("No frames captured. Check the Screen Recording permission.")
        print(f"Capturing {self.w}x{self.h} (scale {S}); pointer control ON")

    def _reader(self):
        with mss.mss() as sct:                       # mss objects are per-thread
            while True:
                img = np.asarray(sct.grab(self.mon))
                img = cv2.resize(img, (self.w, self.h), interpolation=cv2.INTER_AREA)
                frame = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
                with self._lock:
                    self._frame, self._t = frame, time.time()

    def get(self):
        """Return (arrival_time, frame)."""
        with self._lock:
            return self._t, self._frame

    @property
    def can_move(self):
        return True

    def _move(self, x_pt, y_pt):
        _mouse_event(MOUSE_MOVED,
                     self.mon["left"] + x_pt, self.mon["top"] + y_pt)

    def move_to_frame_pos(self, x, y):
        """Move the pointer to a position given in captured-frame pixels."""
        self._move(x * self.mon["width"] / self.w, y * self.mon["height"] / self.h)

    def move_to_fraction(self, fx, fy):
        """Move the pointer to a fraction (0-1) of the captured monitor."""
        self._move(fx * self.mon["width"], fy * self.mon["height"])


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
    navy = (h >= 95) & (h <= 125) & (s > 50) & (v > 40) & (v < 145)   # icon's blue-black
    gold = (h >= 12) & (h <= 34) & (s > 90) & (v > 170)               # glow triangles
    return ((navy | gold) * 255).astype(np.uint8), (gold * 255).astype(np.uint8)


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
def find_ring(frame):
    """Locate the lifebuoy in the ring centre. Returns (cx, cy, half_width) or None."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    best = (0.0, None)
    for k in RING_SCALES:
        tpl = cv2.resize(ring_gray, None, fx=k * S, fy=k * S, interpolation=cv2.INTER_AREA)
        if tpl.shape[0] > gray.shape[0] or tpl.shape[1] > gray.shape[1]:
            continue
        _, m, _, loc = cv2.minMaxLoc(cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED))
        if m > best[0]:
            best = (m, (loc[0] + tpl.shape[1] // 2, loc[1] + tpl.shape[0] // 2, tpl.shape[1] / 2))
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
                print("  ring gone - minigame finished")
                return rounds
            continue
        lost_since = None
        bob, mid, gh = st
        rel = wrap(bob - mid)                # bobber position relative to green centre

        # estimate how fast the bobber moves relative to the green, then look ahead
        if prev is not None and t - prev[0] > 0.004:
            inst = wrap(rel - prev[1]) / (t - prev[0])
            rate = 0.6 * inst + 0.4 * rate
        prev = (t, rel)
        ahead = (time.time() - t) + LATENCY  # age of this frame + click delay
        pred = rel + rate * ahead

        if abs(pred) <= max(gh - EDGE_MARGIN, 0.05):
            click()
            rounds += 1
            print(f"  round {rounds}: clicked (speed {rate:+.2f} rad/s)")
            time.sleep(ROUND_COOLDOWN)
            prev, rate = None, 0.0


# ============================ selling =========================================
POS_FILE = os.path.join(HERE, "positions.json")


def load_positions():
    """Saved by --setup: {"cast": [fx, fy], "sell": [fx, fy]} as fractions of the monitor."""
    try:
        with open(POS_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def sell_all(cap):
    """Click the saved 'Sell All' spot, then return the pointer to the casting position."""
    saved = load_positions()
    sell = saved.get("sell") or SELL_POS
    if not sell:
        print("No Sell All position saved - run:  python3 fish.py --setup")
        return
    origin = tuple(saved.get("cast", ORIGIN))
    cap.move_to_fraction(*sell)
    time.sleep(0.3)
    click()
    print("  sold")
    time.sleep(0.5)
    cap.move_to_fraction(*origin)
    time.sleep(0.3)


def setup():
    """Record the casting spot and the Sell All button by hovering the mouse over them."""
    cap = Capture()
    saved = {}
    for key, what in (("cast", "where you CAST from (a spot on the game view)"),
                      ("sell", "the SELL ALL button")):
        print(f"Hover the mouse over {what}. Recording in 5s... (don't click)")
        time.sleep(5)
        x, y = _cursor_pos()
        fx = (x - cap.mon["left"]) / cap.mon["width"]
        fy = (y - cap.mon["top"]) / cap.mon["height"]
        saved[key] = [round(fx, 4), round(fy, 4)]
        print(f"  {key}: {fx:.3f}, {fy:.3f}")
    with open(POS_FILE, "w") as f:
        json.dump(saved, f)
    print(f"Saved to {POS_FILE}. Keep the game window in the same place and size.")
    print("Delete that file to reset the positions.")


# ============================ main ============================================
def main():
    if SELL_AFTER_CATCH and not (load_positions().get("sell") or SELL_POS):
        sys.exit("No Sell All position saved yet. Run  python3 fish.py --setup  first "
                 "(or set SELL_AFTER_CATCH = False).")
    cap = Capture()
    print("Hover the mouse over the game window. Starting in 5s... Ctrl+C to stop.")
    time.sleep(5)
    saved = load_positions()
    if "cast" in saved:
        cap.move_to_fraction(*saved["cast"])
        time.sleep(0.3)
    catches = 0
    while True:
        click()                                         # cast
        time.sleep(random.uniform(*CAST_DELAY))
        if not wait_for_bite(cap, BITE_TIMEOUT):
            print(f"No bite for {BITE_TIMEOUT}s - failsafe: recasting")
            continue                                    # cast again right away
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


def sell_test():
    cap = Capture()
    print("Put the game on screen. Testing in 5s...")
    time.sleep(5)
    sell_all(cap)


def snap():
    cap = Capture()
    time.sleep(1)
    _, f = cap.get()
    cv2.imwrite("/tmp/fish_frame.png", f)
    print("Saved /tmp/fish_frame.png  (should show the monitor the game is on)")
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
        elif "--setup" in sys.argv:
            setup()
        elif "--sell" in sys.argv:
            sell_test()
        else:
            main()
    except KeyboardInterrupt:
        print("\nStopped.")
