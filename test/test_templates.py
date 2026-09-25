"""Self-check for display templates (stdlib only, no display needed).

Run: python3 test_templates.py
"""
import configparser
import logging
import os
import sys
import types

# helper.py needs netifaces at import; stub it when absent (CI/dev machines).
try:
    import netifaces  # noqa: F401
except Exception:
    stub = types.ModuleType("netifaces")
    stub.AF_INET = 2
    stub.AF_LINK = 17

    def _gateways():
        return {"default": {2: ("", "eth0")}}

    stub.gateways = _gateways
    sys.modules["netifaces"] = stub

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "home"))

# Python 3.13 removed stdlib telnetlib (still present on the PCP 3.11 target);
# stub it so the pure template helpers stay testable everywhere.
try:
    import telnetlib  # noqa: F401
except Exception:
    sys.modules["telnetlib"] = types.ModuleType("telnetlib")

import helper  # noqa: E402


def check(name, got, want):
    assert got == want, "%s: got %r want %r" % (name, got, want)
    print("ok: %s" % name)


# --- templates ---
ctx = {
    "title": "Blue in Green", "artist": "", "album": "Kind of Blue",
    "elapsed_str": " 3:12", "dura_val": " / 5:27", "volume": "42",
    "sys.time": "21:03:11", "sys.ip": "192.168.1.50",
}
check("basic", helper.render_template("{title}", ctx), "Blue in Green")
check("fallback", helper.render_template("{artist|No Artist}", ctx), "No Artist")
check("orphan-sep", helper.render_template("{artist} - {title}", ctx), "Blue in Green")
check("multi", helper.render_template("{elapsed_str}{dura_val}", ctx), "3:12 / 5:27")
check("sys", helper.render_template("{sys.time}", ctx), "21:03:11")
check("unknown", helper.render_template("[{nope}]", ctx), "[]")

# --- context / legacy strings ---
song = helper.SongData()
song.title = "So What"
song.sample_size = "16 Bit / "
song.sample_rate = "44.1k"
song.bitrate = "320kbps VBR"
song.file_type = "mp3"
song.elapsed_time = 192.0
song.duration = 327.0
song.volume = "42"
c = helper.build_context(song, {"time": "21:03:11", "ip": "192.168.1.50"})
check("tech-line",
      helper.render_template("{samplesize}{samplerate}{bitrate_val} {filetype}", c),
      "16 Bit / 44.1k / 320kbps VBR mp3")
check("footer", helper.render_template("{elapsed_str}{dura_val}", c), "3:12 / 5:27")
check("alias-time", helper.render_template("{time}", c), "192.0")
song_norate = helper.SongData()
song_norate.bitrate = "128kbps"
check("bitrate-no-rate", helper.render_template("{bitrate_val}",
      helper.build_context(song_norate, {})), "128kbps")
check("no-duration", helper.render_template("{elapsed_str}{dura_val}",
      helper.build_context(helper.SongData(), {})), "0:00")

# --- states ---
check("off", helper.resolve_state(0, "play"), "off")
check("off-str", helper.resolve_state("0", "stop"), "off")
check("playing", helper.resolve_state(1, "play"), "playing")
check("pause-is-playing", helper.resolve_state(1, "pause"), "playing")
check("stopped", helper.resolve_state(1, "stop"), "stopped")

cfg = configparser.ConfigParser()
cfg.read(os.path.join(os.path.dirname(__file__), "..", "home", "oled4pcp.cfg"))
check("off-falls-back-to-stopped",
      helper.state_section_name(cfg, "off"), "state.stopped")
check("stopped-present", helper.state_section_name(cfg, "stopped"), "state.stopped")
cfg.add_section("state.off")
check("off-present", helper.state_section_name(cfg, "off"), "state.off")
cfg.set("state.off", "alias", "stopped")
check("alias", helper.state_section_name(cfg, "off"), "state.stopped")
cfg2 = configparser.ConfigParser()
cfg2.read(os.path.join(os.path.dirname(__file__), "..", "home", "oled4pcp.cfg"))
check("playing-present", helper.state_section_name(cfg2, "playing"), "state.playing")
check("off-falls-back-sample", helper.state_section_name(cfg2, "off"), "state.stopped")
t1 = helper.get_page_lines(cfg2, "page.title")
check("page.title", [(l["template"], l["h"]) for l in t1],
      [("{title}", "35"),
       ("{samplesize}{samplerate}{bitrate_val} {filetype}", "32"),
       ("{elapsed_str}{dura_val}", "33")])
