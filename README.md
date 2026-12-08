# Fishing Macro for Momo City

Screen-reading fishing macro for a Roblox fishing game. It watches the screen, casts, waits for the bite icon, hooks the fish, plays the ring minigame by clicking when the bobber is inside the green arc, then optionally clicks Sell All and starts over.

Made by asukabunny/serenity2k5.

> **Use at your own risk.** Momo City has not banned AFK farming (nor does it seem they plan to) but game rules can change.

---

## What you need in each folder

Both versions load two template images from the **same folder as `fish.py`**:

- `bite.png` — a screenshot crop of the bite icon (the one with the gold glow)
- `ring_center.png` — a screenshot crop of the lifebuoy icon in the middle of the minigame ring

If either is missing the script exits with `bite.png / ring_center.png must be in the same folder as fish.py`.

Suggested layout:

```
fishing-macro/
├── linux/
│   ├── fish.py
│   ├── bite.png
│   └── ring_center.png
└── macos/
    ├── fish.py
    ├── bite.png
    └── ring_center.png
---

# macOS tutorial

### 1. Install

You need Python 3. In Terminal:

```bash
python3 -m pip install opencv-python numpy mss
```

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install opencv-python numpy mss
```

Remember to run `source .venv/bin/activate` in each new Terminal window before running the script.

### 2. Give your terminal permissions

Open **System Settings → Privacy & Security** and add your terminal app (Terminal, iTerm, etc.) to both:

- **Screen Recording**
- **Accessibility**

Then **fully quit and reopen** the terminal (Cmd+Q). Without this the script gets blank frames or its clicks are ignored.

### 3. Open Terminal in the script's folder

**Option A: right-click the folder (the "open in terminal" way)**

1. Turn it on once: **System Settings → Keyboard → Keyboard Shortcuts → Services → Files and Folders → tick "New Terminal at Folder"**.
2. In Finder, right-click the `macos` folder → **Services → New Terminal at Folder**.

**Option B: drag and drop**

Drag the `macos` folder onto the Terminal icon in the Dock or Applications.

**Option C: by hand**

```bash
cd ~/path/to/fishing-macro/macos
```

(Type `cd ` then drag the folder into the Terminal window to paste its path.)

### 4. First-time setup: record the positions

```bash
python3 fish.py --setup
```

It asks you twice, with a 5-second countdown each time. Don't click, just hover:

1. Hover over **where you cast from** (a spot on the game view).
2. Hover over the **Sell All** button.

This writes `positions.json` next to the script. Keep the game window in the same place and size afterwards. Delete `positions.json` to reset.

Don't want selling? Set `SELL_AFTER_CATCH = False` at the top of `fish.py` and skip this step.

### 5. Check that it sees the game

```bash
python3 fish.py --debug
```

Prints live numbers: `bite=0.xx (need 0.55)`, the ring position, and the bobber and green-arc angles. When the bite icon shows, the bite score should be well above 0.55. Press **Ctrl+C** to quit.

Optionally test selling on its own with `python3 fish.py --sell`.

### 6. Run it

Put the game on the monitor set by `MONITOR_INDEX` (1 = primary), then:

```bash
python3 fish.py
```

You get a 5-second countdown, then it moves to your saved cast position and starts fishing.

**Stopping:** the macro keeps clicking, so switch to the terminal with **Cmd+Tab** and press **Ctrl+C**. Running the terminal on a second monitor makes this easier.

---

# Linux (KDE Plasma) tutorial

This version needs a **Wayland** session (the default on current Plasma). It does not work on X11.

### 1. Install system packages

Package names vary by distro. Examples:

**Arch / Manjaro**
```bash
sudo pacman -S python-opencv python-numpy python-gobject gst-plugin-pipewire ydotool xdg-desktop-portal-kde
```

**Fedora**
```bash
sudo dnf install python3-opencv python3-numpy python3-gobject pipewire-gstreamer ydotool xdg-desktop-portal-kde
```

**Debian / Ubuntu / KDE neon**
```bash
sudo apt install python3-opencv python3-numpy python3-gi gstreamer1.0-pipewire ydotool xdg-desktop-portal-kde
```

You need these because the script uses:

- `cv2` and `numpy` for image matching
- `gi` (PyGObject) to talk to the screen-share portal over D-Bus
- `gst-launch-1.0` with the PipeWire plugin to read frames
- `ydotool` to send clicks

### 2. Start the ydotool daemon

`ydotool` only works while its daemon `ydotoold` is running, and it needs permission to `/dev/uinput`. Simplest way to test:

```bash
sudo ydotoold &
```

If your package provides a service, that is tidier (the name and scope depend on the distro):

```bash
systemctl --user enable --now ydotool
```

Check it works: move the mouse over something harmless and run `ydotool click 0xC0`. It should left-click.

If your `ydotool` looks for its socket in a different place than the daemon created it, set `YDOTOOL_SOCKET` to match, e.g. `export YDOTOOL_SOCKET=/tmp/.ydotool_socket`.

### 3. Open Konsole in the script's folder

