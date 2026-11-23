#!/usr/bin/env python
# -*- coding: utf-8 -*-
# AUDIOPHONICS RASPDAC MINI LMS OLED Script #
# 11 Decembre 2018


# Peter Sketch June 2021
# Update to Python3
# Add two parameters : LMS IP Address and Player MAC
# Default to discover player mac from active interface using netifaces vs. hardcoded
# Default LMS IP to 127.0.0.1 if not passed as param
# Removed redundent imports
# Manage fixed volume
# Discover song info more efficiently
# Display WiFI IP address instead of LAN IP when WiFi connected
# Dec 21
# Discover LMS IP address
# Enhance display track info
# Loop to reconnect to rebooting LMS server
# Apr 22
# Remove redundent SPDIF code and imports
# May 22
# Improve discovery handling with local LMS
# June 22
# Change to using jsonrpc for polling
# Restrict polling when player is off
# Switch to subscription for mode and power change vs. constant polling
# Read from config file for oled setup
# Change to composed images and updating scrolling design
# Auto switch contrast at dawn and dusk, using data from https://sunrise-sunset.org/api
# Add I2C support


import importlib
import sys

import json
import logging
import os
import random
import time
import urllib.parse
from datetime import datetime, timezone

import helper

try:
    import kodi
except Exception:
    kodi = None
from luma.core.image_composition import ComposableImage, ImageComposition
from luma.core.interface.serial import i2c, spi
from luma.core.render import canvas
from PIL import Image

importlib.reload(sys)

File_Log_Format = "%(levelname)s %(asctime)s - %(message)s"
Log_Format = "%(levelname)s	%(message)s"
# Creating an object
logger = logging.getLogger("oled")

# Setting the threshold of logger
logger.setLevel(logging.DEBUG)

# ignore REQUESTS debug messages
logging.getLogger("REQUESTS").setLevel(logging.ERROR)

# create console handler
stream_handler = logging.StreamHandler()
stream_handler.setFormatter(logging.Formatter(Log_Format))
stream_handler.setLevel(logging.INFO)
logger.addHandler(stream_handler)

logger.info("PCP OLED Starting")
logger.debug("debug 1")

try:
    import requests
except Exception:
    logger.critical("Required modules are not available.")
    logger.critical("Please check if oled extension is loaded.")
    exit("")


if (
    helper.process_params("LOGFILE") == "Y"
    or helper.process_params("LOGFILE") == "INFO"
    or helper.process_params("LOGFILE") == "DEBUG"
):
    # create log file handler
    logger.info("Outputting to log file")
    # file_handler = logging.FileHandler(os.path.abspath(os.path.join(os.path.dirname(__file__), 'pcpoled.log')), mode='a')
    file_handler = logging.FileHandler("/var/log/oled4pcp.log", mode="a")
    file_handler.setFormatter(logging.Formatter(File_Log_Format))
    if helper.process_params("LOGFILE") == "DEBUG":
        logger.info("Setting File Logging to DEBUG")
        file_handler.setLevel(logging.DEBUG)
    logger.addHandler(file_handler)

logger.debug("debug 2")

# Load config values
config = helper.read_config()

# Typos and bad values anywhere in the cfg warn here, then fall back.
helper.validate_config(config)

# Section titles are case-insensitive: resolve the actual header once here.
csec = helper.real_section(config, "CONFIG")

oled = helper.process_params("OLED").upper()

if len(helper.process_params("OLED")) == 0:
    oled = config[csec]["oled_section"].upper()

# Has the OLED device been specified
if oled == 0:
    logger.critical(
        "OLED Type must be specified with OLED= parameter or in oled4pcp.cfg"
    )
    exit()

display = helper.Display()

# Does the ini contain settings for the specified OLED (any header case)
oled = helper.real_section(config, oled)
if not config.has_section(oled):
    logger.critical("OLED device not defined in oled4pcp.cfg")
    exit()

display.type = config[oled]["type"]
display.serial_interface = config[oled]["serial_interface"]
display.vol_screen_icon_xy = helper.parse_int_tuple(config[oled]["vol_screen_icon_xy"])
display.vol_screen_value_y = int(config[oled]["vol_screen_value_y"])
display.vol_screen_rect = helper.parse_int_tuple(config[oled]["vol_screen_rect"])
display.scroll_speed = int(config[oled]["scroll_speed"])
display.serial_params = config[oled]["serial_params"]
display.device_params = config[oled]["device_params"]
display.screensave_timeout = int(config[csec]["screensave_timeout"])
display.banner_logo_font_size = int(config[oled]["banner_logo_font_size"])
display.banner_text = config[csec]["banner_text"]
display.logo_file_name = config[csec]["logo_file_name"]
display.connecting_font_size = int(config[oled]["connecting_font_size"])
display.vol_large_font_size = int(config[oled]["vol_large_font_size"])
display.logo_font_size = int(config[oled]["logo_font_size"])
display.logo_large_font_size = int(config[oled]["logo_large_font_size"])
display.font_scale = helper.display_font_scale(config, oled)
display.playing_polling_interval = int(config[csec]["playing_polling_interval"])
display.stopped_polling_interval = int(config[csec]["stopped_polling_interval"])
display.font_default = config[oled].get("font_default", "arial.ttf")
display.font_volume = config[oled].get("font_volume", "arial.ttf")
display.font_connecting = config[oled].get("font_connecting", "arial.ttf")
display.font_audiophonics = config[oled].get("font_audiophonics", "arial.ttf")
display.font_logo = config[oled].get("font_logo", "fontawesome-webfont.ttf")

song_data = helper.SongData()

# Kodi video provider (plugin-lite): plain cfg dict in, status dict out.
# Absent/disabled section = off. Unreachable Kodi falls back to LMS idle.
kodi_settings = helper.get_kodi_settings(config)
if kodi_settings is not None and kodi is None:
    logger.warning("Kodi provider unavailable (kodi.py missing) -- disabled")
    kodi_settings = None