check("page.title-items", t1[2]["right"], "{volume}")
check("page.title-progress",
      (helper.get_page_options(cfg2, "page.title")["progress_position"]), "3")
idle = helper.get_page_lines(cfg2, "page.idle")
check("page.idle", [(l["template"], l["center"], l["right"]) for l in idle],
      [("{sys.time}", "", ""), ("{volume}", "", "{sys.ip}")])
check("page.idle-static", [(l["scroll"], l["align"]) for l in idle],
      [(False, "center"), (False, "left")])
check("missing-page", helper.get_page_lines(cfg2, "page.nope"), [])
for _s in cfg2.sections():
    for _k in ("time_ip_logo_xy", "time_vol_icon_xy", "title_line3_volume_icon_xy"):
        check("retired-%s-%s" % (_s, _k), cfg2.has_option(_s, _k), False)

# --- one row-height system: explicit wins, rest splits equally ---
check("dist-all", helper.distribute_heights([40.0, 30.0, 20.0], 3), [40.0, 30.0, 20.0])
check("dist-one", helper.distribute_heights([50.0, None, None], 3), [50.0, 25.0, 25.0])
check("dist-none", helper.distribute_heights([None, None], 2), [50.0, 50.0])
check("dist-over", helper.distribute_heights([60.0, 60.0], 2), [60.0, 60.0])

# --- stable sig: clock/elapsed ticks must not reset scrollers ---
c_tick = dict(c)
c_tick["elapsed"] = c_tick["elapsed"] + 1.0
c_tick["elapsed_str"] = helper.format_mmss(c_tick["elapsed"])
c_tick["sys.time"] = "21:03:12"
check("stable-ignores-tick",
      helper.render_template("{elapsed_str}{dura_val}", helper.stable_context(c_tick)),
      helper.render_template("{elapsed_str}{dura_val}", helper.stable_context(c)))
check("stable-keeps-track",
      helper.render_template("{title}", helper.stable_context(c_tick)), "So What")
check("volatile-still-renders",
      helper.render_template("{elapsed_str}{dura_val}", c_tick), "3:13 / 5:27")

# --- status icons glued to their values ---
check("icon-volume", helper.slot_status_icon("{volume}"), "volume")
check("icon-volume-alias", helper.slot_status_icon("{mixer volume}"), "volume")
check("icon-volume-fallback", helper.slot_status_icon("{volume|?}"), "volume")
check("icon-network", helper.slot_status_icon("{sys.ip}"), "network")
check("icon-none", helper.slot_status_icon("{title}"), None)
check("icon-none-multi", helper.slot_status_icon("{elapsed_str}{dura_val}"), None)
check("icon-empty", helper.slot_status_icon(""), None)

# --- boot-proof gateway lookup: bounded wait, any interface ---
_real_gateways = helper.netifaces.gateways
_flap = {"n": 0}
def _flapping():
    _flap["n"] += 1
    if _flap["n"] < 3:
        return {}
    return {"default": {helper.netifaces.AF_INET: ("", "wlan0")}}
helper.netifaces.gateways = _flapping
try:
    check("gateway-waits",
          helper.get_default_gateway_inteface(timeout=10, interval=0.01), "wlan0")
finally:
    helper.netifaces.gateways = _real_gateways
helper.netifaces.gateways = lambda: {}
try:
    helper.get_default_gateway_inteface(timeout=0.05, interval=0.01)
    check("gateway-fails", "no-raise", "RuntimeError")
except RuntimeError:
    print("ok: gateway-fails")
finally:
    helper.netifaces.gateways = _real_gateways

# --- items / pause / progress ---
check("elapsed-ref", helper.references_elapsed("{elapsed_str}{dura_val}"), True)
check("elapsed-no-ref", helper.references_elapsed("{duration_str}"), False)
check("elapsed-fallback-ref", helper.references_elapsed("{elapsed|0:00}"), True)
check("combine", helper.combine_items(["a", "", "c"]), "a   c")
check("combine-all-empty", helper.combine_items(["", ""]), "")
check("prog-top", helper.progress_strip_y("0", [(0, 20), (20, 44)], 64, 3), 0)
check("prog-mid", helper.progress_strip_y("1", [(0, 20), (20, 44)], 64, 3), 20)
check("prog-bottom", helper.progress_strip_y("3", [(0, 20), (20, 44)], 64, 3), 61)
check("prog-unset", helper.progress_strip_y("", [(0, 20)], 64, 3), None)

