#!/usr/bin/env python3
"""PiClock - a simple fullscreen pygame clock for the Raspberry Pi.

Controls:
    double-tap    open the settings menu (single taps do nothing);
                  double-tap outside the menu to close it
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
import math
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

# Colour schemes, in the order they appear in the menu (night first). "bg"
# stops run bottom to top. "night" is plain black with dim text that won't
# light up a bedroom.
THEMES = {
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
        """Render the clock to the screen (the caller flips the display)."""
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


class Menu:
    """Settings panel floating over the (dimmed) clock, with big touch targets."""

    PANEL_BG = (24, 24, 32)
    PANEL_EDGE = (70, 70, 88)
    ROW = (42, 42, 54)
    TEXT = (235, 235, 240)
    MUTED = (140, 140, 155)
    ACCENT = (255, 165, 80)
    SWITCH_OFF = (80, 80, 95)
    CLOSE = (215, 55, 60)
    OFF_BUTTON = (70, 30, 36)
    # How many theme cards are visible at once; the fraction leaves part of
    # the next card peeking in so it's obvious the row scrolls.
    CARDS_VISIBLE = 3.35

    def __init__(self, screen):
        self.screen = screen
        w, h = screen.get_size()
        self.panel = pygame.Rect(0, 0, int(w * 0.84), int(h * 0.86))
        self.panel.center = (w // 2, h // 2)
        pw, ph = self.panel.size
        pad = int(min(pw, ph) * 0.05)
        gap = int(ph * 0.03)
        inner_w = pw - 2 * pad
        x = self.panel.x + pad
        y = self.panel.y + pad
        self.radius = max(6, h // 40)

        # Everything except the theme cards: the dimmed clock behind the panel
        # plus the panel's fixed contents. Rebuilt only when the time or a
        # setting changes, so scrolling frames just blit it and redraw the cards.
        self.backdrop = pygame.Surface((w, h))
        self.backdrop_key = None
        self.dim = pygame.Surface((w, h))
        self.dim.set_alpha(175)

        # Header: title on the left, round red close button on the right.
        header_h = int(ph * 0.13)
        self.title_font = fit_font("Settings", inner_w // 2, header_h)
        self.title_pos = (x, y + header_h // 2)
        self.close_r = int(header_h * 0.45)
        self.close_center = (self.panel.right - pad - self.close_r, y + header_h // 2)
        # Generous hit box around the button so it's easy to tap.
        self.close_rect = pygame.Rect(0, 0, self.close_r * 3, self.close_r * 3)
        self.close_rect.center = self.close_center
        y += header_h + gap

        # 24-hour clock row (the whole row is tappable).
        row_h = int(ph * 0.15)
        self.body_font = fit_font("Turn screen off", inner_w // 2, int(row_h * 0.45))
        self.h24_rect = pygame.Rect(x, y, inner_w, row_h)
        y += row_h + gap

        # Colour scheme section label.
        label_h = int(ph * 0.065)
        self.label_font = pygame.font.Font(None, label_h)
        self.scheme_label_pos = (x, y)
        y += label_h

        # Side-scrolling row of theme cards, filling the space above the
        # screen-off button.
        off_h = int(ph * 0.14)
        cards_h = self.panel.bottom - pad - off_h - gap - y
        self.carousel = pygame.Rect(x, y, inner_w, cards_h)
        self.card_gap = max(4, gap // 2)
        visible_gaps = int(self.CARDS_VISIBLE)
        card_w = int((inner_w - self.card_gap * visible_gaps) / self.CARDS_VISIBLE)
        name_h = int(cards_h * 0.24)
        preview_h = cards_h - name_h
        longest = max((t["label"] for t in THEMES.values()), key=len)
        name_font = fit_font(longest, int(card_w * 0.85), int(name_h * 0.7))
        sample_font = fit_font("12:34", int(card_w * 0.8), int(preview_h * 0.55))
        self.cards = []  # (theme name, x offset within the row, surface)
        for i, (name, theme) in enumerate(THEMES.items()):
            card = pygame.Surface((card_w, cards_h))
            card.fill(self.ROW)
            card.blit(make_gradient((card_w, preview_h), theme["bg"]), (0, 0))
            sample = sample_font.render("12:34", True, theme["time"])
            blit_shadowed(card, theme, sample_font, "12:34", sample,
                          sample.get_rect(center=(card_w // 2, preview_h // 2)))
            label = name_font.render(theme["label"], True, self.TEXT)
            card.blit(label, label.get_rect(center=(card_w // 2, preview_h + name_h // 2)))
            self.cards.append((name, i * (card_w + self.card_gap), card))
        self.card_w = card_w
        content_w = len(self.cards) * card_w + (len(self.cards) - 1) * self.card_gap
        self.max_scroll = max(0, content_w - inner_w)
        # Scroll position is a float so slow drags and easing move smoothly
        # instead of in whole-pixel jumps.
        self.scroll = 0.0
        self.velocity = 0.0  # px/s while coasting after a flick
        self.target = None   # where an eased scroll (wheel, reveal) is heading
        # A press that moves further than this sideways is a drag, not a tap.
        self.drag_threshold = max(8, w // 80)
        # Soft fades at the row's edges when there's more to scroll to.
        fade_w = max(8, card_w // 5)
        self.fade_left = pygame.Surface((fade_w, cards_h), pygame.SRCALPHA)
        for i in range(fade_w):
            alpha = round(255 * (1 - i / fade_w))
            pygame.draw.line(self.fade_left, (*self.PANEL_BG, alpha), (i, 0), (i, cards_h))
        self.fade_right = pygame.transform.flip(self.fade_left, True, False)
        y += cards_h + gap

        self.off_rect = pygame.Rect(x, y, inner_w, off_h)

    # Kinetic scrolling: how fast a flick slows down (per second, exponential),
    # the speed below which it stops, and how quickly eased scrolls settle.
    FRICTION = 4.0
    MIN_VELOCITY = 30.0
    EASE_RATE = 14.0

    def clamp(self, value):
        return max(0.0, min(float(self.max_scroll), value))

    def stop(self):
        """Cancel any coasting or eased scroll (e.g. a finger touched down)."""
        self.velocity = 0.0
        self.target = None

    def set_scroll(self, value):
        self.scroll = self.clamp(value)

    def scroll_to(self, value, animate=True):
        if animate:
            self.velocity = 0.0
            self.target = self.clamp(value)
        else:
            self.stop()
            self.set_scroll(value)

    def scroll_by(self, dx):
        base = self.target if self.target is not None else self.scroll
        self.scroll_to(base + dx)

    def fling(self, velocity):
        self.target = None
        self.velocity = velocity if abs(velocity) >= self.MIN_VELOCITY else 0.0

    @property
    def animating(self):
        return self.velocity != 0.0 or self.target is not None

    def step(self, dt):
        """Advance coasting/easing by `dt` seconds."""
        if self.velocity:
            self.set_scroll(self.scroll + self.velocity * dt)
            self.velocity *= math.exp(-self.FRICTION * dt)
            if (abs(self.velocity) < self.MIN_VELOCITY
                    or self.scroll in (0.0, float(self.max_scroll))):
                self.velocity = 0.0
        elif self.target is not None:
            self.scroll += (self.target - self.scroll) * (1 - math.exp(-self.EASE_RATE * dt))
            if abs(self.target - self.scroll) < 0.5:
                self.scroll = self.target
                self.target = None

    def reveal(self, theme_name, animate=True):
        """Scroll just far enough that `theme_name`'s card is fully visible."""
        for name, offset, _ in self.cards:
            if name == theme_name:
                if offset < self.scroll:
                    self.scroll_to(offset, animate)
                elif offset + self.card_w > self.scroll + self.carousel.width:
                    self.scroll_to(offset + self.card_w - self.carousel.width, animate)

    def card_rect(self, offset):
        return pygame.Rect(self.carousel.x + offset - round(self.scroll), self.carousel.y,
                           self.card_w, self.carousel.height)

    def hit(self, pos):
        """Return the action for a tap at `pos`, or None."""
        if self.close_rect.collidepoint(pos):
            return ("close",)
        if self.h24_rect.collidepoint(pos):
            return ("h24",)
        if self.off_rect.collidepoint(pos):
            return ("off",)
        if self.carousel.collidepoint(pos):
            for name, offset, _ in self.cards:
                if self.card_rect(offset).collidepoint(pos):
                    return ("theme", name)
        return None

    def draw_text(self, font, text, color, **where):
        surf = font.render(text, True, color)
        self.screen.blit(surf, surf.get_rect(**where))

    def draw(self, clock, now):
        s = self.screen
        stamp = now.replace(microsecond=0)
        key = (stamp, tuple(sorted(clock.settings().items())))
        if key != self.backdrop_key:
            clock.draw(now)
            s.blit(self.dim, (0, 0))
            self.draw_static(clock)
            self.backdrop.blit(s, (0, 0))
            self.backdrop_key = key
        else:
            s.blit(self.backdrop, (0, 0))

        s.set_clip(self.carousel)
        for name, offset, card in self.cards:
            rect = self.card_rect(offset)
            if not rect.colliderect(self.carousel):
                continue
            s.blit(card, rect)
            if name == clock.theme_name:
                pygame.draw.rect(s, self.ACCENT, rect, max(3, rect.width // 35))
            else:
                pygame.draw.rect(s, self.SWITCH_OFF, rect, 1)
        if self.scroll > 0.5:
            s.blit(self.fade_left, self.carousel.topleft)
        if self.scroll < self.max_scroll - 0.5:
            s.blit(self.fade_right, self.fade_right.get_rect(topright=self.carousel.topright))
        s.set_clip(None)

    def draw_static(self, clock):
        """Draw the panel and everything on it except the theme cards."""
        s = self.screen
        pygame.draw.rect(s, self.PANEL_BG, self.panel, border_radius=self.radius * 2)
        pygame.draw.rect(s, self.PANEL_EDGE, self.panel, 1, border_radius=self.radius * 2)

        self.draw_text(self.title_font, "Settings", self.TEXT, midleft=self.title_pos)
        pygame.draw.circle(s, self.CLOSE, self.close_center, self.close_r)
        arm = int(self.close_r * 0.42)
        cx, cy = self.close_center
        thick = max(2, self.close_r // 5)
        pygame.draw.line(s, self.TEXT, (cx - arm, cy - arm), (cx + arm, cy + arm), thick)
        pygame.draw.line(s, self.TEXT, (cx - arm, cy + arm), (cx + arm, cy - arm), thick)

        # 24-hour row with a toggle switch on the right.
        r = self.h24_rect
        pad = r.height // 4
        pygame.draw.rect(s, self.ROW, r, border_radius=self.radius)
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

        pygame.draw.rect(s, self.OFF_BUTTON, self.off_rect, border_radius=self.radius)
        self.draw_text(self.body_font, "Turn screen off", self.TEXT,
                       center=self.off_rect.center)


def pointer_event(event, screen):
    """Turn a touch or left-mouse event into ("down"|"move"|"up", pointer id, (x, y)).

    Returns None for anything else, including the mouse events SDL makes up
    for each touch (otherwise one tap would count twice).
    """
    finger_kinds = {pygame.FINGERDOWN: "down", pygame.FINGERMOTION: "move",
                    pygame.FINGERUP: "up"}
    mouse_kinds = {pygame.MOUSEBUTTONDOWN: "down", pygame.MOUSEMOTION: "move",
                   pygame.MOUSEBUTTONUP: "up"}
    if event.type in finger_kinds:
        w, h = screen.get_size()
        return (finger_kinds[event.type], ("finger", event.finger_id),
                (int(event.x * w), int(event.y * h)))
    if event.type in mouse_kinds and not getattr(event, "touch", False):
        if event.type != pygame.MOUSEMOTION and event.button != 1:
            return None
        return mouse_kinds[event.type], ("mouse",), event.pos
    return None


class App:
    def __init__(self, screen, clock, settings_path):
        self.screen = screen
        self.clock = clock
        self.menu = Menu(screen)
        self.settings_path = settings_path
        self.last_saved = clock.settings()
        self.mode = "clock"  # "clock", "menu" or "off" (whole screen black)
        self.dirty = True    # force a redraw on the next pass
        self.last_drawn = None
        # Time of the previous tap, for spotting double-taps.
        self.last_tap = None
        # The finger/mouse currently pressed in the menu, if any.
        self.press = None
        self.last_menu_activity = 0.0
        self.last_frame = time.monotonic()
        self.running = True

    def set_mode(self, mode):
        self.mode = mode
        self.last_tap = None
        self.press = None
        self.dirty = True
        if mode == "menu":
            self.last_menu_activity = time.monotonic()
            self.menu.reveal(self.clock.theme_name, animate=False)

    def is_double_tap(self, t):
        """Record a tap at time `t`; True if it completes a double-tap."""
        if self.last_tap is not None and t - self.last_tap <= DOUBLE_TAP_SECONDS:
            self.last_tap = None
            return True
        self.last_tap = t
        return False

    def handle_key(self, key):
        if key == pygame.K_q:
            self.running = False
        elif key == pygame.K_ESCAPE:
            if self.mode == "clock":
                self.running = False
            else:
                self.set_mode("clock")
        elif self.mode == "off":
            self.set_mode("clock")  # any other key wakes the screen
        elif key == pygame.K_m:
            self.set_mode("clock" if self.mode == "menu" else "menu")
        elif key == pygame.K_o:
            self.set_mode("off")
        elif key == pygame.K_t:
            self.clock.toggle_24h()
        elif key == pygame.K_s:
            self.clock.toggle_seconds()
        elif key == pygame.K_n:
            self.clock.toggle_night()
        self.dirty = True

    def handle_pointer(self, kind, pid, pos):
        t = time.monotonic()
        if self.mode != "menu":
            # On the clock or the blank screen, only double-taps do anything:
            # they open the menu or wake the screen respectively.
            if kind == "down" and self.is_double_tap(t):
                self.set_mode("menu" if self.mode == "clock" else "clock")
            return

        self.last_menu_activity = t
        menu = self.menu
        if kind == "down":
            if not menu.panel.collidepoint(pos):
                # Double-tapping outside the panel closes the menu.
                if self.is_double_tap(t):
                    self.set_mode("clock")
            elif self.press is None:
                in_carousel = menu.carousel.collidepoint(pos)
                # Touching a coasting row catches it; that touch is never a tap.
                caught = in_carousel and menu.animating
                if in_carousel:
                    menu.stop()
                self.press = {"id": pid, "pos": pos, "scroll": menu.scroll, "drag": False,
                              "caught": caught, "in_carousel": in_carousel,
                              "samples": [(t, pos[0])]}
            return

        press = self.press
        if press is None or pid != press["id"]:
            return
        if kind == "move":
            dx = pos[0] - press["pos"][0]
            if not press["in_carousel"]:
                return
            if not press["drag"] and abs(dx) > menu.drag_threshold:
                # Start dragging from here so the row doesn't jump by the
                # threshold distance.
                press["drag"] = True
                press["origin"] = pos[0]
                press["scroll"] = menu.scroll
            if press["drag"]:
                menu.set_scroll(press["scroll"] - (pos[0] - press["origin"]))
                self.record_sample(press, t, pos[0])
                self.dirty = True
        elif kind == "up":
            self.press = None
            if press["drag"]:
                self.record_sample(press, t, pos[0])
                menu.fling(-self.drag_velocity(press, t))
                self.dirty = True
                return
            if press["caught"]:
                return
            # A tap acts on release, and only if it wasn't a drag and the
            # finger is still on the thing it pressed.
            action = menu.hit(press["pos"])
            if action is None or action != menu.hit(pos):
                return
            if action[0] == "close":
                self.set_mode("clock")
            elif action[0] == "h24":
                self.clock.toggle_24h()
            elif action[0] == "theme":
                self.clock.set_theme(action[1])
                menu.reveal(action[1])
            elif action[0] == "off":
                self.set_mode("off")
            self.dirty = True

    # Flick speed is measured over the last part of the drag only.
    VELOCITY_WINDOW = 0.1

    def record_sample(self, press, t, x):
        samples = press["samples"]
        # Events arrive in batches, so several can share a timestamp; keep
        # only the latest position for each.
        if samples and samples[-1][0] == t:
            samples[-1] = (t, x)
        else:
            samples.append((t, x))
        while len(samples) > 2 and t - samples[1][0] > self.VELOCITY_WINDOW:
            samples.pop(0)

    def drag_velocity(self, press, t):
        """Finger speed in px/s at release (0 if it paused before lifting)."""
        samples = [s for s in press["samples"] if t - s[0] <= self.VELOCITY_WINDOW * 1.5]
        if len(samples) < 2:
            return 0.0
        (t0, x0), (t1, x1) = samples[0], samples[-1]
        if t1 - t0 <= 0:
            return 0.0
        return (x1 - x0) / (t1 - t0)

    def handle(self, event):
        if event.type == pygame.QUIT:
            self.running = False
        elif event.type == pygame.KEYDOWN:
            self.handle_key(event.key)
        elif event.type == pygame.MOUSEWHEEL and self.mode == "menu":
            self.menu.scroll_by((event.x - event.y) * self.menu.card_w // 3)
            self.last_menu_activity = time.monotonic()
            self.dirty = True
        else:
            p = pointer_event(event, self.screen)
            if p is not None:
                self.handle_pointer(*p)

    def update(self):
        t = time.monotonic()
        dt = min(t - self.last_frame, 0.1)
        self.last_frame = t
        if self.mode == "menu" and self.menu.animating:
            self.menu.step(dt)
            self.last_menu_activity = t
            self.dirty = True

        if (self.mode == "menu" and self.press is None
                and time.monotonic() - self.last_menu_activity > MENU_TIMEOUT_SECONDS):
            self.set_mode("clock")

        now = datetime.now()
        stamp = now.replace(microsecond=0)
        if self.mode == "off":
            if self.dirty:
                self.screen.fill((0, 0, 0))
                pygame.display.flip()
        elif self.dirty or stamp != self.last_drawn:
            # The clock keeps ticking behind the menu, so redraw both modes
            # each second.
            if self.mode == "menu":
                self.menu.draw(self.clock, now)
            else:
                self.clock.draw(now)
            pygame.display.flip()
            self.last_drawn = stamp
        self.dirty = False

        # Save only when something actually changed, to spare the SD card.
        if self.clock.settings() != self.last_saved:
            self.last_saved = self.clock.settings()
            save_settings(self.settings_path, self.last_saved)

    def run(self):
        while self.running:
            for event in pygame.event.get():
                self.handle(event)
            self.update()
            # Sleep keeps CPU use near zero; wake more often mid-drag or
            # while the row is coasting so scrolling stays smooth.
            busy = self.press or (self.mode == "menu" and self.menu.animating)
            time.sleep(0.008 if busy else 0.05)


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
    App(screen, clock, args.settings).run()
    pygame.quit()


if __name__ == "__main__":
    main()