if kodi_settings is not None:
    logger.info("Kodi enabled: %s:%d", kodi_settings["host"],
                kodi_settings["port"])
kodi_status = None
kodi_frag = None
kodi_last_poll = 0.0

oled_module = importlib.import_module("luma.oled.device")
oled_device = getattr(oled_module, display.type)

if display.serial_interface == "spi":
    serial = spi(**json.loads(display.serial_params))
elif display.serial_interface == "i2c":
    serial = i2c(**json.loads(display.serial_params))
else:
    logger.critical("Unknown serial_interface in oled4pcp.cfg")
    exit()

device = oled_device(serial, **json.loads(display.device_params))

del oled_module

logger.info("Device Dimensions : %s*%s", device.width, device.height)
logger.info("Device Mode : %s", device.mode)

if device.mode == "RGB":
    lightfill = "grey"
else:
    lightfill = "white"

display.height = device.height
display.width = device.width

lat = 0
lng = 0

location = helper.process_params("LOCATION")

if location != "":
    logger.info("Location set from argument")
    lat = float(location.split(",")[0])
    lng = float(location.split(",")[1])

elif (
    float(config[csec]["longitude"]) != 0
    and float(config[csec]["longitude"]) != 0
):
    logger.info("Location set from config")
    lat = float(config[csec]["latitude"])
    lng = float(config[csec]["longitude"])

else:
    lat, lng = helper.get_lat_lng()
    if lat != 0 and lng != 0:
        logger.info("Location %f, %f set by IP discovery", lat, lng)

if lat != 0 and lng != 0:
    daynight = helper.daynight(datetime.now(tz=timezone.utc), lat, lng)
    logger.info("Current sun location is %s", daynight)
else:
    daynight = "unknown"

daynight_store = daynight

contrast_day = int(config[csec]["contrast_day"])
contrast_night = int(config[csec]["contrast_night"])

# Set the contrasts
helper.set_contrast(daynight, contrast_day, contrast_night, device)

try:
    contrast_screensave = int(config[csec]["contrast_screensave"])
    if contrast_screensave < 0 or contrast_screensave > 255:
        logger.warn("ScreenSave CONTRAST must be between 0 & 255")
        contrast_screensave = 255
except Exception:
    logger.error("Unable to get ScreenSave CONTRAST")


try:
    font_vol_large = helper.make_font(display.font_volume, display.vol_large_font_size)
    font_connecting = helper.make_font(
        display.font_connecting, display.connecting_font_size
    )

    font_banner_logo = helper.make_font(
        display.font_audiophonics, display.banner_logo_font_size
    )
    font_logo = helper.make_font(display.font_logo, display.logo_font_size)
    font_logo_large = helper.make_font(display.font_logo, display.logo_large_font_size)
except Exception:
    # Startup runs headless from a PCP user-command slot: stderr is lost, so
    # report here or the log just ends mid-startup with no explanation.
    logger.critical("Font loading failed (missing fonts dir?)", exc_info=True)
    exit(1)

# Screensaver overlay ([screensaver], absent = animation at defaults). Both
# animation and clock derive face and size from it: size_px mirrors page
# lines (round(H * line_h/100 * font_scale), absolute size wins), the clock's
# worst-case string is shrunk at entry until it fits; bounds/zigzag are built
# there with draw.textbbox so ink matches measurement exactly.
screensaver_opts = helper.get_screensaver_options(config, display.font_scale)
logger.info("Screensaver mode: %s", screensaver_opts["mode"])
try:
    font_saver = helper.make_font(
        screensaver_opts["font"] or display.font_default,
        helper.screensaver_base_size(screensaver_opts, display.height),
    )
except Exception:
    logger.critical("Screensaver font loading failed", exc_info=True)
    exit(1)

# ---------------------------------------------------------------------------
# Templated display: pages of {placeholder} lines per player state
# (off / stopped / playing). Sizes are slot-relative (scale x row height),
# so a .cfg without explicit sizes renders the same on any panel height.
# ---------------------------------------------------------------------------

def _font_for_size(font_file, size):
    key = (font_file, int(size))
    if key not in _font_cache:
        _font_cache[key] = helper.make_font(font_file, int(size))
    return _font_cache[key]


_font_cache = {}


def current_sysinfo():
    return {
        "time": time.strftime("%X"),
        "ip": globals().get("player_ip", ""),
        "lms_name": globals().get("lms_name", ""),
        "lms_ip": globals().get("lms_ip", ""),
        "player_mac": globals().get("player_mac", ""),
        "wifi": "wifi" if globals().get("is_wifi", False) else "lan",
    }


_undefined_warned = set()


def undefined_page(opts):
    # A state with no usable pages: centred message at 40% of screen height,
    # default face. Scrolling degrades gracefully on narrow panels.
    return {"section": "undefined", "lines": [{
        "template": "Undefined Page", "center": "", "right": "",
        "h": "100", "x": "", "size": "", "scale": "0.4", "fit_max": "",
        "scroll": True, "align": "center", "valign": "center", "dy": "0",
        "font": "", "center_font": "", "right_font": "",
    }], "progress_position": "", "progress_h": "",
        "font": "", "font_scale": "",
        "opts": opts}


