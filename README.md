# PiClock

A simple fullscreen clock for the Raspberry Pi 4, built with pygame.

## Install (on the Pi)

```bash
sudo apt install python3-pygame
```

(or `pip install -r requirements.txt` inside a virtualenv)

## Run

```bash
python3 piclock.py              # fullscreen, 12-hour, with seconds
python3 piclock.py --24h        # 24-hour mode
python3 piclock.py --no-seconds
python3 piclock.py --windowed   # 800x480 window, handy for testing on a desktop
```

If you're running from the console with no desktop (Raspberry Pi OS Lite), tell SDL to draw straight to the display:

```bash
SDL_VIDEODRIVER=kmsdrm python3 piclock.py
```

## Controls

| Key        | Action                 |
|------------|------------------------|
| Esc / q    | Quit                   |
| t / tap    | Toggle 12/24-hour time |
| n / double-tap | Toggle night mode (dimmed) |
| s          | Toggle seconds         |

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
