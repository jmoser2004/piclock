#!/usr/bin/env python3
"""PiClock - a simple fullscreen pygame clock for the Raspberry Pi.

Controls:
    Esc / q       quit
    t / tap       toggle 12/24-hour time
    n / 2x tap    toggle night colour scheme
    s             toggle seconds
"""

import argparse
import time
from datetime import datetime

import pygame

# Background gradient from grabient.com (32 steps, 0deg: first stop at the
# bottom, last stop at the top).
BG_STOPS = [
    "ff9347", "ff904b", "ff8c50", "ff8756", "ff815c", "ff7a63", "ff7369", "ff6c70",
    "fe6477", "fd5c81", "fb538a", "f84b95", "f3459e", "ee41a7", "e83dad", "e33bb3",
    "dd39b8", "d639bc", "cd39c0", "c239c5", "b43bc7", "a43cc8", "933ec7", "843fc5",
    "7541c3", "6a44c2", "6047c3", "574cc6", "4d51c8", "4456cb", "3b5acd", "335dce",
]

# Colour schemes. "day" is the bright gradient; "night" is a separate dark
# palette with dim, warm text that won't light up a bedroom.
THEMES = {
    "day": {
        "bg": BG_STOPS,
        "time": (255, 255, 255),
        "date": (255, 238, 245),
        "shadow": (60, 20, 50),
        "shadow_alpha": 110,
    },
    "night": {
        # Same orange -> violet -> blue journey, but deep and desaturated.
        "bg": ["2a120c", "2a0f18", "240c22", "1a0c2a", "120f2c", "0c1228"],
        "time": (200, 120, 100),
        "date": (140, 90, 95),
        "shadow": (0, 0, 0),
        "shadow_alpha": 140,
    },
}
# Two taps closer together than this count as a double-tap.
DOUBLE_TAP_SECONDS = 0.35


def parse_args():
    p = argparse.ArgumentParser(description="Fullscreen pygame clock")
    p.add_argument("--windowed", action="store_true", help="run in an 800x480 window")
    p.add_argument("--size", default="800x480", help="window size when --windowed (WxH)")
    p.add_argument("--24h", dest="h24", action="store_true", help="start in 24-hour mode")
    p.add_argument("--no-seconds", action="store_true", help="hide seconds")
    p.add_argument("--display", type=int, default=0, help="monitor to go fullscreen on (default 0)")
    return p.parse_args()


def make_gradient(size, stops=BG_STOPS):
    """Render a vertical gradient: stops[0] at the bottom, stops[-1] at the top."""
    w, h = size
    rgb = [tuple(int(s[i:i + 2], 16) for i in (0, 2, 4)) for s in stops]
    surf = pygame.Surface((w, h))
    last = len(rgb) - 1
    for y in range(h):
        t = (h - 1 - y) / max(h - 1, 1) * last
        i = min(int(t), last - 1)
        f = t - i
        a, b = rgb[i], rgb[i + 1]
        color = tuple(round(a[c] + (b[c] - a[c]) * f) for c in range(3))
        pygame.draw.line(surf, color, (0, y), (w - 1, y))
    return surf


def fit_font(text, max_w, max_h):
    """Return the largest default font whose rendering of `text` fits the box."""
    lo, hi = 8, max_h
    while lo < hi:
        mid = (lo + hi + 1) // 2
        w, h = pygame.font.Font(None, mid).size(text)
        if w <= max_w and h <= max_h:
            lo = mid
        else:
            hi = mid - 1
    return pygame.font.Font(None, lo)