def state_pages(state):
    """Ordered [{section, lines, progress_*}] for a state, straight from the
    .cfg. [state.stopped]/[state.off] fall back to each other when one is
    absent. The reserved page.blank renders an intentionally blank screen.
    A state with no usable pages shows an 'Undefined Page' message (and logs
    a warning once per state section)."""
    section = helper.state_section_name(config, state)
    opts = helper.get_state_options(config, section)
    names = [p.strip() for p in opts["pages"].split(",") if p.strip()]
    pages = []
    for name in names:
        if name.lower() == "page.blank":
            popts = helper.get_page_options(config, name)
            pages.append({"section": name, "lines": [],
                          "progress_position": popts["progress_position"],
                          "progress_h": popts["progress_h"],
                          "font": popts["font"], "font_scale": popts["font_scale"],
                          "opts": opts})
            continue
        lines = helper.get_page_lines(config, name)
        if not lines:
            continue
        popts = helper.get_page_options(config, name)
        pages.append({"section": name, "lines": lines,
                      "progress_position": popts["progress_position"],
                      "progress_h": popts["progress_h"],
                      "font": popts["font"], "font_scale": popts["font_scale"],
                      "opts": opts})
    if not pages:
        if section not in _undefined_warned:
            logger.warning("%s has no usable pages -- showing 'Undefined Page'",
                           section)
            _undefined_warned.add(section)
        pages = [undefined_page(opts)]
    return pages


def kodi_pages(kind):
    """Ordered pages for Kodi kind (movie/tv) from the [kodi] section:
    pages_movie/pages_tv win when set, otherwise generic pages covers
    both. Same [{section, lines, ...}] shape as state_pages; rotation
    opts come from [kodi] itself to keep it in one place."""
    names = kodi.select_page_names(kodi_settings, kind) if kodi else []
    opts = {"pages": ",".join(names),
            "rotate_secs": str((kodi_settings or {}).get("rotate_secs",
                                                         "7.5")),
            "wait_for_scroll": str((kodi_settings or {}).get(
                "wait_for_scroll", "true"))}
    pages = []
    for name in names:
        if name.lower() == "page.blank":
            popts = helper.get_page_options(config, name)
            pages.append({"section": name, "lines": [],
                          "progress_position": popts["progress_position"],
                          "progress_h": popts["progress_h"],
                          "font": popts["font"], "font_scale": popts["font_scale"],
                          "opts": opts})
            continue
        lines = helper.get_page_lines(config, name)
        if not lines:
            continue
        popts = helper.get_page_options(config, name)
        pages.append({"section": name, "lines": lines,
                      "progress_position": popts["progress_position"],
                      "progress_h": popts["progress_h"],
                      "font": popts["font"], "font_scale": popts["font_scale"],
                      "opts": opts})
    if not pages:
        if "kodi" not in _undefined_warned:
            logger.warning("[kodi] has no usable pages -- showing "
                           "'Undefined Page'")
            _undefined_warned.add("kodi")
        pages = [undefined_page(opts)]
    return pages


def line_font_for(line, slot_h, page, slot=""):
    """Slot-relative sizes: line size (px) > line scale > page scale >
    display scale; file: line[/slot] > page > default. One ratio knob."""
    font_file, px = helper.resolve_line_font(
        line, slot_h, page or {}, display.font_default,
        display.font_scale, slot)
    return _font_for_size(font_file, px), px


def effective_slots(page_lines):
    """One row-height system: h% of full panel height; unset rows split the
    rest equally. Returns [(y, h)] with equal gaps/overlap, +dy per row."""
    explicit = []
    for l in page_lines:
        try:
            explicit.append(float(l["h"]) if str(l.get("h", "")) != "" else None)
        except Exception:
            explicit.append(None)
    hs = helper.distribute_heights(explicit, len(page_lines))
    slots = helper.layout_slots(hs, display.height)
    out = []
    for (y, h), l in zip(slots, page_lines):
        try:
            dy = int(l.get("dy", "0") or 0)
        except Exception:
            dy = 0
        out.append((y + dy, h))
    return out


# Live page handles (rebuilt when state/page/text changes)
live_scrolls = []
live_statics = []
live_key = None
live_stable_key = None
live_synchroniser = None
live_composition = None
page_index = 0
cycle_count = 0
permit_screen_change = True


def clear_page_handles():
    global live_scrolls, live_statics, live_composition
    if live_composition is not None:
        for s in live_scrolls:
            try:
                live_composition.remove_image(s.rendered_image)
            except Exception:
                pass
        for img in live_statics:
            try:
                live_composition.remove_image(img)
            except Exception:
                pass
    live_scrolls = []
    live_statics = []


def _add_scroller(composition, ci, key, carried):
    """New Scroller for ci; on volatile-only refreshes inherit position and
    phase from the same line's old scroller so scrolling continues. A carried
    WAIT_SYNC was ready on the discarded synchroniser, so mark it ready on
    the new one too -- otherwise all-busy fresh syncs deadlock in WAIT_SYNC
    (scroll freezes after one pass, page never rotates)."""
    sc = helper.Scroller(
        composition, ci, 20, live_synchroniser, display.scroll_speed
    )
    old = carried.get(key)
    if old is not None:
        sc.image_x_pos = old.image_x_pos
        sc.ticks = old.ticks
        sc.state = old.state
        sc.cycles = old.cycles
        if old.state == helper.Scroller.WAIT_SYNC:
            live_synchroniser.ready(sc)
        sc.render()
    sc.scroll_key = key
    live_scrolls.append(sc)


def _icon_gap(text_font):
    try:
        return max(2, int(text_font.getlength(" ")))
    except Exception:
        return 4


def _slot_icon(slot_template, ctx):
    """(glyph, font, width) status icon for a line item, or None. Network
    icon follows wired/wifi at build time, so it stays correct."""
    kind = helper.slot_status_icon(slot_template)
    if kind is None:
        return None
    if kind == "volume":
        glyph = volume_logo
    else:
        glyph = wifi_logo if ctx.get("sys.wifi") == "wifi" else link_logo
    try:
        w = font_logo.getlength(glyph)
    except Exception:
        w = 0
    return (glyph, font_logo, w)


def item_text(line, slot, ctx, paused):
    key = "template" if slot == "left" else slot
    text = helper.render_template(line.get(key, ""), ctx)
    if paused and text and helper.references_elapsed(line.get(key, "")):
        return helper.PAUSE_GLYPH, True
    return text, False


