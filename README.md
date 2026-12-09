# PiClock

A simple fullscreen clock for the Raspberry Pi 4, built with pygame.

## Install (on the Pi)

```bash
sudo apt install python3-pygame
```

(or `pip install -r requirements.txt` inside a virtualenv)

## Run

```bash
python3 piclock.py              # fullscreen, using your saved settings
python3 piclock.py --24h        # 24-hour mode
python3 piclock.py --no-seconds
python3 piclock.py --windowed   # 800x480 window, handy for testing on a desktop
```

If you're running from the console with no desktop (Raspberry Pi OS Lite), tell SDL to draw straight to the display:

```bash
SDL_VIDEODRIVER=kmsdrm python3 piclock.py
```

## Controls

Double-tap the screen to open the settings menu. A single tap does nothing.
The menu floats over the dimmed clock and has:

- a **24-hour clock** switch
- a **colour scheme** picker: swipe the row of theme previews sideways
  (Night, Sunset, Ocean, Forest, Mono) and tap one to use it
- a **Turn screen off** button that turns the whole screen black. Double-tap to wake it.

Close the menu with the round red **×** button or by double-tapping outside
it. It also closes on its own after 30 seconds without a tap.

| Key        | Action                 |
|------------|------------------------|
| Esc        | Close the menu / wake the screen, otherwise quit |
| q          | Quit                   |
| m          | Open/close the settings menu |
| t          | Toggle 12/24-hour time |
| n          | Toggle night colour scheme |
| o          | Turn the screen off (any key except q wakes it) |
| s          | Toggle seconds         |

## Saved settings

The 12/24-hour setting, seconds on/off and the colour scheme are saved to
`~/.config/piclock/settings.json` whenever they change, and restored the next
time PiClock starts. `--24h` and `--no-seconds` override the saved values
when given. Use `--settings PATH` to keep the file somewhere else.

## Start on boot (systemd)

Create `/etc/systemd/system/piclock.service` (adjust the user and path):

```ini
[Unit]
Description=PiClock
After=multi-user.target

[Service]
User=pi
Environment=SDL_VIDEODRIVER=kmsdrm
ExecStart=/usr/bin/python3 /home/pi/piclock/piclock.py
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Then enable it with `sudo systemctl enable --now piclock`.
