# Fishing Macro for Momo City

Screen-reading fishing macro for Momo City. It watches the screen, casts, waits for the bite icon, hooks the fish, plays the ring minigame by clicking when the bobber is inside the green arc, then optionally clicks Sell All and starts over. This macro assumes your game is in fullscreen.

Made by asukabunny/serenity2k5.

> **Use at your own risk.** Momo City has not banned AFK farming (nor does it seem they plan to) but game rules can change.

---

### Install

**macOS**
---
Install Python 3 first by opening Terminal and running the following command:
```
python3 -m pip install opencv-python numpy mss
```

The Terminal needs permissions.

Open System Settings → Privacy & Security and add your terminal app (Terminal, iTerm, etc.) to both:

Screen Recording
Accessibility

Then fully quit and reopen the terminal (Cmd+Q). Without this the script gets blank frames or its clicks are ignored.

Download fish.py under the macos folder in the GitHub, and make a folder like "fishing-macro". Open that folder and put fish.py inside. Next, take your images of the fish bite (one with the yellow) and the lifebuoy, name them bite.png and ring)center.png, and put them in that same folder.

Lastly, rightclick inside the folder, and click Run in Terminal or Open in Terminal. Run:
```
python3 fish.py --setup
```
You need to setup your position by ensuring the fish icon is on the water. You can also have auto-sell by opening up Aurora's sell fish menu while fishing.

First, it will record the location on the mouse on your screen where it will click to cast a line, then it will record the location of the "Sell All" button. It won't click anything, so you can keep your terminal in the corner to read what you need to do.

Once that's done, you can run:
```python3 fish.py```

If you don't want auto-sell, you can just run it without having Aurora's menu.

LINUX INSTALL SOON i think im the only linux player on this game lmk