def build_page_handles(composition, state, page, ctx, carry_scroll=False):
    global live_scrolls, live_statics, live_synchroniser, live_composition
    carried = {}
    if carry_scroll:
        for s in live_scrolls:
            k = getattr(s, "scroll_key", None)
            if k is not None:
                carried[k] = s
    clear_page_handles()
    live_composition = composition
    live_synchroniser = helper.Synchroniser()
    if kodi_status is not None:
        paused = kodi_status.get("mode") == "pause"
    else:
        paused = song_data.mode == "pause"
    slots = effective_slots(page["lines"])
    for idx, line in enumerate(page["lines"]):
        y, slot_h = slots[idx]
        font, _ = line_font_for(line, slot_h, page)
        # fit_max: shrink a static line until it fits (big clocks).
        try:
            fit_max = int(line.get("fit_max", "") or 0)
        except Exception:
            fit_max = 0
        if fit_max and not helper.parse_bool(line.get("scroll", True), True) and not line.get("center") and not line.get("right"):
            single = helper.render_template(line.get("template", ""), ctx) or " "
            fit_file = helper.resolve_line_font(
                line, slot_h, page, display.font_default,
                display.font_scale)[0]
            font, _ = helper.fit_font_size(
                fit_file, single, fit_max, display.width
            )
        texts, glyphs = {}, {}
        for slot in ("left", "center", "right"):
            t, is_glyph = item_text(line, slot, ctx, paused)
            texts[slot] = t
            glyphs[slot] = is_glyph
        if not any(texts.values()):
            texts["left"] = " "
        multi = bool(line.get("center") or line.get("right"))
        fill = "white" if idx == 0 else lightfill

        def _item_font(slot):
            if glyphs[slot]:
                return _font_for_size(display.font_logo, line_font_for(line, slot_h, page)[1])
            if slot == "left":
                return font
            f, _ = line_font_for(line, slot_h, page, slot)
            return f

        if multi:
            widths = {}
            fonts = {}
            icons = {}
            for slot in ("left", "center", "right"):
                fonts[slot] = _item_font(slot)
                icons[slot] = _slot_icon(
                    line.get("template" if slot == "left" else slot, ""), ctx)
                try:
                    w = fonts[slot].getlength(texts[slot]) if texts[slot].strip() else 0
                except Exception:
                    w = 0
                if icons[slot] and texts[slot].strip():
                    w += icons[slot][2] + _icon_gap(fonts[slot])
                widths[slot] = w
            if sum(widths.values()) <= display.width:
                for slot, x in (("left", 0),
                                ("center", int((display.width - widths["center"]) / 2)),
                                ("right", int(display.width - widths["right"]))):
                    if not texts[slot].strip():
                        continue
                    if icons[slot]:
                        glyph, ifont, iw = icons[slot]
                        img = ComposableImage(
                            helper.TextImage(device, glyph, font=ifont, fill=lightfill).image,
                            position=(max(0, x), y),
                        )
                        composition.add_image(img)
                        live_statics.append(img)
                        # int(): getlength() is float, luma paste needs ints.
                        x = int(x + iw + _icon_gap(fonts[slot]))
                    img = ComposableImage(
                        helper.TextImage(device, texts[slot], font=fonts[slot], fill=fill).image,
                        position=(max(0, x), y),
                    )
                    composition.add_image(img)
                    live_statics.append(img)
                continue
            combined = helper.combine_items(
                [texts["left"], texts["center"], texts["right"]])
            img = _wide_text_image(combined, [
                (texts["left"], fonts["left"]),
                (texts["center"], fonts["center"]),
                (texts["right"], fonts["right"]),
            ], fill)
            ci = ComposableImage(img, position=(0, y))
            _add_scroller(composition, ci,
                          (page.get("section"), idx, combined), carried)
            continue

        text = texts["left"]
        if helper.parse_bool(line.get("scroll", True), True):
            ci = ComposableImage(
                helper.TextImage(device, text, font=font, fill=fill).image,
                position=(0, y),
            )
            _add_scroller(composition, ci,
                          (page.get("section"), idx, text), carried)
        else:
            icon = _slot_icon(line.get("template", ""), ctx)
            if icon and not text.strip():
                icon = None
            try:
                x = int(line["x"]) if str(line.get("x", "")) != "" else None
            except Exception:
                x = None
            try:
                tw = font.getlength(text)
            except Exception:
                tw = 0
            gap = _icon_gap(font) if icon else 0
            iw = icon[2] if icon else 0
            if x is None:
                align = (line.get("align") or "left").strip().lower()
                x = 0
                if align == "center":
                    x = int((display.width - (tw + iw + gap)) / 2)
                elif align == "right":
                    x = int(display.width - (tw + iw + gap))
            if icon:
                glyph, ifont, _ = icon
                img = ComposableImage(
                    helper.TextImage(device, glyph, font=ifont, fill=lightfill).image,
                    position=(max(0, x), y + helper.valign_offset(
                        line.get("valign", "top"), slot_h,
                        helper.TextImage(device, glyph, font=ifont).height)),
                )
                composition.add_image(img)
                live_statics.append(img)
                # int(): getlength() is float, luma paste needs ints.
                x = int(x + iw + gap)
            img = ComposableImage(
                helper.TextImage(device, text, font=font, fill=fill).image,
                position=(max(0, x), y + helper.valign_offset(
                    line.get("valign", "top"), slot_h,
                    helper.TextImage(device, text, font=font).height)),
            )
            composition.add_image(img)
            live_statics.append(img)