class Clock:
    def __init__(self, screen, h24, seconds):
        self.screen = screen
        self.h24 = h24
        self.seconds = seconds
        self.night = False
        self.backgrounds = {name: make_gradient(screen.get_size(), theme["bg"])
                            for name, theme in THEMES.items()}
        self.build_fonts()

    def time_format(self):
        fmt = "%H:%M" if self.h24 else "%I:%M"
        if self.seconds:
            fmt += ":%S"
        return fmt

    def build_fonts(self):
        w, h = self.screen.get_size()
        # Size against the widest possible string so the layout never jumps.
        sample = "88:88:88" if self.seconds else "88:88"
        # In 12h mode, leave room on the right for the AM/PM label.
        max_w = int(w * (0.9 if self.h24 else 0.78))
        self.time_font = fit_font(sample, max_w, int(h * 0.55))
        self.ampm_font = pygame.font.Font(None, max(12, self.time_font.get_height() // 4))
        self.date_font = fit_font("Wednesday, September 30, 2026", int(w * 0.9), int(h * 0.12))

    def toggle_24h(self):
        self.h24 = not self.h24
        self.build_fonts()

    @property
    def theme(self):
        return THEMES["night" if self.night else "day"]

    def toggle_night(self):
        self.night = not self.night

    def toggle_seconds(self):
        self.seconds = not self.seconds
        self.build_fonts()

    def blit_shadowed(self, font, text, surf, rect):
        """Blit `surf` at `rect` over a soft drop shadow scaled to the font size."""
        shadow = font.render(text, True, self.theme["shadow"])
        shadow.set_alpha(self.theme["shadow_alpha"])
        offset = max(1, font.get_height() // 18)
        self.screen.blit(shadow, rect.move(offset, offset))
        self.screen.blit(surf, rect)

    def draw(self, now):
        self.screen.blit(self.backgrounds["night" if self.night else "day"], (0, 0))
        w, h = self.screen.get_size()

        time_str = now.strftime(self.time_format())
        if not self.h24:
            time_str = time_str.lstrip("0")
        time_surf = self.time_font.render(time_str, True, self.theme["time"])
        time_rect = time_surf.get_rect(center=(w // 2, int(h * 0.42)))
        if not self.h24:
            # Shift left so time + AM/PM is centred as a group.
            time_rect.x -= self.ampm_font.size("AM")[0] // 2
        self.blit_shadowed(self.time_font, time_str, time_surf, time_rect)

        if not self.h24:
            ampm_str = now.strftime("%p")
            ampm = self.ampm_font.render(ampm_str, True, self.theme["date"])
            self.blit_shadowed(self.ampm_font, ampm_str, ampm, ampm.get_rect(
                bottomleft=(time_rect.right + 8, time_rect.bottom - time_rect.height // 6)))

        date_str = now.strftime("%A, %B ") + str(now.day) + now.strftime(", %Y")
        date_surf = self.date_font.render(date_str, True, self.theme["date"])
        date_rect = date_surf.get_rect(center=(w // 2, int(h * 0.78)))
        self.blit_shadowed(self.date_font, date_str, date_surf, date_rect)

        pygame.display.flip()


def main():
    args = parse_args()
    pygame.init()
    pygame.display.set_caption("PiClock")

    if args.windowed:
        w, h = (int(n) for n in args.size.lower().split("x"))
        screen = pygame.display.set_mode((w, h))
    else:
        # Use the chosen monitor's real size. Asking for (0, 0) can produce a
        # window spanning several monitors on multi-screen desktops.
        sizes = pygame.display.get_desktop_sizes()
        display = min(max(args.display, 0), len(sizes) - 1)
        screen = pygame.display.set_mode(sizes[display], pygame.FULLSCREEN, display=display)
        pygame.mouse.set_visible(False)

    print(f"PiClock running at {screen.get_width()}x{screen.get_height()} - press Esc or q to quit.")
    clock = Clock(screen, h24=args.h24, seconds=not args.no_seconds)

    last_drawn = None
    # Time of a tap that may still turn into a double-tap. A single tap only
    # toggles 12/24h once the double-tap window has passed without a second.
    pending_tap = None
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    running = False
                elif event.key == pygame.K_t:
                    clock.toggle_24h()
                    last_drawn = None
                elif event.key == pygame.K_s:
                    clock.toggle_seconds()
                    last_drawn = None
                elif event.key == pygame.K_n:
                    clock.toggle_night()
                    last_drawn = None
            elif event.type == pygame.FINGERDOWN or (
                    # SDL also sends a mouse click for every touch; skip those
                    # so one tap isn't counted twice.
                    event.type == pygame.MOUSEBUTTONDOWN and not getattr(event, "touch", False)):
                t = time.monotonic()
                if pending_tap is not None and t - pending_tap <= DOUBLE_TAP_SECONDS:
                    pending_tap = None
                    clock.toggle_night()
                    last_drawn = None
                else:
                    pending_tap = t

        if pending_tap is not None and time.monotonic() - pending_tap > DOUBLE_TAP_SECONDS:
            pending_tap = None
            clock.toggle_24h()
            last_drawn = None

        now = datetime.now()
        stamp = now.replace(microsecond=0)
        if stamp != last_drawn:
            clock.draw(now)
            last_drawn = stamp

        # Only redraw when the second changes; sleep keeps CPU use near zero.
        time.sleep(0.05)

    pygame.quit()


if __name__ == "__main__":
    main()