# --- row heights ---
check("gaps", helper.layout_slots([40.0, 35.0], 100), [(0, 40), (65, 35)])
check("exact", helper.layout_slots([50.0, 50.0], 64), [(0, 32), (32, 32)])
check("overlap", helper.layout_slots([60.0, 60.0], 100), [(0, 60), (40, 60)])
check("single-centred", helper.layout_slots([50.0], 100), [(25, 50)])
check("valign", helper.valign_offset("center", 40, 16), 12)
check("valign-bottom", helper.valign_offset("bottom", 40, 16), 24)

# --- slot-relative font scales: size_px = round(slot_h * scale) ---
check("parse-scale", helper.parse_scale("0.73", 0.7), 0.73)
check("parse-scale-bad", helper.parse_scale("nope", 0.7), 0.7)
check("parse-scale-range", helper.parse_scale("9", 0.7), 0.7)
check("scale-to-px", helper.scale_to_px(22, 0.73), 16)
check("scale-to-px-min", helper.scale_to_px(0, 0.7), 8)
check("legacy-line1", helper.scale_to_px(22, helper.parse_scale("0.73")), 16)
check("legacy-line2", helper.scale_to_px(20, 0.73), 15)
check("legacy-line3", helper.scale_to_px(21, 0.7), 15)
check("legacy-clock", helper.scale_to_px(42, 1.19), 50)
check("legacy-idle2", helper.scale_to_px(22, 0.64), 14)
check("resolve-default",
      helper.resolve_line_font({"size": "", "scale": "", "font": ""},
                               22, {}, "m.ttf", 0.7), ("m.ttf", 15))
check("resolve-size-wins",
      helper.resolve_line_font({"size": "20", "scale": "1.0", "font": ""},
                               22, {"font_scale": "1.0", "font": "p.ttf"},
                               "m.ttf", 0.7), ("p.ttf", 20))
check("resolve-line-scale",
      helper.resolve_line_font({"size": "", "scale": "0.64", "font": ""},
                               22, {"font_scale": "0.73", "font": ""},
                               "m.ttf", 0.7), ("m.ttf", 14))
check("resolve-page-scale",
      helper.resolve_line_font({"size": "", "scale": "", "font": ""},
                               22, {"font_scale": "0.73", "font": "p.ttf"},
                               "m.ttf", 0.7), ("p.ttf", 16))
check("resolve-slot-font",
      helper.resolve_line_font({"size": "", "scale": "", "font": "",
                                "right_font": "i.ttf"},
                               22, {}, "m.ttf", 0.7, "right"), ("i.ttf", 15))
check("page-title-scale",
      helper.get_page_options(cfg2, "page.title")["font_scale"], "0.73")
check("page-idle-clock",
      [(l["scale"], l["fit_max"]) for l in
       helper.get_page_lines(cfg2, "page.idle")], [("1.19", "50"), ("0.64", "")])
check("display-scale-default", helper.Display.font_scale, 0.7)
for _s in cfg2.sections():
    for _k in ("title_artist_line_1_font_size", "title_artist_line_2_font_size",
               "info_font_size", "time_large_font_size",
               "font_metadata", "font_time", "font_info"):
        check("retired-%s-%s" % (_s, _k), cfg2.has_option(_s, _k), False)
    for _o in cfg2.options(_s):
        check("no-size-pct-%s-%s" % (_s, _o), _o.endswith("_size_pct"), False)
    if _s.startswith(("SSD", "SH")):
        check("scale-%s" % _s, cfg2.has_option(_s, "font_scale"), True)
        check("retired-%s-screensave_font_size" % _s,
              cfg2.has_option(_s, "screensave_font_size"), False)
        check("retired-%s-font_screensave" % _s,
              cfg2.has_option(_s, "font_screensave"), False)
        for _f in ("font_default", "font_volume",
                   "font_connecting", "font_audiophonics", "font_logo"):
            check("fontface-%s-%s" % (_s, _f),
                  cfg2.has_option(_s, _f), True)