def _wide_text_image(combined, parts, fill):
    """One wide scrolling image from per-item renders joined with a gap."""
    try:
        gap = max(1, int(parts[0][1].getlength("   ")))
    except Exception:
        gap = 12
    imgs, total_w, max_h = [], 0, 0
    for text, fnt in parts:
        if not text:
            continue
        im = helper.TextImage(device, text, font=fnt, fill=fill).image
        imgs.append(im)
        total_w += im.width
        max_h = max(max_h, im.height)
    if not imgs:
        return helper.TextImage(device, " ", font=parts[0][1], fill=fill).image
    wide = helper.new_image(device, total_w + gap * (len(imgs) - 1), max_h)
    x = 0
    for im in imgs:
        wide.paste(im, (x, 0))
        x += im.width + gap
    return wide


def tick_page(waiting):
    states = []
    for s in live_scrolls:
        try:
            states.append(s.tick(redraw=not waiting))
        except Exception:
            states.append(1)
    return states


def draw_progress(draw, page):
    # Overlay progress strip; empty progress_position = no bar.
    pos = page.get("progress_position", "")
    if str(pos) == "":
        return
    try:
        ph = int(page.get("progress_h", "") or helper.cfg_opt(config, oled, "progress_h", "3"))
    except Exception:
        ph = 3
    y = helper.progress_strip_y(pos, effective_slots(page["lines"]), display.height, ph)
    if y is None:
        return
    draw.rectangle((0, y, time_bar, y + ph), outline=0, fill=lightfill)

wifi_logo = "\uf1eb"
link_logo = "\uf0e8"
volume_logo = "\uf028"
pause_logo = "\uf04c"
# clock			= "\uf017"


try:
    default_gateway_interface = helper.get_default_gateway_inteface()
except Exception:
    # Same headless-startup reasoning as font loading above: report and fail
    # loudly instead of dying with a stderr-only traceback.
    logger.critical("No usable network interface", exc_info=True)
    exit(1)

logger.info("Default Gateway Interface: %s", default_gateway_interface)

if default_gateway_interface[0:2] == "wl":
    logger.info("WiFi Network Detected")
    is_wifi = True
else:
    logger.info("Wired Network Detected")
    is_wifi = False


def decode_metadata(json):
    try:
        if json["digital_volume_control"] == 0:
            song_data.fixed_volume = True
            # Fix the volume 100
            song_data.volume = str(100)
        else:
            song_data.fixed_volume = False
            if json["mixer volume"] != "":
                song_data.volume = str(json["mixer volume"])
    except Exception:
        song_data.fixed_volume = False
        try:
            if json["mixer volume"] != "":
                song_data.volume = str(json["mixer volume"])
        except Exception:
            song_data.volume = str(0)

    def _get(fn, default=""):
        try:
            v = fn()
        except Exception:
            return default
        return default if v == "" or v is None else v

    song_data.elapsed_time = _get(lambda: float(json["time"]), 0)

    song_data.file_type = _get(lambda: json["playlist_loop"][0]["type"])

    try:
        if json["playlist_loop"][0]["samplesize"] == "16":
            song_data.sample_size = "16 Bit / "
        elif json["playlist_loop"][0]["samplesize"] == "24":
            song_data.sample_size = "24 Bit / "
        elif json["playlist_loop"][0]["samplesize"] == "32":
            song_data.sample_size = "32 Bit / "
        else:
            song_data.sample_size = json["playlist_loop"][0]["samplesize"]
    except Exception:
        song_data.sample_size = ""

    try:
        sample_rate = json["playlist_loop"][0]["samplerate"]
        if sample_rate != "":
            sample_rate = str(float(sample_rate) / 1000) + "k"
        if sample_rate == "176.4k":
            sample_rate = "DSD64"
        elif sample_rate == "352.8k":
            sample_rate = "DSD128"
        elif sample_rate == "705.6k":
            sample_rate = "DSD256"
    except Exception:
        sample_rate = ""
    song_data.sample_rate = sample_rate

    song_data.bitrate = _get(lambda: str(json["playlist_loop"][0]["bitrate"]))
    song_data.duration = _get(lambda: float(json["playlist_loop"][0]["duration"]), 0)
    song_data.mode = _get(lambda: json["mode"], "stop")
    song_data.power = _get(lambda: json["power"], 1)
    song_data.genre = _get(lambda: json["playlist_loop"][0]["genre"])
    song_data.year = _get(lambda: json["playlist_loop"][0]["year"])
    song_data.tracknum = _get(lambda: json["playlist_loop"][0]["tracknum"])
    song_data.disc = _get(lambda: json["playlist_loop"][0].get("disc", ""))
    song_data.url = _get(lambda: json["playlist_loop"][0]["url"])
    song_data.current_title = _get(lambda: json["current_title"])
    song_data.player_name = _get(lambda: json["player_name"])
    song_data.playlist_index = _get(lambda: str(json["playlist_cur_index"]))
    song_data.playlist_tracks = _get(lambda: str(json["playlist_tracks"]))
    song_data.artist = _get(lambda: json["playlist_loop"][0]["artist"]) or "No Artist"
    song_data.remote_title = _get(lambda: json["remoteMeta"]["title"])
    song_data.title = _get(lambda: json["playlist_loop"][0]["title"])
    song_data.album = _get(lambda: json["playlist_loop"][0]["album"])

    if song_data.album == "":
        if song_data.remote_title != "":
            song_data.album = song_data.remote_title
        else:
            song_data.album = "No Album"


def get_metadata():
    while True:
        try:
            status = helper.lms_request(
                lms_ip, lms_port, player_mac, '"status", "-", 1, "tags:galdtyorTIsSienNJ"'
            )
            logger.debug("Metadata Response : %s", status)

        except Exception:
            server_connect()
        else:
            break
    decode_metadata(status)


