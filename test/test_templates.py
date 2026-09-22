"""Self-check for display templates (stdlib only, no display needed).

Run: python3 test_templates.py
"""
import configparser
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
        check("saversize-%s" % _s,
              cfg2.has_option(_s, "screensave_font_size"), True)
        for _f in ("font_default", "font_volume", "font_screensave",
                   "font_connecting", "font_audiophonics", "font_logo"):
            check("fontface-%s-%s" % (_s, _f),
                  cfg2.has_option(_s, _f), True)

print("ALL TEMPLATE CHECKS PASSED")