# --- screensaver: absent section = animation at defaults ---
dflt = helper.get_screensaver_options(cfg2)
check("saver-default-mode", dflt["mode"], "animation")
check("saver-default-font", dflt["font"], "")
check("saver-default-row", dflt["row_h"], 50.0)
check("saver-default-scale", dflt["scale"], 0.7)
check("saver-default-size", dflt["size_px"], 0)
check("saver-default-secs", dflt["seconds"], True)
check("saver-default-zero", dflt["zero"], False)
check("saver-default-h12", dflt["h12"], False)

cfg3 = configparser.ConfigParser()
cfg3.read(os.path.join(os.path.dirname(__file__), "..", "home", "oled4pcp.cfg"))
cfg3.add_section("screensaver")
cfg3.set("screensaver", "mode", " Clock ")
cfg3.set("screensaver", "line_h", "65")
cfg3.set("screensaver", "font_scale", "1.19")
cfg3.set("screensaver", "size", "40")
cfg3.set("screensaver", "clock_seconds", "false")
cfg3.set("screensaver", "clock_zero", "true")
cfg3.set("screensaver", "clock_12h", "true")
parsed = helper.get_screensaver_options(cfg3)
check("saver-mode-norm", parsed["mode"], "clock")
check("saver-row", parsed["row_h"], 65.0)
check("saver-scale", parsed["scale"], 1.19)
check("saver-size", parsed["size_px"], 40)
check("saver-secs", parsed["seconds"], False)
check("saver-zero", parsed["zero"], True)
check("saver-h12", parsed["h12"], True)
cfg3.set("screensaver", "mode", "bogus")
check("saver-bad-mode", helper.get_screensaver_options(cfg3)["mode"], "animation")
cfg3.set("screensaver", "mode", "clock")
cfg3.set("screensaver", "line_h", "bogus")
check("saver-bad-row", helper.get_screensaver_options(cfg3)["row_h"], 50.0)

# --- saver scale ladder: explicit > display ([CONFIG]-backed) > 0.7 ---
check("saver-scale-default",
      helper.get_screensaver_options(cfg2)["scale"], 0.7)
check("saver-scale-display",
      helper.get_screensaver_options(cfg2, 0.5)["scale"], 0.5)
check("saver-scale-explicit",
      helper.get_screensaver_options(cfg3, 0.5)["scale"], 1.19)
cfg3.set("screensaver", "font_scale", "9")
check("saver-scale-bad-falls-back",
      helper.get_screensaver_options(cfg3, 0.5)["scale"], 0.5)
cfg3.set("screensaver", "font_scale", "1.19")

# --- invalid screensaver settings warn and fall back ---
warned = []
class _Cap(logging.Handler):
    def emit(self, record):
        warned.append(record.getMessage())
helper.logger.addHandler(_Cap())
cfg4 = configparser.ConfigParser()
cfg4.read(os.path.join(os.path.dirname(__file__), "..", "home", "oled4pcp.cfg"))
cfg4.add_section("screensaver")
cfg4.set("screensaver", "clock_secondes", "true")  # typo'd name
cfg4.set("screensaver", "mode", "bogus")
cfg4.set("screensaver", "size", "huge")
cfg4.set("screensaver", "line_h", "tall")
cfg4.set("screensaver", "font_scale", "9")
cfg4.set("screensaver", "clock_seconds", "maybe")
bad = helper.get_screensaver_options(cfg4)
check("saver-warned", len(warned) >= 6, True)
check("saver-warn-typo", any("clock_secondes" in m for m in warned), True)
check("saver-warn-mode", any("bogus" in m for m in warned), True)
check("saver-bad-fallback",
      (bad["mode"], bad["size_px"], bad["row_h"], bad["scale"], bad["seconds"]),
      ("animation", 0, 50.0, 0.7, True))
del warned[:]
cfg5 = configparser.ConfigParser()
cfg5.read(os.path.join(os.path.dirname(__file__), "..", "home", "oled4pcp.cfg"))
cfg5.add_section("screensaver")
cfg5.set("screensaver", "mode", "clock")
cfg5.set("screensaver", "font", "arial.ttf")
cfg5.set("screensaver", "line_h", "65")
cfg5.set("screensaver", "font_scale", "1.19")
cfg5.set("screensaver", "size", "40")
cfg5.set("screensaver", "clock_seconds", "false")
cfg5.set("screensaver", "clock_zero", "true")
cfg5.set("screensaver", "clock_12h", "true")
helper.get_screensaver_options(cfg5)
check("saver-no-warn-valid", warned, [])