def server_connect():
    while True:
        try:
            global player_ip
            global player_mac
            global lms_ip
            global lms_port
            global lms_name

            player_ip = helper.get_player_ip(default_gateway_interface)

            lms_ip, lms_port, lms_name = helper.get_lms_ip(player_ip)

            player_mac = str(helper.get_player_mac(default_gateway_interface))

            with canvas(device) as draw:
                connecting_text = "Connecting to LMS\n"
                if len(lms_name) > 0:
                    connecting_text += "LMS Name:" + lms_name + "\n"
                connecting_text += "LMS IP:" + lms_ip
                helper.draw_multiline_text_centered(
                    draw, connecting_text, font_connecting, display
                )
            time.sleep(1)

            # Handle for subscription
            global subscription_server_handle

            port = int(config[csec]["port"])

            subscription_server_handle = helper.LMSTelnetServer(
                hostname=lms_ip,
                port=port,
                username="user",
                password="password",
                charset="utf8",
            )
            subscription_server_handle.connect()
            subscription_server_handle.request("subscribe power,pause,play,mode")

            logger.info("Subscription Connection Created")

            logger.info(
                "LMS Version: %s",
                helper.lms_request(lms_ip, lms_port, "", '"version", "?"', "_version"),
            )
            logger.info(
                "Player Name: %s",
                helper.lms_request(
                    lms_ip, lms_port, player_mac, '"name", "?"', "_value"
                ),
            )

        except Exception as e:
            logger.info("Player %s not connected to LMS : %s", player_mac, lms_ip)
            logger.error(e)

            with canvas(device) as draw:
                connecting_text = "Player Not Connected\n"
                connecting_text += "MAC: " + player_mac + "\n"
                connecting_text += "LMS: " + lms_ip
                helper.draw_multiline_text_centered(
                    draw, connecting_text, font_connecting, display
                )

            time.sleep(1)
        else:
            break


# Display logo if we have enough spi buffer size via spidev.bufsiz=8192

try:
    bufsizefile = open("/sys/module/spidev/parameters/bufsiz", "r")
    bufsize = int(bufsizefile.read().strip())
    bufsizefile.close()
except Exception:
    bufsize = 0

if bufsize >= 8192:
    logo_name = display.logo_file_name
    logo_path = os.path.abspath(os.path.join(os.path.dirname(__file__), logo_name))

    with Image.open(logo_path).convert("1") as logo:
        with canvas(device) as draw:
            draw.bitmap((0, 0), logo, 255)

else:
    with canvas(device) as draw:
        helper.draw_multiline_text_centered(
            draw, display.banner_text, font_banner_logo, display
        )

time.sleep(2)

cycle_count = 0
volume_store = 0
screen_sleep = 0
timer_vol = 0

screensave_xy = (3, 0)

screensave_chars = ("\\", "|", "/", "-", "\\", "|", "/", "-", "\\", "|")

screensave_height = font_saver.getbbox("".join(screensave_chars))[3]

# Clock overlay state (built at screensaver entry, stepped on wall clock).
clock_path = [(0, 0)]
clock_bw = 0
clock_bh = 0
clock_idx = 0
clock_dir = 1
clock_move_at = 0.0
clock_last_txt = ""

scroll_states = (
    "",
    "WAIT_SCROLL",
    "SCROLLING",
    "WAIT_REWIND",
    "WAIT_SYNC",
    "PRE_RENDER",
)


info_duration = 0
time_bar = 0

# Connect to the lms server and set sq handle
server_connect()

# Populdate Metadata once
get_metadata()

logger.info("Player State: %s", song_data.mode)

lastrun_time = 0


# Create the static screen compositions
ip_screen_composition = ImageComposition(device)
play_screen_composition = ImageComposition(device)
volume_screen_composition = ImageComposition(device)
# NOTE: network/volume icons are templated-line items now (built beside their
# value in build_page_handles), not fixed-xy statics, so they stay glued to
# the text. Page backgrounds start empty here.

