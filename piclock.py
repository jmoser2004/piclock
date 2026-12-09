#!/usr/bin/env python3
"""PiClock - a simple fullscreen pygame clock for the Raspberry Pi.

Controls:
    double-tap    open the settings menu (single taps do nothing)
    Esc / q       quit (Esc closes the menu when it's open)
    m             open/close the settings menu
    t             toggle 12/24-hour time
    n             toggle night colour scheme
    o             turn the screen off (double-tap or any key except q wakes it)
    s             toggle seconds

Settings (12/24h, seconds, colour scheme) are saved to
~/.config/piclock/settings.json whenever they change.
"""

import argparse
import json
import os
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

# Colour schemes, in the order they appear in the menu. "bg" stops run
# bottom to top. "night" is plain black with dim text that won't light up a
# bedroom.
THEMES = {
    "sunset": {
        "label": "Sunset",
        "bg": BG_STOPS,
        "time": (255, 255, 255),
        "date": (255, 238, 245),
        "shadow": (60, 20, 50),
        "shadow_alpha": 110,
    },
    "ocean": {
        "label": "Ocean",
        "bg": ["2bc0b4", "1f8fa8", "175f8c", "12386a", "0b1d40"],
        "time": (255, 255, 255),
        "date": (215, 240, 255),
        "shadow": (5, 20, 45),
        "shadow_alpha": 120,
    },
    "forest": {
        "label": "Forest",
        "bg": ["b5c96a", "6e9f4f", "3a7140", "1f4a33", "0f2a20"],
        "time": (255, 255, 240),
        "date": (230, 245, 215),
        "shadow": (10, 35, 20),
        "shadow_alpha": 120,
    },
    "mono": {
        "label": "Mono",
        "bg": ["2e2e33", "1c1c20", "111114"],
        "time": (238, 238, 238),
        "date": (165, 165, 170),
        "shadow": (0, 0, 0),
        "shadow_alpha": 140,
    },
    "night": {
        "label": "Night",
        # Plain black background with dark, faintly red-tinted grey text.
        "bg": ["000000", "000000"],
        "time": (88, 70, 70),
        "date": (66, 54, 54),
        # A shadow can't show on black, so it's switched off.
        "shadow": (0, 0, 0),
        "shadow_alpha": 0,
    },
}
DEFAULT_THEME = "sunset"
# Two taps closer together than this count as a double-tap.
DOUBLE_TAP_SECONDS = 0.35
# Close the menu by itself after this long without a tap.
MENU_TIMEOUT_SECONDS = 30


def default_settings_path():
    config_home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(config_home, "piclock", "settings.json")