# --- whole-file validation: typos and bad values warn, shipped cfg is clean ---
del warned[:]
helper.validate_config(cfg2)
check("cfg-shipped-clean", warned, [])
cfg6 = configparser.ConfigParser()
cfg6.read(os.path.join(os.path.dirname(__file__), "..", "home", "oled4pcp.cfg"))
cfg6.set("CONFIG", "screensave_timout", "5")
cfg6.set("CONFIG", "contrast_day", "999")
cfg6.set("SSD1322", "scroll_speed", "fast")
cfg6.set("SSD1322", "serial_interface", "uart")
cfg6.set("SSD1322", "vol_screen_rect", "(1, 2, x)")
cfg6.set("SSD1322", "serial_params", "{bad")
cfg6.set("state.playing", "wait_for_scoll", "true")
cfg6.set("state.playing", "rotate_secs", "soon")
cfg6.set("page.title", "line1_hh", "35")
cfg6.set("page.title", "line1_scale", "9")
cfg6.set("page.title", "line3_align", "middle")
cfg6.set("page.title", "line3_scroll", "maybe")
helper.validate_config(cfg6)
check("cfg-warned", len(warned) >= 12, True)
for _needle in ("screensave_timout", "999", "fast", "uart", "(1, 2, x)",
                "{bad", "wait_for_scoll", "soon", "line1_hh",
                "line1_scale", "middle", "maybe"):
    check("cfg-warn-found", any(_needle in m for m in warned), True)

# --- [DEFAULT] font_scale is the global default; display section wins ---
# [CONFIG] font_scale is rejected like any other unknown option.
cfg7 = configparser.ConfigParser()
cfg7.read(os.path.join(os.path.dirname(__file__), "..", "home", "oled4pcp.cfg"))
check("scale-shipped-default", helper.display_font_scale(cfg7, "SSD1322"), 0.7)
cfg7.remove_option("SSD1322", "font_scale")
cfg7.set("CONFIG", "font_scale", "0.5")
del warned[:]
helper.validate_config(cfg7)
check("scale-config-rejected", any("font_scale" in m for m in warned), True)
check("scale-config-ignored", helper.display_font_scale(cfg7, "SSD1322"), 0.7)
cfg7.remove_option("CONFIG", "font_scale")
cfg7.set("SSD1322", "font_scale", "0.9")
check("scale-display-wins", helper.display_font_scale(cfg7, "SSD1322"), 0.9)
cfg7.set("CONFIG", "font_scale", "9")
del warned[:]
helper.validate_config(cfg7)
check("scale-config-bad-warns", any("font_scale" in m for m in warned), True)
check("scale-config-bad-fallback",
      helper.display_font_scale(cfg7, "SSD1322"), 0.9)
cfg7.remove_option("CONFIG", "font_scale")
cfg7.set("SSD1322", "font_scale", "huge")
check("scale-display-bad-fallback",
      helper.display_font_scale(cfg7, "SSD1322"), 0.7)

# --- display progress_h is known and validated (readme documents it) ---
cfg7.set("SSD1322", "font_scale", "0.7")
cfg7.set("SSD1322", "progress_h", "5")
del warned[:]
helper.validate_config(cfg7)
check("progress-h-known", warned, [])
cfg7.set("SSD1322", "progress_h", "big")
helper.validate_config(cfg7)
check("progress-h-bad-warns", any("big" in m for m in warned), True)

# --- worst-case box strings bound the travel rect per switches ---
check("worst-24s", helper.screensaver_worst_string(True, False, False), "28:88:88")
check("worst-24", helper.screensaver_worst_string(False, False, False), "28:88")
check("worst-12s", helper.screensaver_worst_string(True, False, True), "8:88:88")
check("worst-12sz", helper.screensaver_worst_string(True, True, True), "88:88:88")
check("worst-12", helper.screensaver_worst_string(False, False, True), "8:88")
check("worst-12z", helper.screensaver_worst_string(False, True, True), "88:88")