try:
    while True:
        # Check to see if the state has changed
        try:
            subscription_event = urllib.parse.unquote(
                subscription_server_handle.read(preserve_encoding=True)
            )
        except Exception:
            try:
                subscription_server_handle.disconnect()
                logger.info("Subscription Failed, reconnecting")
            except Exception:
                # Subscription has failed - reconnect
                logger.info("Subscription Failed, reconnecting")
            server_connect()

        if (
            len(subscription_event) > 0
            and subscription_event[0 : len(player_mac)] == player_mac
        ):
            logger.debug(
                "Subscription Event : %s", subscription_event[len(player_mac) + 1 :]
            )
            get_metadata()
            lastrun_time = int(time.time() * 1000)
        # Update song data no more than once per 375 milliseconds when not stopped
        elif (
            (int(time.time() * 1000) - lastrun_time) > display.playing_polling_interval
        ) and song_data.mode != "stop":
            try:
                get_metadata()
            except Exception as e:
                logger.info("e : %s", e)
            lastrun_time = int(time.time() * 1000)
        # Update song data every 10 secs
        elif (
            int(time.time() * 1000) - lastrun_time
        ) > display.stopped_polling_interval:
            logger.debug("10 second update")
            get_metadata()
            lastrun_time = int(time.time() * 1000)

        # ---- templated state: off / stopped / playing (+ kodi) ----
        # LMS playing always wins; Kodi is polled only while LMS is idle
        # and any error/idle falls back to LMS pages silently.
        lms_state = helper.resolve_state(song_data.power, song_data.mode)
        ctx = helper.build_context(song_data, current_sysinfo())
        kodi_kind = ""
        if (kodi_settings is not None and kodi is not None
                and lms_state != "playing"):
            try:
                interval = float(
                    kodi_settings.get("polling_interval", 5) or 5)
            except Exception:
                interval = 5.0
            if time.monotonic() - kodi_last_poll >= interval:
                kodi_last_poll = time.monotonic()
                try:
                    kodi_status = kodi.fetch(kodi_settings)
                except Exception:
                    kodi_status = None
                logger.debug("Kodi poll: %s",
                             "active" if kodi_status else "idle")
            if kodi_status is not None:
                kodi_kind = kodi_status.get("kind", "movie") or "movie"
                try:
                    # Live fragment every frame: elapsed/end_time tick
                    # between polls (frozen while paused).
                    kodi_frag = kodi.to_fragment(
                        kodi_status, time.monotonic(), time.time())
                    ctx.update(kodi_frag)
                except Exception:
                    kodi_status = None
                    kodi_frag = None
            else:
                kodi_frag = None
            eff_state = "kodi" if kodi_status is not None else lms_state
        else:
            kodi_status = None
            kodi_frag = None
            eff_state = lms_state
        if eff_state == "kodi":
            pages = kodi_pages(kodi_kind or "movie")
        else:
            pages = state_pages(lms_state)
        if page_index >= len(pages):
            page_index = 0
        page_opts = pages[page_index]["opts"]
        try:
            rotate_cycles = max(1, int(float(page_opts["rotate_secs"]) / 0.05))
        except Exception:
            rotate_cycles = 150
        wait_scroll = helper.parse_bool(page_opts["wait_for_scroll"], True)
        composition = play_screen_composition if eff_state in (
            "playing", "kodi") else ip_screen_composition

        def _rendered(pg, c):
            out = []
            for l in pg["lines"]:
                out.append(helper.render_template(l.get("template", ""), c))
                out.append(helper.render_template(l.get("center", ""), c))
                out.append(helper.render_template(l.get("right", ""), c))
            return out

        # Render every page (cheap string ops) to detect content changes.
        # Stable sig (clock/elapsed blanked) gates scroller rebuilds and
        # rotation resets; a volatile-only tick refreshes text but keeps
        # scroller positions and rotation progress. paused is in the sig so
        # the pause glyph swaps immediately. kodi kind is in the sig so a
        # movie<->tv switch rebuilds even if text coincides.
        sctx = helper.stable_context(ctx)
        if kodi_status is not None:
            paused_sig = kodi_status.get("mode") == "pause"
        else:
            paused_sig = song_data.mode == "pause"
        stable_sig = (eff_state, kodi_kind, paused_sig,
                      tuple(tuple(_rendered(pg, sctx)) for pg in pages))
        content_sig = (eff_state, kodi_kind, paused_sig,
                       tuple(tuple(_rendered(pg, ctx)) for pg in pages))
        if stable_sig != live_stable_key or live_synchroniser is None:
            # New track / state: restart rotation from the first page.
            live_stable_key = stable_sig
            live_key = content_sig
            page_index = 0
            cycle_count = 0
            permit_screen_change = True
            build_page_handles(composition, eff_state, pages[page_index], ctx)
        elif content_sig != live_key:
            # Clock/elapsed tick: refresh text, keep scrollers + rotation.
            live_key = content_sig
            build_page_handles(composition, eff_state, pages[page_index], ctx,
                               carry_scroll=True)

        if (
            len(pages) > 1
            and cycle_count >= rotate_cycles
            and (permit_screen_change or not wait_scroll)
        ):
            page_index = (page_index + 1) % len(pages)
            live_key = content_sig  # rebuilt below; key stays content-based
            cycle_count = 0
            build_page_handles(composition, eff_state, pages[page_index], ctx)

        holding = (
            len(pages) > 1
            and cycle_count >= rotate_cycles
            and wait_scroll
            and not permit_screen_change
        )
        tick_states = tick_page(holding)
        if live_scrolls:
            if all(scroll_states[s] == "WAIT_SCROLL" for s in tick_states):
                permit_screen_change = True
            else:
                permit_screen_change = False
        if not holding:
            cycle_count += 1

        if kodi_status is not None and kodi_frag is not None:
            try:
                info_duration = float(kodi_frag.get("duration", 0) or 0)
            except Exception:
                info_duration = 0
            try:
                elapsed_secs = float(kodi_frag.get("elapsed", 0) or 0)
            except Exception:
                elapsed_secs = 0
        else:
            try:
                info_duration = float(song_data.duration or 0)
            except Exception:
                info_duration = 0
            try:
                elapsed_secs = float(song_data.elapsed_time or 0)
            except Exception:
                elapsed_secs = 0
        if info_duration != 0:
            time_bar = elapsed_secs / info_duration * display.width
        else:
            time_bar = elapsed_secs

        # Check to see if day night has changed and change the contrast accordingly
        if screen_sleep < display.screensave_timeout:
            daynight = helper.daynight(datetime.now(tz=timezone.utc), lat, lng)
            if daynight_store != daynight:
                # We've changed day to night or back
                logger.debug("Switching Day/night Contrast")
                daynight_store = daynight
                helper.set_contrast(daynight, contrast_day, contrast_night, device)

        # Volume change screen.  Will only show if it's not fixed volume.
        if song_data.volume != volume_store and not song_data.fixed_volume:
            timer_vol = 20
        if timer_vol > 0:
            if screen_sleep >= display.screensave_timeout:
                # The screensaver was showing
                # reset screen saver counter
                screen_sleep = 0
                helper.set_contrast(daynight, contrast_day, contrast_night, device)

            with canvas(device) as draw:
                # vol_width, char = font_vol_large.getsize(song_data.volume)
                vol_width = font_vol_large.getlength(song_data.volume)
                x_vol = (display.width - vol_width) / 2
                # Volume Display
                draw.text(
                    display.vol_screen_icon_xy,
                    volume_logo,
                    font=font_logo_large,
                    fill="white",
                )
                draw.text(
                    (x_vol, display.vol_screen_value_y),
                    song_data.volume,
                    font=font_vol_large,
                    fill="white",
                )
                # Volume Bar
                Volume_bar_width = (
                    int(float(song_data.volume))
                    * (display.vol_screen_rect[2] - display.vol_screen_rect[0])
                    / 100
                ) + display.vol_screen_rect[0]
                draw.rectangle(
                    (
                        display.vol_screen_rect[0],
                        display.vol_screen_rect[1],
                        Volume_bar_width,
                        display.vol_screen_rect[3],
                    ),
                    outline=1,
                    fill=lightfill,
                )
            volume_store = song_data.volume
            timer_vol = timer_vol - 1

            screen_sleep = 0
            time.sleep(0.1)

        # Play screen (templated pages + optional progress strip).
        # Kodi counts as playing: wakes/resets the screensaver like LMS.
        elif eff_state in ("playing", "kodi"):
            if screen_sleep >= display.screensave_timeout:
                # The screensaver was showing
                # reset screen saver counter
                screen_sleep = 0
                helper.set_contrast(daynight, contrast_day, contrast_night, device)

            with canvas(device, background=composition()) as draw:
                composition.refresh()
                draw_progress(draw, pages[page_index])

            time.sleep(0.05)

        else:
            # Stopped / off screen (templated pages)
            if (
                screen_sleep < display.screensave_timeout
                or display.screensave_timeout == 0
            ):
                with canvas(device, background=composition()) as draw:
                    composition.refresh()
                    draw_progress(draw, pages[page_index])
                screen_sleep = screen_sleep + 1
                time.sleep(0.1)
            elif screensaver_opts["mode"] == "blank":
                # Fully black at screensaver contrast.
                with canvas(device) as draw:
                    if screen_sleep == display.screensave_timeout:
                        device.contrast(contrast_screensave)
                        screen_sleep = display.screensave_timeout + 1
                time.sleep(1)
            elif screensaver_opts["mode"] == "clock":
                # Moving clock: worst-case box stays on screen, centred
                # readout, 1px diagonal zigzag step every 60s wall clock.
                # Redraws only when the text or position changes, at 5Hz
                # with seconds and 0.5Hz without.
                entering = screen_sleep == display.screensave_timeout
                now = time.localtime()
                txt = helper.format_screensaver_time(
                    now.tm_hour, now.tm_min, now.tm_sec,
                    screensaver_opts["seconds"],
                    screensaver_opts["zero"],
                    screensaver_opts["h12"],
                )
                moved = False
                if not entering:
                    while time.monotonic() >= clock_move_at:
                        clock_idx, clock_dir = helper.screensaver_step(
                            clock_idx, clock_dir, len(clock_path))
                        clock_move_at += helper.SCREENSAVER_MOVE_SECS
                        moved = True
                if entering or moved or txt != clock_last_txt:
                    with canvas(device) as draw:
                        if entering:
                            device.contrast(contrast_screensave)
                            worst = helper.screensaver_worst_string(
                                screensaver_opts["seconds"],
                                screensaver_opts["zero"],
                                screensaver_opts["h12"],
                            )
                            size = helper.screensaver_base_size(
                                screensaver_opts, display.height
                            )
                            while True:
                                font_saver = helper.make_font(
                                    screensaver_opts["font"]
                                    or display.font_default,
                                    size,
                                )
                                bb = draw.textbbox((0, 0), worst, font=font_saver)
                                clock_bw, clock_bh = bb[2] - bb[0], bb[3] - bb[1]
                                if (clock_bw <= display.width
                                        and clock_bh <= display.height) \
                                        or size <= helper.MIN_FONT_PX:
                                    break
                                size -= 1
                            clock_path = helper.screensaver_path(
                                display.width - clock_bw + 1,
                                display.height - clock_bh + 1,
                            )
                            clock_idx = random.randrange(len(clock_path))
                            clock_dir = random.choice((-1, 1))
                            clock_move_at = time.monotonic() \
                                + helper.SCREENSAVER_MOVE_SECS
                            screen_sleep = display.screensave_timeout + 1
                        cb = draw.textbbox((0, 0), txt, font=font_saver)
                        cw, ch = cb[2] - cb[0], cb[3] - cb[1]
                        px, py = clock_path[clock_idx]
                        draw.text(
                            (px + (clock_bw - cw) // 2 - cb[0],
                             py + (clock_bh - ch) // 2 - cb[1]),
                            txt,
                            font=font_saver,
                            fill="white",
                        )
                    clock_last_txt = txt
                    # 5Hz with seconds (catch every boundary), 0.5Hz without.
                    time.sleep(0.2 if screensaver_opts["seconds"] else 2.0)
            else:
                # Spinner animation, same face/size as the clock.
                with canvas(device) as draw:
                    if screen_sleep == display.screensave_timeout:
                        # Dim the display
                        device.contrast(contrast_screensave)

                        # Start screensave on a random char
                        screensave_char_index = int(time.time()) % 10
                        try:
                            if (
                                int(display.height / screensave_char_index)
                                <= display.height - screensave_height
                            ):
                                screensave_xy = (
                                    screensave_xy[0],
                                    int(display.height / screensave_char_index),
                                )
                            else:
                                screensave_xy = (
                                    screensave_xy[0],
                                    int(display.height - screensave_height),
                                )
                        except Exception:
                            screensave_xy = (screensave_xy[0], 0)
                        screen_sleep = display.screensave_timeout + 1
                    screensave_xy = (screensave_xy[0] + 2, screensave_xy[1])
                    if screensave_xy[0] >= display.width - 1:
                        screensave_xy = (3, screensave_xy[1] + 1)

                    if screensave_xy[1] >= display.height - screensave_height:
                        screensave_xy = (screensave_xy[0], 0)

                    draw.text(
                        screensave_xy,
                        screensave_chars[screensave_char_index],
                        font=font_saver,
                        fill="white",
                    )
                    screensave_char_index += 1
                    if screensave_char_index >= 8:
                        screensave_char_index = 0
                time.sleep(1)

except Exception as e:
    import traceback

    exc_type, exc_obj, exc_tb = sys.exc_info()
    fname = os.path.split(exc_tb.tb_frame.f_code.co_filename)[1]
    logger.critical((exc_type, fname, exc_tb.tb_lineno))
    logger.critical("Class : %s, Cause : %s, e: %s", e.__class__, e.__cause__, e)
    logger.critical("Traceback : %s", "".join(traceback.format_tb(e.__traceback__)))