def load_settings(path):
    """Return the saved settings dict, or {} if the file is missing or unreadable."""
    try:
        with open(path) as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        print(f"Ignoring unreadable settings file {path}: {e}")
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(path, settings):
    """Write settings atomically so a power cut can't leave a half-written file."""
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(settings, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except OSError as e:
        print(f"Couldn't save settings to {path}: {e}")


def parse_args():
    p = argparse.ArgumentParser(description="Fullscreen pygame clock")
    p.add_argument("--windowed", action="store_true", help="run in an 800x480 window")
    p.add_argument("--size", default="800x480", help="window size when --windowed (WxH)")
    # These two default to None so we can tell "not given" from a choice, and
    # only override the saved settings when they're actually passed.
    p.add_argument("--24h", dest="h24", action="store_true", default=None,
                   help="use 24-hour mode (overrides the saved setting)")
    p.add_argument("--no-seconds", dest="seconds", action="store_false", default=None,
                   help="hide seconds (overrides the saved setting)")
    p.add_argument("--settings", default=default_settings_path(),
                   help="settings file (default: %(default)s)")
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


def blit_shadowed(dest, theme, font, text, surf, rect):
    """Blit `surf` at `rect` over a soft drop shadow scaled to the font size."""
    if theme["shadow_alpha"]:
        shadow = font.render(text, True, theme["shadow"])
        shadow.set_alpha(theme["shadow_alpha"])
        offset = max(1, font.get_height() // 18)
        dest.blit(shadow, rect.move(offset, offset))
    dest.blit(surf, rect)


class Clock:
    def __init__(self, screen, h24, seconds, theme=DEFAULT_THEME):
        self.screen = screen
        self.h24 = h24
        self.seconds = seconds
        self.theme_name = DEFAULT_THEME
        # Theme to go back to when night mode is toggled off with the n key.
        self.day_theme = DEFAULT_THEME
        self.set_theme(theme if theme in THEMES else DEFAULT_THEME)
        self.backgrounds = {}  # rendered lazily, one per theme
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

    def settings(self):
        """The settings worth remembering between runs."""
        return {"h24": self.h24, "seconds": self.seconds, "theme": self.theme_name}

    def toggle_24h(self):
        self.h24 = not self.h24
        self.build_fonts()

    @property
    def theme(self):
        return THEMES[self.theme_name]

    def set_theme(self, name):
        self.theme_name = name
        if name != "night":
            self.day_theme = name

    def toggle_night(self):
        self.set_theme(self.day_theme if self.theme_name == "night" else "night")

    def background(self):
        if self.theme_name not in self.backgrounds:
            self.backgrounds[self.theme_name] = make_gradient(
                self.screen.get_size(), self.theme["bg"])
        return self.backgrounds[self.theme_name]

    def toggle_seconds(self):
        self.seconds = not self.seconds
        self.build_fonts()

    def blit_shadowed(self, font, text, surf, rect):
        blit_shadowed(self.screen, self.theme, font, text, surf, rect)

    def draw(self, now):
        self.screen.blit(self.background(), (0, 0))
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


class Menu:
    """Fullscreen settings menu with big touch targets."""

    BG = (16, 16, 22)
    PANEL = (38, 38, 48)
    TEXT = (235, 235, 240)
    MUTED = (140, 140, 155)
    ACCENT = (255, 165, 80)
    SWITCH_OFF = (80, 80, 95)
    OFF_BUTTON = (70, 30, 36)

    def __init__(self, screen):
        self.screen = screen
        w, h = screen.get_size()
        m = int(min(w, h) * 0.05)  # outer margin
        gap = int(h * 0.03)
        inner_w = w - 2 * m
        self.radius = max(6, h // 40)
        y = m

        # Header: title on the left, Done button on the right.
        header_h = int(h * 0.12)
        self.title_font = fit_font("Settings", inner_w // 2, header_h)
        self.title_pos = (m, y + header_h // 2)
        done_w = max(int(w * 0.2), header_h * 2)
        self.done_rect = pygame.Rect(w - m - done_w, y, done_w, header_h)
        y += header_h + gap

        # 24-hour clock row (the whole row is tappable).
        row_h = int(h * 0.14)
        self.body_font = fit_font("Turn screen off", inner_w // 2, int(row_h * 0.45))
        self.h24_rect = pygame.Rect(m, y, inner_w, row_h)
        y += row_h + gap

        # Colour scheme section label.
        label_h = int(h * 0.06)
        self.label_font = pygame.font.Font(None, label_h)
        self.scheme_label_pos = (m, y)
        y += label_h

        # Theme preview cards fill the space left above the screen-off button.
        off_h = int(h * 0.13)
        cards_h = h - m - off_h - gap - y
        n = len(THEMES)
        card_gap = max(4, gap // 2)
        card_w = (inner_w - card_gap * (n - 1)) // n
        name_h = int(cards_h * 0.24)
        preview_h = cards_h - name_h
        longest = max((t["label"] for t in THEMES.values()), key=len)
        name_font = fit_font(longest, int(card_w * 0.85), int(name_h * 0.7))
        sample_font = fit_font("12:34", int(card_w * 0.8), int(preview_h * 0.55))
        self.cards = []
        for i, (name, theme) in enumerate(THEMES.items()):
            rect = pygame.Rect(m + i * (card_w + card_gap), y, card_w, cards_h)
            card = pygame.Surface(rect.size)
            card.fill(self.PANEL)
            card.blit(make_gradient((card_w, preview_h), theme["bg"]), (0, 0))
            sample = sample_font.render("12:34", True, theme["time"])
            blit_shadowed(card, theme, sample_font, "12:34", sample,
                          sample.get_rect(center=(card_w // 2, preview_h // 2)))
            label = name_font.render(theme["label"], True, self.TEXT)
            card.blit(label, label.get_rect(center=(card_w // 2, preview_h + name_h // 2)))
            self.cards.append((name, rect, card))
        y += cards_h + gap

        self.off_rect = pygame.Rect(m, y, inner_w, off_h)

    def hit(self, pos):
        """Return the action for a tap at `pos`, or None."""
        if self.done_rect.collidepoint(pos):
            return ("close",)
        if self.h24_rect.collidepoint(pos):
            return ("h24",)
        if self.off_rect.collidepoint(pos):
            return ("off",)
        for name, rect, _ in self.cards:
            if rect.collidepoint(pos):
                return ("theme", name)
        return None

    def draw_text(self, font, text, color, **where):
        surf = font.render(text, True, color)
        self.screen.blit(surf, surf.get_rect(**where))

    def draw(self, clock):
        s = self.screen
        s.fill(self.BG)

        self.draw_text(self.title_font, "Settings", self.TEXT, midleft=self.title_pos)
        pygame.draw.rect(s, self.PANEL, self.done_rect, border_radius=self.radius)
        self.draw_text(self.body_font, "Done", self.TEXT, center=self.done_rect.center)

        # 24-hour row with a toggle switch on the right.
        r = self.h24_rect
        pad = r.height // 4
        pygame.draw.rect(s, self.PANEL, r, border_radius=self.radius)
        self.draw_text(self.body_font, "24-hour clock", self.TEXT,
                       midleft=(r.x + pad, r.centery))
        sw_h = r.height // 2
        sw = pygame.Rect(0, 0, int(sw_h * 1.9), sw_h)
        sw.midright = (r.right - pad, r.centery)
        pygame.draw.rect(s, self.ACCENT if clock.h24 else self.SWITCH_OFF, sw,
                         border_radius=sw_h // 2)
        knob_r = sw_h // 2 - max(2, sw_h // 10)
        knob_x = sw.right - sw_h // 2 if clock.h24 else sw.left + sw_h // 2
        pygame.draw.circle(s, self.TEXT, (knob_x, sw.centery), knob_r)

        self.draw_text(self.label_font, "Colour scheme", self.MUTED,
                       topleft=self.scheme_label_pos)
        for name, rect, card in self.cards:
            s.blit(card, rect)
            if name == clock.theme_name:
                border = max(3, rect.width // 40)
                pygame.draw.rect(s, self.ACCENT, rect.inflate(border * 2, border * 2), border)
            else:
                pygame.draw.rect(s, self.SWITCH_OFF, rect, 1)

        pygame.draw.rect(s, self.OFF_BUTTON, self.off_rect, border_radius=self.radius)
        self.draw_text(self.body_font, "Turn screen off", self.TEXT,
                       center=self.off_rect.center)

        pygame.display.flip()


def tap_position(event, screen):
    """Screen pixel position of a FINGERDOWN or MOUSEBUTTONDOWN event."""
    if event.type == pygame.FINGERDOWN:
        w, h = screen.get_size()
        return int(event.x * w), int(event.y * h)
    return event.pos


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
    saved = load_settings(args.settings)

    def pick(flag, key, default):
        if flag is not None:
            return flag
        value = saved.get(key, default)
        return value if isinstance(value, type(default)) else default

    clock = Clock(screen,
                  h24=pick(args.h24, "h24", False),
                  seconds=pick(args.seconds, "seconds", True),
                  theme=pick(None, "theme", DEFAULT_THEME))
    last_saved = clock.settings()

    menu = Menu(screen)

    # "clock", "menu" or "off" (whole screen black).
    mode = "clock"
    dirty = True  # force a redraw on the next pass
    last_drawn = None
    # Time of the previous tap, for spotting double-taps on the clock.
    last_tap = None
    last_menu_activity = 0.0
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_q:
                    running = False
                elif event.key == pygame.K_ESCAPE:
                    if mode == "clock":
                        running = False
                    else:
                        mode = "clock"
                elif mode == "off":
                    mode = "clock"  # any other key wakes the screen
                elif event.key == pygame.K_m:
                    mode = "clock" if mode == "menu" else "menu"
                    last_menu_activity = time.monotonic()
                elif event.key == pygame.K_o:
                    mode = "off"
                elif event.key == pygame.K_t:
                    clock.toggle_24h()
                elif event.key == pygame.K_s:
                    clock.toggle_seconds()
                elif event.key == pygame.K_n:
                    clock.toggle_night()
                dirty = True
            elif event.type == pygame.FINGERDOWN or (
                    # SDL also sends a mouse click for every touch; skip those
                    # so one tap isn't counted twice.
                    event.type == pygame.MOUSEBUTTONDOWN and not getattr(event, "touch", False)):
                t = time.monotonic()
                if mode == "menu":
                    last_menu_activity = t
                    action = menu.hit(tap_position(event, screen))
                    if action is None:
                        continue
                    if action[0] == "close":
                        mode = "clock"
                    elif action[0] == "h24":
                        clock.toggle_24h()
                    elif action[0] == "theme":
                        clock.set_theme(action[1])
                    elif action[0] == "off":
                        mode = "off"
                        last_tap = None
                    dirty = True
                elif last_tap is not None and t - last_tap <= DOUBLE_TAP_SECONDS:
                    # Double-tap: the clock opens the menu, off mode wakes up.
                    last_tap = None
                    mode = "menu" if mode == "clock" else "clock"
                    last_menu_activity = t
                    dirty = True
                else:
                    last_tap = t  # a single tap on its own does nothing

        if mode == "menu" and time.monotonic() - last_menu_activity > MENU_TIMEOUT_SECONDS:
            mode = "clock"
            dirty = True

        if mode == "clock":
            now = datetime.now()
            stamp = now.replace(microsecond=0)
            if dirty or stamp != last_drawn:
                clock.draw(now)
                last_drawn = stamp
        elif dirty:
            if mode == "menu":
                menu.draw(clock)
            else:
                screen.fill((0, 0, 0))
                pygame.display.flip()
        dirty = False

        # Save only when something actually changed, to spare the SD card.
        if clock.settings() != last_saved:
            last_saved = clock.settings()
            save_settings(args.settings, last_saved)

        # Only redraw when something changes; sleep keeps CPU use near zero.
        time.sleep(0.05)

    pygame.quit()


if __name__ == "__main__":
    main()
