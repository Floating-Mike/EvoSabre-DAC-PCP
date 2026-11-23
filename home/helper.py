import telnetlib
import configparser
import json
import socket
import netifaces
import sys
import os
import time
import urllib.parse
from datetime import datetime

from PIL import Image, ImageDraw, ImageFont

import requests

# importing module
import logging


def get_default_gateway_inteface(timeout=120, interval=2):
    """IPv4 default-route interface, waiting out boot-time DHCP.

    A PCP user-command slot runs before the network is up; without a route
    there is nothing to display, so wait (bounded) instead of KeyError.
    Interface-agnostic: covers wired and wifi DHCP alike. Raises
    RuntimeError after `timeout` seconds so a dead network fails loudly.
    """
    waited = 0
    last_error = None
    while True:
        try:
            return netifaces.gateways()["default"][netifaces.AF_INET][1]
        except Exception as e:  # no route yet at boot
            last_error = e
            if waited == 0:
                logger.info("No default route yet, waiting for network ...")
            elif waited % 30 == 0:
                logger.info("Still waiting for network (%ds) ...", waited)
            if waited >= timeout:
                raise RuntimeError(
                    "No IPv4 default route after %ds" % timeout
                ) from last_error
            time.sleep(interval)
            waited += interval


def process_params(item):
    for params in sys.argv:
        key = params.split("=")[0]
        if key.upper() == item:
            return str(params.split("=")[1])
    return ""


def get_pcp_config(value):
    for line in open("/usr/local/etc/pcp/pcp.cfg"):
        if line.split("=")[0] == value:
            return line.split("=")[1].replace('"', "").rstrip()
    return ""


Log_Format = "%(levelname)s %(asctime)s - %(message)s"

# Creating an object
logger = logging.getLogger("oled")

# Setting the threshold of logger
# logger.setLevel(logging.INFO)

# ignore REQUESTS debug messages
logging.getLogger("REQUESTS").setLevel(logging.ERROR)


def get_lat_lng():
    try:
        url = "https://ipecho.io/my"
        # timeout: boot-time DNS can stall indefinitely otherwise.
        response = requests.get(url, timeout=5).json()
        return float(response["latitude"]), float(response["longitude"])
    except Exception:
        return 0.0, 0.0


def get_sunrise_data(lat, lng):
    try:
        url = (
            "https://api.sunrise-sunset.org/json?lat="
            + str(lat)
            + "&lng="
            + str(lng)
            + "&formatted=0"
        )
        response = requests.get(url, timeout=5).json()
    except Exception:
        return "unknown", "unknown"

    status = response["status"]
    if status != "OK":
        return "unknown", "unknown"

    return datetime.fromisoformat(
        response["results"]["sunrise"]
    ), datetime.fromisoformat(response["results"]["sunset"])


def daynight(date, lat, lng):
    global sunrise
    global sunset

    if lat == 0 or lng == 0:
        return "unknown"

    try:
        if sunrise.strftime("%d") != date.strftime("%d"):
            # date is from a different day to the last sunrise data, so refresh
            logger.debug("Getting new dusk/dawn data for new day")
            sunrise, sunset = get_sunrise_data(lat, lng)
            logger.debug("Sunrise: %s, Sunset: %s", sunrise, sunset)
    except Exception:
        # No sunrise data currently
        logger.debug("Dusk/Dawn data not set.  Getting new data")
        sunrise, sunset = get_sunrise_data(lat, lng)
        logger.debug("Sunrise: %s, Sunset: %s", sunrise, sunset)

    if sunrise == "unknown":
        return "unknown"

    if date < sunrise:
        return "night"
    elif date > sunrise and date < sunset:
        return "day"
    else:
        return "night"


def set_contrast(daynight, contrast_day, contrast_night, device):
    try:
        if contrast_day < 0 or contrast_day > 255:
            logger.warn("Day Contrast must be between 0 & 255")
            contrast_day = 255

        if contrast_night < 0 or contrast_night > 255:
            logger.warn("Night Contrast must be between 0 & 255")
            contrast_night = 255

        if daynight == "day":
            logger.debug("Setting daytime contrast: %s", contrast_day)
            contrast = contrast_day

        elif daynight == "night":
            logger.debug("Setting nighttime contrast: %s", contrast_night)
            contrast = contrast_night

        else:
            logger.debug("Setting default contrast: %s", contrast_day)
            contrast = contrast_day

        device.contrast(contrast)
    except Exception:
        logger.error("Unable to set device Contrast")


def lms_request(lms_ip, lms_port, playermac, params, field=""):
    data = (
        '{ "id": 1, "method": "slim.request", "params": ["'
        + playermac
        + '", ['
        + params
        + "]]}"
    )
    # logger.debug("data is %s", data)
    if len(field) > 0:
        response = requests.post(
            "http://" + lms_ip + ":" + str(lms_port) + "/jsonrpc.js",
            data=data,
            timeout=5,
        ).json()["result"][field]
    else:
        response = requests.post(
            "http://" + lms_ip + ":" + str(lms_port) + "/jsonrpc.js",
            data=data,
            timeout=5,
        ).json()["result"]

    return response


# Method to read config file settings
def read_config():
    config_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "oled4pcp.cfg")
    )
    config = configparser.ConfigParser()
    config.read(config_path)
    _fold_default_section(config)
    return config


def make_font(name, size):
    font_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "fonts", name))
    return ImageFont.truetype(font_path, size)


def new_image(device, w, h):
    return Image.new(device.mode, (max(1, int(w)), max(1, int(h))))


def parse_int_tuple(input):
    return tuple(int(k.strip()) for k in input[1:-1].split(","))


def parse_tuple(input):
    return tuple(k.strip() for k in input[1:-1].split(","))