```bash
cd ~/path/to/fishing-macro/
```

### 4. Set the Sell All position

There is no `--setup` on Linux. Open `fish.py` in a text editor (Kate works) and edit:

```python
SELL_POSITION = (0.25, 0.68)  # x, y as fractions of the monitor (0 to 1)
ORIGIN = (0.5, 0.5)           # where the pointer returns after selling
```

`(0.0, 0.0)` is the top-left of the monitor and `(1.0, 1.0)` is the bottom-right. If your Sell All button is 25% across and 68% down, the default is already right. Set `SELL_AFTER_CATCH = False` to turn selling off.

### 5. Check that it sees the game

```bash
python3 fish.py --snap
```

On the first run KDE shows a **screen-share / remote-control dialog**:

1. Pick the **single monitor** the game is on (the script refuses more than one stream).
2. Allow **pointer control** (RemoteDesktop). Needed for selling.
3. Accept.

The choice is saved (token in `~/.cache/fishmacro_restore_token` and `~/.cache/fishmacro_restore_token_rd`), so later runs normally don't ask again. Delete those files to be asked again, for example to switch monitors.

`--snap` writes `/tmp/fish_frame.png` (should show the game monitor). If the minigame is open it also writes `/tmp/fish_ring.png` (magenta = green arc, black = bobber). For live numbers use `python3 fish.py --debug`.

If pointer control is denied or unavailable, the script prints a message and continues with capture only. Selling is then skipped.

### 6. Run it

Hover the mouse over the game window (clicks happen wherever the pointer is), then:

```bash
python3 fish.py
```

You get a 5-second countdown, then it starts casting.

**Stopping:** **Alt+Tab** to Konsole and press **Ctrl+C**, or close the Konsole window.

---

## How it works

1. **Cast:** click, wait a random 1.0–1.6 s (`CAST_DELAY`).
2. **Bite:** compare each frame with `bite.png` using template matching on colour masks, at several sizes. It needs both the gold glow and the icon outline, so the plain cast indicator doesn't trigger it. If nothing appears for `BITE_TIMEOUT` (15 s) it recasts.
3. **Hook:** click, then wait up to `RING_TIMEOUT` (5 s) for the ring to show.
4. **Minigame:** find the lifebuoy, read the green arc and red bobber angles, estimate the bobber's speed, and click when its predicted position (after `LATENCY`) is inside the arc minus `EDGE_MARGIN`. It repeats until the ring disappears for 1.5 s.
5. **Sell:** after a random pause (`CATCH_DELAY`), click Sell All, return the pointer to the cast position, and loop.

## Settings you will most likely tune

All are at the top of `fish.py`.

| Setting | What it does | If you have a problem |
|---|---|---|
| `BITE_THRESHOLD` | Bite score needed (0–1) | Never detects bites → lower it. Hooks too early → raise it |
| `RING_THRESHOLD` | Match score needed to find the ring | Ring never found → lower it |
| `LATENCY` | Seconds of click and capture delay to compensate | Clicks land late → raise it. Early → lower it |
| `EDGE_MARGIN` | Radians kept away from the green arc's edges | Clicks near the edges miss → raise it |
| `ROUND_COOLDOWN` | Pause after each minigame click | Double-clicking one round → raise it |
| `RING_INNER`, `RING_OUTER` | Ring band to scan, in multiples of the lifebuoy half-width | Green/red not found in `--snap` → adjust until the white circles sit on the ring |
| `S` | Capture scale (0.5 = half resolution) | Slow → lower it. Inaccurate → raise it |
| `MONITOR_INDEX` (macOS) | Which display to capture | Wrong screen → change it |
| `SELL_AFTER_CATCH` | Sell after every catch | Set `False` to disable |

## Troubleshooting

**Both**
- *"bite.png / ring_center.png must be in the same folder"* — put both images next to `fish.py`, and run from that folder.
- *Bite never detected* — run `--debug`, watch the bite score when the icon appears. Re-crop `bite.png` more tightly, or lower `BITE_THRESHOLD`.
- *Ring not found* — run `--snap` while the minigame is open and check `/tmp/fish_ring.png`.
- Keep the game window in the same place and size you used when setting positions. Don't change UI scale mid-run.

**macOS**
- *"No frames captured. Check the Screen Recording permission."* — grant Screen Recording to your terminal, then fully quit and reopen it.
- *Clicks do nothing* — grant Accessibility the same way.
- *Pointer lands in the wrong place on a Retina display* — re-run `--setup` rather than editing `positions.json` by hand.

**Linux**
- *"No frames received from PipeWire"* — install the GStreamer PipeWire plugin and accept the share dialog.
- *"Screen share / remote control was cancelled or denied"* — you closed the dialog. Run again and accept. Make sure `xdg-desktop-portal-kde` is installed and running.
- *"Expected 1 monitor stream"* — pick only one monitor in the dialog.
- *Captures but never clicks* — `ydotoold` isn't running, or you lack access to `/dev/uinput`. See step 2.
- *Wrong monitor* — delete `~/.cache/fishmacro_restore_token*` and run again.