# --- clock formatting (zero=true prints the leading zero) ---
check("clock-24s", helper.format_screensaver_time(8, 5, 9, True, False, False), "8:05:09")
check("clock-padded", helper.format_screensaver_time(8, 5, 9, True, True, False), "08:05:09")
check("clock-nosec", helper.format_screensaver_time(8, 5, 9, False, False, False), "8:05")
check("clock-12mid", helper.format_screensaver_time(0, 5, 9, True, False, True), "12:05:09")
check("clock-12pm", helper.format_screensaver_time(13, 5, 9, True, False, True), "1:05:09")
check("clock-12z", helper.format_screensaver_time(13, 5, 9, True, True, True), "01:05:09")
check("clock-24mid", helper.format_screensaver_time(0, 5, 9, True, True, False), "00:05:09")

# --- base size: absolute wins, else round(H * line_h/100 * scale) ---
check("base-abs", helper.screensaver_base_size(
    {"size_px": 40, "scale": 0.7, "row_h": 50.0}, 64), 40)
check("base-default", helper.screensaver_base_size(
    {"size_px": 0, "scale": 0.7, "row_h": 50.0}, 64), 22)
check("base-idle-match", helper.screensaver_base_size(
    {"size_px": 0, "scale": 1.19, "row_h": 65.0}, 64), 50)

# --- clock ping-pong stepping ---
check("step-forward", helper.screensaver_step(2, 1, 6), (3, 1))
check("step-bounce-end", helper.screensaver_step(5, 1, 6), (4, -1))
check("step-bounce-start", helper.screensaver_step(0, -1, 6), (1, 1))
check("step-single", helper.screensaver_step(0, 1, 1), (0, 1))

# --- diagonal zigzag: full coverage, 1px steps, reversible ---
p = helper.screensaver_path(3, 2)
check("zigzag-cover", sorted(p),
      [(0, 0), (0, 1), (1, 0), (1, 1), (2, 0), (2, 1)])
check("zigzag-start", p[0], (0, 0))
for name, q in (("zigzag-5x4", helper.screensaver_path(5, 4)),
                ("zigzag-1x4", helper.screensaver_path(1, 4)),
                ("zigzag-4x1", helper.screensaver_path(4, 1)),
                ("zigzag-1x1", helper.screensaver_path(1, 1))):
    steps = [max(abs(a[0] - b[0]), abs(a[1] - b[1])) for a, b in zip(q, q[1:])]
    check(name + "-adjacent", all(s == 1 for s in steps), True)
    check(name + "-unique", len(set(q)), len(q))
check("zigzag-5x4-count", len(helper.screensaver_path(5, 4)), 20)

# --- section titles are case-insensitive; any [default] case shares defaults ---
cfg8 = configparser.ConfigParser()
cfg8.read_dict({
    "config": {"oled_section": "ssd1322", "screensave_timeout": "5"},
    "Default": {"font_default": "mixed.ttf", "font_scale": "0.8"},
    "SSd1322": {"type": "ssd1322", "serial_interface": "spi"},
    "State.Playing": {"pages": "Page.Title", "rotate_secs": "7.5"},
    "PAGE.TITLE": {"line1": "{title}", "line1_h": "100"},
    "ScreenSaver": {"mode": "clock"},
})
del warned[:]
helper.validate_config(cfg8)
check("mixed-no-warnings", warned, [])
check("mixed-real-section", helper.real_section(cfg8, "SSD1322"), "SSd1322")
check("mixed-config", helper.cfg_opt(cfg8, "CONFIG", "oled_section", ""), "ssd1322")
check("mixed-default-face", helper.cfg_opt(cfg8, "SSd1322", "font_default", ""), "mixed.ttf")
check("mixed-display-scale", helper.display_font_scale(cfg8, "ssd1322"), 0.8)
check("mixed-state", helper.state_section_name(cfg8, "playing"), "State.Playing")
check("mixed-state-pages", helper.get_state_options(cfg8, "STATE.PLAYING")["pages"],
      "Page.Title")
check("mixed-page-lines", [l["template"] for l in helper.get_page_lines(cfg8, "page.title")],
      ["{title}"])
check("mixed-screensaver", helper.get_screensaver_options(cfg8)["mode"], "clock")

print("ALL TEMPLATE CHECKS PASSED")