class TextImage:
    def __init__(self, device, text, font, fill="white"):
        # with canvas(device) as draw:
        # w, h = draw.textsize(text, font)

        # Change to getsize to try and workaround screen blink on canvas draw
        # w, h = font.getsize(text)
        # logger.info("Width %d, height %d", w, h)

        # with canvas(device) as draw:
        # left, top, right, bottom = draw.textbbox((0, 0), text, font)
        # logger.info("draw left %d, top %d, right %d, bottom %d", left, top, right, bottom)
        # w, h = right - left, bottom - top

        # left, top, right, bottom = font.getbbox(text)

        # logger.info("BBox left %d, top %d, right %d, bottom %d", left, top, right, bottom)

        # logger.info("getLength %d", font.getlength(text))

        tempimage = Image.new(device.mode, device.size)
        draw = ImageDraw.Draw(tempimage)
        left, top, right, bottom = draw.textbbox((0, 0), text, font)
        # logger.info("draw left %d, top %d, right %d, bottom %d", left, top, right, bottom)
        del draw
        del tempimage

        w = right + 2
        h = bottom

        self.image = Image.new(device.mode, (w, h))
        draw = ImageDraw.Draw(self.image)
        # draw.rectangle((left,top,right,bottom),outline="white")
        draw.text((1, 0), text, font=font, fill=fill)
        del draw
        self.width = w
        self.height = h


class Synchroniser:
    def __init__(self):
        self.synchronised = {}

    def busy(self, task):
        self.synchronised[id(task)] = False

    def ready(self, task):
        self.synchronised[id(task)] = True

    def is_synchronised(self):
        for task in self.synchronised.items():
            if task[1] is False:
                return False
        return True


class Scroller:
    WAIT_SCROLL = 1
    SCROLLING = 2
    WAIT_REWIND = 3
    WAIT_SYNC = 4
    PRE_RENDER = 5

    def __init__(
        self,
        image_composition,
        rendered_image,
        scroll_delay,
        synchroniser,
        scroll_speed,
    ):
        self.image_composition = image_composition
        self.speed = scroll_speed
        self.image_x_pos = 0
        self.rendered_image = rendered_image
        self.image_composition.add_image(rendered_image)
        self.max_pos = rendered_image.width - image_composition().width
        self.delay = scroll_delay
        self.ticks = 0
        self.state = self.WAIT_SCROLL
        self.synchroniser = synchroniser
        self.render()
        self.synchroniser.busy(self)
        self.cycles = 0
        self.must_scroll = self.max_pos > 0

    def __del__(self):
        # Image may already be gone (clear_page_handles removes it first);
        # destructor must never raise. ponytail: broad catch, GC context.
        try:
            self.image_composition.remove_image(self.rendered_image)
        except Exception:
            pass

    def tick(self, redraw=True):
        # Repeats the following sequence:
        #  wait - scroll - wait - rewind -> sync with other scrollers -> wait
        if self.state == self.WAIT_SCROLL:
            if not self.is_waiting():
                self.cycles += 1
                self.state = self.SCROLLING
                self.synchroniser.busy(self)

        elif self.state == self.WAIT_REWIND:
            if not self.is_waiting():
                self.synchroniser.ready(self)
                self.state = self.WAIT_SYNC

        elif self.state == self.PRE_RENDER:
            self.state = self.WAIT_SYNC

        elif self.state == self.WAIT_SYNC:
            if self.synchroniser.is_synchronised():
                if self.must_scroll:
                    if redraw:
                        self.image_x_pos = 0
                        self.render()
                self.state = self.WAIT_SCROLL

        elif self.state == self.SCROLLING:
            if self.image_x_pos < self.max_pos:
                if self.must_scroll:
                    self.render()
                    self.image_x_pos += self.speed
            else:
                # scroll has.completed
                self.state = self.WAIT_REWIND
        return self.state

    def render(self):
        self.rendered_image.offset = (self.image_x_pos, 0)

    def is_waiting(self):
        self.ticks += 1
        if self.ticks > self.delay:
            self.ticks = 0
            return False
        return True

    def get_cycles(self):
        return self.cycles


def draw_text_centered(draw, y, text, myfont, display):
    text_width, text_height = draw.textsize(text, font=myfont)
    draw.text(((display.width - text_width) / 2, y), text, font=myfont, fill="white")


def draw_multiline_text_centered(draw, text, myfont, display):
    # text_width, text_height = draw.multiline_textsize(text,font=myfont)

    char, char, text_width, text_height = draw.multiline_textbbox(
        (0, 0), text, font=myfont
    )

    draw.text(
        ((display.width - text_width) / 2, (display.height - text_height) / 2),
        text,
        font=myfont,
        fill="white",
        align="center",
    )


class SongData:
    file_type = ""
    fixed_volume = False
    sample_size = ""
    sample_rate = ""
    bitrate = ""
    duration = 0
    elapsed_time = 0
    volume = ""
    artist = ""
    title = ""
    mode = ""
    album = ""
    remote_title = ""
    # Extended metadata (LMS status keys verbatim). power decides off vs stopped.
    power = 1
    genre = ""
    year = ""
    tracknum = ""
    disc = ""
    url = ""
    current_title = ""
    player_name = ""
    playlist_index = ""
    playlist_tracks = ""


# ---------------------------------------------------------------------------
# Display templates: {placeholders} with optional {key|fallback}.
# Names match LMS status JSON keys verbatim; a few awkward keys get aliases
# (see CONTEXT_ALIASES). Unknown keys render as "" (or the fallback).
# After substitution, orphan leading/trailing separators (" - Title" when
# {artist} is empty) are stripped and whitespace collapsed.
# ---------------------------------------------------------------------------

import re as _re

_TEMPLATE_RE = _re.compile(r"\{([^{}]+)\}")
_LEAD_SEP_RE = _re.compile(r"^[\s\-\–\—/|:]+\s*")
_TRAIL_SEP_RE = _re.compile(r"\s*[\s\-\–\—/|:]+\s*$")
_MULTI_SPACE_RE = _re.compile(r"\s{2,}")

# Friendly template name -> verbatim LMS status key. Templates may use
# either spelling: the friendly name resolves through this table, the LMS
# key hits the context directly. LMS keys are canonical.
CONTEXT_ALIASES = {
    "elapsed": "time",
    "volume": "mixer volume",
    "filetype": "type",
}

PAUSE_GLYPH = "\uf04c"


def format_mmss(secs):
    # Same "%2d:%02d" style the old footer used, so upgraded screens match.
    try:
        secs = float(secs)
    except Exception:
        return ""
    if secs < 0:
        secs = 0
    return "%2d:%02d" % (int(secs // 60), int(secs % 60))


def _lookup(ctx, key):
    key = key.strip()
    if key in ctx:
        return ctx[key]
    if key in CONTEXT_ALIASES and CONTEXT_ALIASES[key] in ctx:
        return ctx[CONTEXT_ALIASES[key]]
    # dotted sys.* keys live flat in the dict already; nothing more to do
    return ""


def render_template(template, ctx):
    if not template:
        return ""

    def _sub(m):
        expr = m.group(1)
        parts = expr.split("|")
        val = _lookup(ctx, parts[0])
        val = "" if val is None else str(val)
        if val == "" and len(parts) > 1:
            # first non-empty fallback wins
            for fb in parts[1:]:
                if fb != "":
                    return fb
            return ""
        return val

    out = _TEMPLATE_RE.sub(_sub, template)
    out = _MULTI_SPACE_RE.sub(" ", out)
    out = _LEAD_SEP_RE.sub("", out)
    out = _TRAIL_SEP_RE.sub("", out)
    return out.strip()


def build_context(song, sysinfo=None):
    """Flat placeholder dict. LMS keys verbatim + aliases + formatted helpers.

    song: SongData. sysinfo: dict with time/ip/lms_name/wifi keys (optional).
    Future providers (e.g. Kodi when the player is off) just fill the same
    track slots, so templates don't change. ponytail: first provider to set
    a key wins; explicit {kodi.x}/{lms.x} prefixes only if ever ambiguous.
    """
    sysinfo = sysinfo or {}
    try:
        elapsed = float(getattr(song, "elapsed_time", 0) or 0)
    except Exception:
        elapsed = 0
    try:
        duration = float(getattr(song, "duration", 0) or 0)
    except Exception:
        duration = 0
    remaining = max(0, duration - elapsed) if duration else 0
    bitrate = getattr(song, "bitrate", "")
    samplerate = getattr(song, "sample_rate", "")
    # Legacy tech-line joining: " / <bitrate>" only when a samplerate exists.
    bitrate_val = (" / " + str(bitrate)) if (samplerate and bitrate) else str(bitrate or "")
    dura_val = (" / " + format_mmss(duration)) if duration else ""
    ctx = {
        "title": getattr(song, "title", ""),
        "artist": getattr(song, "artist", ""),
        "album": getattr(song, "album", ""),
        "genre": getattr(song, "genre", ""),
        "year": getattr(song, "year", ""),
        "tracknum": getattr(song, "tracknum", ""),
        "disc": getattr(song, "disc", ""),
        "duration": getattr(song, "duration", 0),
        "bitrate": getattr(song, "bitrate", ""),
        "samplerate": getattr(song, "sample_rate", ""),
        "samplesize": getattr(song, "sample_size", ""),
        "type": getattr(song, "file_type", ""),
        "url": getattr(song, "url", ""),
        "remote_title": getattr(song, "remote_title", ""),
        "current_title": getattr(song, "current_title", ""),
        "mode": getattr(song, "mode", ""),
        "power": getattr(song, "power", 1),
        "volume": getattr(song, "volume", ""),
        "player_name": getattr(song, "player_name", ""),
        "playlist_index": getattr(song, "playlist_index", ""),
        "playlist_tracks": getattr(song, "playlist_tracks", ""),
        "time": elapsed,
        "elapsed": elapsed,
        "mixer volume": getattr(song, "volume", ""),
        "filetype": getattr(song, "file_type", ""),
        "elapsed_str": format_mmss(elapsed),
        "duration_str": format_mmss(duration) if duration else "",
        "remaining_str": format_mmss(remaining) if duration else "",
        "bitrate_val": bitrate_val,
        "dura_val": dura_val,
    }
    for k in ("time", "ip", "lms_name", "wifi", "player_mac", "lms_ip"):
        if k in sysinfo:
            ctx["sys." + k] = sysinfo[k]
    return ctx


def parse_bool(value, default=False):
    if value is None or value == "":
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "y", "on")


def resolve_state(power, mode):
    """Classic-style off / stopped / playing. power==0 -> off (even if mode
    says otherwise); mode play/pause -> playing; everything else -> stopped."""
    try:
        if str(power).strip().lower() in ("0", "false", "off", "no"):
            return "off"
        if int(power) == 0:
            return "off"
    except Exception:
        pass
    if str(mode or "").strip().lower() in ("play", "pause"):
        return "playing"
    if str(mode or "").strip().lower() not in ("stop", "stopped", ""):
        return "playing"
    # power missing/unknown (old servers): fall back to mode only
    return "stopped"


def state_section_name(config, state):
    """[state.off]/[state.stopped] fall back to each other when one is absent,
    so a single definition covers both (as today). Explicit `alias = <other>`
    inside the section wins over the fallback."""
    want = "state." + state
    real = real_section(config, want)
    if config.has_section(real):
        alias = cfg_opt(config, real, "alias", "").strip()
        if alias:
            alias = alias if alias.lower().startswith("state.") else "state." + alias
            areal = real_section(config, alias)
            if config.has_section(areal):
                return areal
        return real
    if state in ("stopped", "off"):
        other = "state.off" if state == "stopped" else "state.stopped"
        oreal = real_section(config, other)
        if config.has_section(oreal):
            return oreal
    return want  # absent: caller uses built-in defaults


def get_state_options(config, section):
    o = {}
    for k in ("pages", "rotate_secs", "wait_for_scroll"):
        v = cfg_opt(config, section, k, "")
        if v != "":
            o[k] = v
    o.setdefault("pages", "")
    o.setdefault("rotate_secs", "7.5")  # 150 legacy cycles x 0.05s
    o.setdefault("wait_for_scroll", "true")
    return o


def get_page_lines(config, page_section):
    """Read line1..lineN templates + per-line options. Returns [] if the
    section is absent. One row per N that defines any of lineN (left item),
    lineN_center or lineN_right."""
    lines = []
    real = real_section(config, page_section)
    if not config.has_section(real):
        return lines
    for i in range(1, 9):
        g = lambda k, d="": cfg_opt(config, real, k, d)
        left = g("line%d_left" % i) or g("line%d" % i)
        if left == "" and g("line%d_center" % i) == "" and g("line%d_right" % i) == "":
            break
        lines.append({
            "template": left,
            "center": g("line%d_center" % i),
            "right": g("line%d_right" % i),
            "h": g("line%d_h" % i, ""),
            "x": g("line%d_x" % i, ""),
            "size": g("line%d_size" % i, ""),
            "scale": g("line%d_scale" % i, ""),
            "fit_max": g("line%d_fit_max" % i, ""),
            "scroll": parse_bool(g("line%d_scroll" % i, "true"), True),
            "align": g("line%d_align" % i, "left").strip().lower() or "left",
            "valign": g("line%d_valign" % i, "top").strip().lower() or "top",
            "dy": g("line%d_dy" % i, "0"),
            "font": g("line%d_font" % i, ""),
            "center_font": g("line%d_center_font" % i, ""),
            "right_font": g("line%d_right_font" % i, ""),
        })
    return lines


def get_page_options(config, page_section):
    """progress_position: empty = no bar; 0 = top strip; k = after line k;
    >= number of lines = bottom strip. font/font_scale default the page's
    typeface and slot-relative size (see resolve_line_font)."""
    o = {"progress_position": "", "progress_h": "", "font": "", "font_scale": ""}
    for k in o:
        v = cfg_opt(config, page_section, k, "")
        if v != "":
            o[k] = v
    return o


def get_kodi_settings(config):
    """Plain dict for the kodi provider, or None when disabled.

    Present [kodi] section means intent: enabled defaults to true, but
    enabled=false, missing/empty host, or absent section all disable.
    Host accepts IP or hostname (passed through to requests). Bad numbers
    fall back to defaults; the provider stays defensive anyway.
    Main code passes this dict straight to kodi.fetch()/select_page_names
    so future providers can follow the same cfg-dict-in pattern."""
    sec = real_section(config, "kodi")
    if not config.has_section(sec):
        return None
    if not parse_bool(cfg_opt(config, sec, "enabled", "true"), True):
        return None
    host = cfg_opt(config, sec, "host", "").strip()
    if not host:
        return None
    port = _parse_value(cfg_opt(config, sec, "port", "8080"), int, 1, 65535)
    timeout = _parse_value(cfg_opt(config, sec, "timeout", "2"), float,
                           0.000001, None)
    polling = _parse_value(cfg_opt(config, sec, "polling_interval", "5"),
                           float, 0.1, None)
    return {
        "enabled": True,
        "host": host,
        "port": port if port is not None else 8080,
        "username": cfg_opt(config, sec, "username", ""),
        "password": cfg_opt(config, sec, "password", ""),
        "timeout": timeout if timeout is not None else 2.0,
        "polling_interval": polling if polling is not None else 5.0,
        "pages": cfg_opt(config, sec, "pages", ""),
        "pages_movie": cfg_opt(config, sec, "pages_movie", ""),
        "pages_tv": cfg_opt(config, sec, "pages_tv", ""),
        "rotate_secs": cfg_opt(config, sec, "rotate_secs", "7.5") or "7.5",
        "wait_for_scroll": cfg_opt(config, sec, "wait_for_scroll",
                                   "true") or "true",
    }


def distribute_heights(explicit, n):
    """One row-height system: explicit h% wins; unset rows split the rest
    equally. explicit: list of float/None, one per row."""
    fixed = sum(h for h in explicit if h is not None)
    unset = [i for i, h in enumerate(explicit) if h is None]
    out = [(h if h is not None else 0.0) for h in explicit]
    if unset:
        share = (100.0 - fixed) / len(unset)
        for i in unset:
            out[i] = share
    return out


VOLATILE_CONTEXT_KEYS = ("time", "elapsed", "elapsed_str", "remaining_str", "sys.time", "end_time")


def stable_context(ctx):
    """ctx copy with per-second ticking values blanked. Rendered templates
    from this decide scroller rebuilds / page rotation, so a clock tick
    doesn't reset scrolling (volatile text itself still refreshes)."""
    return {k: ("" if k in VOLATILE_CONTEXT_KEYS else v) for k, v in ctx.items()}


def slot_status_icon(template):
    """Status icon bound to a line item's value: 'volume' for {volume} items,
    'network' for {sys.ip} items, else None. These icons always meant those
    values (legacy drew them as one string with the text)."""
    for m in _TEMPLATE_RE.finditer(template or ""):
        key = m.group(1).split("|")[0].strip()
        if key in ("volume", "mixer volume"):
            return "volume"
        if key == "sys.ip":
            return "network"
    return None


def references_elapsed(template):
    """True if the template shows elapsed playback time (pause substitutes
    the glyph for exactly these items)."""
    for m in _TEMPLATE_RE.finditer(template or ""):
        if m.group(1).split("|")[0].strip().startswith("elapsed"):
            return True
    return False


def combine_items(texts, gap="   "):
    """Join non-empty items for the overflow scroll line."""
    return gap.join([t for t in texts if t != ""])


def progress_strip_y(position, slots, height, bar_h):
    """Y for a full-width overlay progress strip. slots: [(y, h)]."""
    try:
        pos = int(position)
    except Exception:
        return None
    if pos <= 0:
        return 0
    if pos >= len(slots):
        return height - bar_h
    return slots[pos - 1][0] + slots[pos - 1][1]


def layout_slots(heights_pct, content_h):
    """Row-height arithmetic. Slots stack top-down in [0, content_h).

    leftover = content_h - sum(slots) is spread as EQUAL gaps between rows
    (n-1 gaps; a lone row is centred). sum<100 -> airy gaps; sum>100 ->
    negative gaps, i.e. rows overlap (later rows paint over earlier ones).
    Returns [(y, h)] ints. ponytail: one global rule; per-row gap/overlap
    tweaks belong in lineN_dy, not in a per-gap matrix.
    """
    n = len(heights_pct)
    if n == 0:
        return []
    slots = [float(h) / 100.0 * content_h for h in heights_pct]
    leftover = content_h - sum(slots)
    if n == 1:
        y0 = int(round(leftover / 2.0)) if leftover > 0 else 0
        return [(y0, int(round(slots[0])))]
    gap = leftover / float(n - 1)
    out, y = [], 0.0
    for h in slots:
        out.append((int(round(y)), int(round(h))))
        y += h + gap
    return out


def valign_offset(valign, slot_h, text_h):
    v = (valign or "top").strip().lower()
    if v == "center":
        return (slot_h - text_h) // 2
    if v == "bottom":
        return slot_h - text_h
    return 0


def text_fits_width(text, font, max_width):
    try:
        return font.getlength(text) <= max_width
    except Exception:
        return True


def fit_font_size(font_name, text, max_size, max_width, min_size=8):
    """Largest size <= max_size at which text fits max_width. For big clocks
    (absolute size or fit_max) so seconds/12h/24h/font all fit without scrolling."""
    size = int(max_size)
    while size > int(min_size):
        f = make_font(font_name, size)
        try:
            if f.getlength(text) <= max_width:
                return f, size
        except Exception:
            return f, size
        size -= 1
    return make_font(font_name, int(min_size)), int(min_size)


# ---------------------------------------------------------------------------
# Font scales: size_px = round(slot_h_px * scale). Scales are ratios of the
# laid-out row height, so pages look the same on any panel height; lineN_size
# (absolute px) remains as an escape hatch.
# ---------------------------------------------------------------------------

DEFAULT_FONT_SCALE = 0.7
MIN_FONT_PX = 8
MIN_SCALE = 0.2
MAX_SCALE = 1.5


def parse_scale(value, default=DEFAULT_FONT_SCALE):
    v = _parse_value(value, float, MIN_SCALE, MAX_SCALE)
    return v if v is not None else default


def scale_to_px(slot_h, scale, min_px=MIN_FONT_PX):
    try:
        return max(int(min_px), int(round(float(slot_h) * float(scale))))
    except Exception:
        return int(min_px)


def resolve_line_font(line, slot_h, page, default_font, default_scale=DEFAULT_FONT_SCALE, slot=""):
    """(font_file, px), pure. Size: line size > line scale > page scale >
    default scale (display, else [DEFAULT]). File: line[/slot] > page >
    default. Most specific section wins throughout."""
    line = line or {}
    page = page or {}
    font_file = (line.get(slot + "_font") or "") if slot else ""
    font_file = font_file or line.get("font") or page.get("font") or default_font
    size = line.get("size", "")
    if str(size).strip() != "":
        try:
            return font_file, int(size)
        except Exception:
            pass
    raw = str(line.get("scale", "") or "").strip()
    if raw == "":
        raw = str(page.get("font_scale", "") or "").strip()
    try:
        default = float(default_scale)
    except Exception:
        default = DEFAULT_FONT_SCALE
    scale = parse_scale(raw, default) if raw != "" else default
    return font_file, scale_to_px(slot_h, scale)


# ---------------------------------------------------------------------------
# Screensaver: [screensaver] idle overlay shown after screensave_timeout when
# stopped/off. mode blank = black, animation = spinner, clock = moving time
# readout; absent section = animation at defaults. Sizes mirror page lines:
# size_px = round(panel_h * line_h/100 * font_scale), absolute size wins.
# The worst-case clock string is shrunk until it fits. Movement is a diagonal
# zigzag over every top-left point that keeps the worst-case box on screen,
# ping-ponged; a 1-wide/tall rect degenerates to a straight line.
# ---------------------------------------------------------------------------

SCREENSAVER_MODES = ("blank", "animation", "clock")
SCREENSAVER_MOVE_SECS = 60


def screensaver_step(idx, direction, length):
    """One ping-pong step along the travel path. Returns (idx, direction)."""
    if length <= 1:
        return idx, direction
    nxt = idx + direction
    if nxt >= length or nxt < 0:
        direction = -direction
        nxt = idx + direction
    return nxt, direction


_SAVER_KEYS = ("mode", "font", "line_h", "font_scale", "size",
               "clock_seconds", "clock_zero", "clock_12h")
_BOOL_WORDS = {"1": True, "true": True, "yes": True, "y": True, "on": True,
               "0": False, "false": False, "no": False, "n": False,
               "off": False}


def _saver_bool(config, key, default):
    """Warning bool reader sharing the single _warn parser."""
    v = _warn(config, "screensaver", key, bool)
    return v if v is not None else default


def get_screensaver_options(config, default_scale=DEFAULT_FONT_SCALE):
    """Parsed [screensaver] opts. Absent section = animation at defaults.
    Unknown options and invalid values log a warning and fall back. The
    section counts as page-level: an explicit font_scale wins, otherwise the
    display scale (already [DEFAULT]-backed) applies -- most specific wins."""
    try:
        fallback = float(default_scale)
    except Exception:
        fallback = DEFAULT_FONT_SCALE
    o = {"mode": "animation", "font": "", "line_h": "50", "font_scale": "",
         "size": "", "seconds": True, "zero": False, "h12": False,
         "size_px": 0, "row_h": 50.0, "scale": fallback}
    if not config.has_section(real_section(config, "screensaver")):
        return o
    ssec = real_section(config, "screensaver")
    for k in _explicit_keys(config, ssec):
        if k not in _SAVER_KEYS:
            logger.warning("screensaver: ignoring unknown option %r", k)
        else:
            o[k] = config[ssec][k]
    o["mode"] = str(o["mode"]).strip().lower() or "animation"
    if o["mode"] not in SCREENSAVER_MODES:
        logger.warning("screensaver: ignoring invalid mode=%r", o["mode"])
        o["mode"] = "animation"
    raw_size = str(o["size"]).strip()
    v = _parse_value(raw_size, int) if raw_size else 0
    if v is None:
        logger.warning("screensaver: ignoring invalid size=%r", o["size"])
        o["size_px"] = 0
    else:
        o["size_px"] = v
    raw_h = str(o["line_h"]).strip()
    v = _parse_value(raw_h, float, 0.000001, None) if raw_h else None
    if v is None:
        if raw_h:
            logger.warning("screensaver: ignoring invalid line_h=%r", o["line_h"])
        o["row_h"] = 50.0
    else:
        o["row_h"] = v
    raw_scale = str(o["font_scale"]).strip()
    if not config.has_option(ssec, "font_scale"):
        o["scale"] = fallback  # unset: display ([DEFAULT]-backed) scale wins
        raw_scale = ""
    else:
        v = _parse_value(raw_scale, float, MIN_SCALE, MAX_SCALE)
        o["scale"] = v if v is not None else fallback
    if raw_scale and _parse_value(raw_scale, float, MIN_SCALE, MAX_SCALE) is None:
        logger.warning("screensaver: ignoring invalid font_scale=%r",
                       o["font_scale"])
        o["scale"] = fallback
    o["seconds"] = _saver_bool(config, "clock_seconds", True)
    o["zero"] = _saver_bool(config, "clock_zero", False)
    o["h12"] = _saver_bool(config, "clock_12h", False)
    return o


def screensaver_worst_string(seconds=True, zero=False, h12=False):
    """Widest clock string for this mode: bounds the travel rect so the box
    never wobbles as the time changes. 8 is the widest digit; 24h hours are
    always 2 chars, 12h without clock_zero can be 1."""
    if h12:
        hour = "88" if zero else "8"
    else:
        hour = "28"
    return hour + ":88:88" if seconds else hour + ":88"


def format_screensaver_time(hour, minute, second, seconds=True, zero=False,
                             h12=False):
    """'H:MM[:SS]', pure. zero=True prints the hour's leading 0 (clock_zero);
    h12 folds 0/12 to 12. No AM/PM (no room on small panels)."""
    try:
        h, m, s = int(hour), int(minute), int(second)
    except Exception:
        return ""
    if h12:
        h = h % 12 or 12
    hs = "%02d" % h if zero else str(h)
    out = "%s:%02d" % (hs, m)
    if seconds:
        out += ":%02d" % s
    return out


def screensaver_base_size(opts, height):
    """Desired saver px before shrink-to-fit: absolute size wins, else
    round(panel_h * line_h/100 * font_scale) -- lineN_h/lineN_scale logic on
    a full-screen slot, so values carry over from info pages (e.g. the idle
    clock's line1_h=65 + line1_scale=1.19)."""
    if opts.get("size_px"):
        return max(MIN_FONT_PX, int(opts["size_px"]))
    try:
        row_h = float(height) * float(opts.get("row_h", 50.0)) / 100.0
    except Exception:
        row_h = float(height) * 0.5
    return scale_to_px(row_h, opts.get("scale", DEFAULT_FONT_SCALE))


def screensaver_path(nx, ny):
    """Diagonal zigzag over an nx*ny grid: anti-diagonals (x+y=const),
    alternating direction so every step is 1px (diagonal along the run,
    one orthogonal jog between runs). Visits every cell exactly once;
    caller ping-pongs the list. ponytail: zigzag, not Hilbert -- 10 lines,
    needs no square pow2 grid."""
    nx, ny = max(1, int(nx)), max(1, int(ny))
    pts = []
    for s in range(nx + ny - 1):
        xs = range(max(0, s - ny + 1), min(nx - 1, s) + 1)
        if s % 2:
            xs = reversed(list(xs))
        for x in xs:
            pts.append((x, s - x))
    return pts


# ---------------------------------------------------------------------------
# Whole-file config validation: one startup pass warning on option names no
# reader looks at (typos) and on present-but-invalid values. Readers keep
# their existing defaults otherwise; missing keys stay silent (most have
# defaults). The [screensaver] section is owned by get_screensaver_options.
# ---------------------------------------------------------------------------

_CONFIG_KEYS = {"oled_section", "latitude", "longitude", "contrast_day",
                "contrast_night", "contrast_screensave", "banner_text",
                "logo_file_name", "screensave_timeout",
                "stopped_polling_interval", "playing_polling_interval",
                "port", "http_port"}
_STATE_KEYS = {"pages", "rotate_secs", "wait_for_scroll", "alias"}
_PAGE_KEYS = {"font", "font_scale", "progress_position", "progress_h"}
_DISPLAY_KEYS = {"type", "serial_interface", "serial_params", "device_params",
                 "vol_screen_icon_xy", "vol_screen_value_y", "vol_screen_rect",
                 "scroll_speed", "banner_logo_font_size",
                 "connecting_font_size", "vol_large_font_size",
                 "logo_font_size", "logo_large_font_size", "font_scale",
                 "font_default", "font_volume", "font_connecting",
                 "font_audiophonics", "font_logo", "progress_h"}
_LINE_KEY_RE = _re.compile(r"^line\d+(_(left|center|right|h|x|size|scale|fit_max|scroll|align|valign|dy|font|center_font|right_font))?$")
_LINE_SUFFIX_RE = _re.compile(r"^line\d+_([a-z_]+)$")

_DEFAULT_KEYS = {"font_scale", "font_default", "font_volume",
                 "font_connecting", "font_audiophonics", "font_logo"}


def real_section(config, want):
    """Actual section name matching want case-insensitively (option names
    are already case-insensitive via optionxform). Exact match wins,
    otherwise the first case-insensitive hit, else want unchanged."""
    try:
        sections = config.sections()
    except Exception:
        return want
    if want in sections:
        return want
    low = want.lower()
    for s in sections:
        if s.lower() == low:
            return s
    return want


def _fold_default_section(config):
    """Merge a case-variant [default] section into real [DEFAULT] so shared
    defaults work regardless of header case. Real [DEFAULT] wins conflicts."""
    try:
        sections = config.sections()
    except Exception:
        return
    for s in sections:
        if s.lower() == "default":
            try:
                explicit = [k for k in config._sections.get(s, {}) if k != "__name__"]
            except Exception:
                explicit = []
            for k in explicit:
                if k not in config.defaults():
                    config._defaults[k] = config._sections[s][k]
            try:
                config.remove_section(s)
            except Exception:
                pass


def cfg_opt(config, section, key, default=""):
    """One string reader for the whole file: missing section/option -> default."""
    real = real_section(config, section)
    if config.has_section(real) and config.has_option(real, key):
        return config[real][key]
    return default


def _parse_value(raw, kind=int, lo=None, hi=None, allowed=None):
    """Pure typed parse shared by silent readers and warning validators.

    Returns the parsed value or None when missing/invalid. bool uses
    _BOOL_WORDS, allowed checks a lowercased membership set, otherwise
    kind() with optional lo/hi range."""
    if raw is None or str(raw).strip() == "":
        return None
    s = str(raw).strip()
    if kind is bool:
        return _BOOL_WORDS.get(s.lower())
    if allowed is not None:
        v = s.lower()
        return v if v in allowed else None
    try:
        v = kind(s)
    except Exception:
        return None
    if lo is not None and v < lo:
        return None
    if hi is not None and v > hi:
        return None
    return v


def _explicit_keys(config, section):
    """Explicitly set option names for section (excludes [DEFAULT] fallbacks)."""
    real = real_section(config, section)
    try:
        return set(k for k in config._sections.get(real, {}) if k != "__name__")
    except Exception:
        return set(config.options(real)) - set(config.defaults())


def _warn(config, section, key, kind=int, lo=None, hi=None, allowed=None):
    """Generic warning validator: missing -> None silently, invalid -> warn + None."""
    real = real_section(config, section)
    if not config.has_option(real, key):
        return None
    raw = config[real][key]
    v = _parse_value(raw, kind, lo, hi, allowed)
    if v is None:
        logger.warning("%s: ignoring invalid %s=%r", real, key, raw)
        return None
    return v


def _warn_num(config, section, key, kind=int, lo=None, hi=None):
    return _warn(config, section, key, kind, lo, hi)


def _warn_bool(config, section, key):
    return _warn(config, section, key, bool)


def _warn_enum(config, section, key, allowed):
    return _warn(config, section, key, str, allowed=allowed)


def validate_config(config):
    """Warn on unknown options and invalid values file-wide. Called once at
    startup; every reader keeps its existing fallback otherwise."""
    _fold_default_section(config)
    if config.defaults():
        _warn(config, "DEFAULT", "font_scale", float, MIN_SCALE, MAX_SCALE)
    for section in config.sections():
        slow = section.lower()
        if slow == "screensaver":
            continue  # get_screensaver_options() warns itself
        if slow == "config":
            known = _CONFIG_KEYS
        elif slow == "kodi":
            try:
                from kodi import KNOWN_KEYS as _KODI_KEYS
                known = _KODI_KEYS
            except Exception:
                known = {"enabled", "host", "port", "username", "password",
                         "timeout", "polling_interval", "pages",
                         "pages_movie", "pages_tv", "rotate_secs",
                         "wait_for_scroll"}
        elif slow.startswith("state."):
            known = _STATE_KEYS
        elif slow.startswith("page."):
            known = None
        else:
            known = _DISPLAY_KEYS
        explicit = _explicit_keys(config, section)
        for key in explicit:
            if known is not None:
                ok = key in known
            else:
                ok = key in _PAGE_KEYS or _LINE_KEY_RE.match(key)
            if not ok:
                logger.warning("%s: ignoring unknown option %r", section, key)
        if slow == "config":
            for key, lo, hi in (("contrast_day", 0, 255),
                                ("contrast_night", 0, 255),
                                ("contrast_screensave", 0, 255),
                                ("screensave_timeout", 0, None),
                                ("stopped_polling_interval", 0, None),
                                ("playing_polling_interval", 0, None),
                                ("port", 1, 65535), ("http_port", 1, 65535)):
                _warn_num(config, section, key, int, lo, hi)
            _warn_num(config, section, "latitude", float)
            _warn_num(config, section, "longitude", float)
        elif slow == "kodi":
            _warn_bool(config, section, "enabled")
            _warn_bool(config, section, "wait_for_scroll")
            _warn_num(config, section, "port", int, 1, 65535)
            _warn_num(config, section, "timeout", float, 0, None)
            _warn_num(config, section, "polling_interval", float, 0, None)
            _warn_num(config, section, "rotate_secs", float, 0, None)
            if config.has_option(section, "enabled") and parse_bool(
                    config[section]["enabled"], True) and not cfg_opt(
                    config, section, "host", "").strip():
                logger.warning("%s: ignoring enabled kodi with empty host",
                               section)
        elif slow.startswith("state."):
            _warn_num(config, section, "rotate_secs", float, 0, None)
            _warn_bool(config, section, "wait_for_scroll")
        elif slow.startswith("page."):
            _warn_num(config, section, "progress_position", int)
            _warn_num(config, section, "progress_h", int, 1, None)
            _warn_num(config, section, "font_scale", float,
                       MIN_SCALE, MAX_SCALE)
            for key in _explicit_keys(config, section):
                m = _LINE_SUFFIX_RE.match(key)
                if not m:
                    continue
                suffix = m.group(1)
                if suffix in ("x", "size", "fit_max", "dy"):
                    _warn_num(config, section, key, int)
                elif suffix == "h":
                    _warn_num(config, section, key, float)
                elif suffix == "scale":
                    _warn_num(config, section, key, float,
                               MIN_SCALE, MAX_SCALE)
                elif suffix == "scroll":
                    _warn_bool(config, section, key)
                elif suffix == "align":
                    _warn_enum(config, section, key,
                               {"left", "center", "right"})
                elif suffix == "valign":
                    _warn_enum(config, section, key,
                               {"top", "center", "bottom"})
        else:
            for key in ("banner_logo_font_size", "connecting_font_size",
                        "vol_large_font_size", "logo_font_size",
                        "logo_large_font_size"):
                _warn_num(config, section, key, int, 1, None)
            _warn_num(config, section, "vol_screen_value_y", int)
            _warn_num(config, section, "scroll_speed", int)
            _warn_num(config, section, "font_scale", float,
                       MIN_SCALE, MAX_SCALE)
            _warn_num(config, section, "progress_h", int, 1, None)
            _warn_enum(config, section, "serial_interface", {"spi", "i2c"})
            for key in ("vol_screen_icon_xy", "vol_screen_rect"):
                if config.has_option(section, key):
                    try:
                        parse_int_tuple(config[section][key])
                    except Exception:
                        logger.warning("%s: ignoring invalid %s=%r", section,
                                       key, config[section][key])
            for key in ("serial_params", "device_params"):
                if config.has_option(section, key):
                    try:
                        json.loads(config[section][key])
                    except Exception:
                        logger.warning("%s: ignoring invalid %s=%r", section,
                                       key, config[section][key])


def display_font_scale(config, oled):
    """Global glyph-size fallback: explicit display wins, [DEFAULT]/builtin
    0.7 last. [CONFIG] font_scale is not a thing: it warns as unknown in
    validate_config() and is ignored here. validate_config() warns on bad
    display/[DEFAULT] values."""
    return parse_scale(config[real_section(config, oled)].get("font_scale", "0.7"))


class Display:
    type = ""
    serial_interface = ""
    logo_xy = (0, 0)
    vol_screen_icon_xy = (0, 0)
    vol_screen_value_y = 0
    vol_screen_rect = (0, 0, 0, 0)
    scroll_unit = 0
    width = 0
    height = 0
    serial_params = ""
    screensaveS_timeout = 0
    banner_logo_font_size = 0
    banner_text = ""
    logo_file_name = ""
    connecting_font_size = 0
    vol_large_font_size = 0
    logo_font_size = 0
    logo_large_font_size = 0
    font_scale = 0.7
    stopped_polling_interval = 0
    playing_polling_interval = 0
    font_default = ""
    font_volume = ""
    font_connecting = ""
    font_audiophonics = ""
    font_logo = ""


class LMSTelnetServer(object):
    """
    Server
    """

    def __init__(
        self, hostname="localhost", port=9090, username="", password="", charset="utf8"
    ):
        """
        Constructor
        """
        self.debug = False
        self.logger = None
        self.telnet = None
        self.logged_in = False
        self.hostname = hostname
        self.port = port
        self.username = username
        self.password = password
        self.version = ""
        self.player_count = 0
        self.players = []
        self.charset = charset

    def connect(self, update=True):
        """
        Connect
        """
        self.telnet_connect()
        self.login()
        # self.get_players(update=update)

    def telnet_connect(self):
        """
        Telnet Connect
        """
        self.telnet = telnetlib.Telnet(self.hostname, self.port)

    def disconnect(self):
        self.telnet.close()

    def login(self):
        """
        Login
        """
        result = self.request("login %s %s" % (self.username, self.password))
        self.logged_in = result == "******"

    def request(self, command_string, preserve_encoding=False):
        """
        Request
        """
        # self.logger.debug("Telnet: %s" % (command_string))
        self.telnet.write(self.__encode(command_string + "\n"))
        response = self.__decode(self.telnet.read_until(self.__encode("\n"))[:-1])
        if command_string == "subscribe mixer":
            print(response)
        if not preserve_encoding:
            response = self.__unquote(response)
        else:
            command_string_quoted = command_string[
                0 : command_string.find(":")
            ] + command_string[command_string.find(":") :].replace(
                ":", self.__quote(":")
            )
        if not preserve_encoding:
            if response[:9] != "subscribe":
                result = response[len(command_string) - 1 :]
            else:
                result = response
        else:
            result = response[len(command_string_quoted) - 1 :]

        result = result.strip()
        return result

    def read(self, preserve_encoding=False):
        """
        Read
        """
        # self.logger.debug("Telnet: %s" % (command_string))

        response = self.__decode(self.telnet.read_until(b"\n", 0.1))

        if not preserve_encoding:
            response = self.__unquote(response)

        result = response.strip()
        return result

    def __encode(self, text):
        return text.encode(self.charset)

    def __decode(self, bytes):
        return bytes.decode(self.charset)

    def __quote(self, text):
        return urllib.parse.quote(text, encoding=self.charset)

    def __unquote(self, text):
        return urllib.parse.unquote(text, encoding=self.charset)


def get_player_mac(default_gateway_interface):
    if len(process_params("MAC")) > 1:
        logger.info("Player MAC: %s", process_params("MAC"))
        return process_params("MAC")

    if get_pcp_config("MAC_ADDRESS") != "":
        logger.info("Player MAC: %s", get_pcp_config("MAC_ADDRESS"))
        return get_pcp_config("MAC_ADDRESS")

    mac = netifaces.ifaddresses(default_gateway_interface)[netifaces.AF_LINK][0]["addr"]
    if mac != "":
        logger.info("Player MAC: %s", mac)
        return mac
    else:
        logger.warning("MAC Discovery failed.  Using 00:11:22:33:44:55")
        return "00:11:22:33:44:55"


def get_player_ip(default_gateway_interface):
    get_ip = netifaces.ifaddresses(default_gateway_interface)[netifaces.AF_INET][0][
        "addr"
    ]
    if get_ip == "":
        get_ip = "127.0.0.1"
    logger.info("Player IP: %s", get_ip)
    return get_ip


def get_lms_ip(player_ip):
    config = read_config()
    csec = real_section(config, "CONFIG")
    http_port = int(config[csec].get("http_port", 9000))

    if len(process_params("LMSIP")) > 1:
        return process_params("LMSIP"), http_port, ""

    if get_pcp_config("SERVER_IP") != "":
        return get_pcp_config("SERVER_IP"), http_port, ""

    # Discover the LMS IP Address
    logger.info("Discovering LMS IP")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

    try:
        sock.bind((player_ip, 3483))
    except (socket.error, socket.timeout):
        logger.info("	Local LMS Detected")
        lms_ip = "127.0.0.1"
        logger.info("	LMS IP: %s", lms_ip)
        lms_name = ""
    else:
        try:
            sock.settimeout(2.0)
            sock.sendto(b"eNAME\0", ("255.255.255.255", 3483))
            data, addr = sock.recvfrom(1024)  # buffer size is 1024 bytes

        except (socket.error, socket.timeout):
            logger.warning("	Discovery Failure.  Assuming Local LMS")
            lms_ip = "127.0.0.1"
            logger.warning("	LMS IP: %s", lms_ip)
            lms_name = ""
        else:
            logger.debug("	Broadcast Response: %s", data)
            lms_name = data.decode("UTF-8")[len("eName") + 1 :]
            lms_ip = str(addr[0])
            logger.info("	Discovered Server: %s", lms_name)
            logger.info("	Discovered Server IP: %s", lms_ip)
        finally:
            sock.close()

    return lms_ip, http_port, lms_name
