"""Self-check for the Kodi provider (stdlib only, no network/display)."""
import configparser
import logging
import os
import sys
import types

try:
    import netifaces  # noqa: F401
except Exception:
    stub = types.ModuleType("netifaces")
    stub.AF_INET = 2
    stub.AF_LINK = 17
    stub.gateways = lambda: {"default": {2: ("", "eth0")}}
    sys.modules["netifaces"] = stub

try:
    import telnetlib  # noqa: F401
except Exception:
    sys.modules["telnetlib"] = types.ModuleType("telnetlib")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "home"))

import helper  # noqa: E402
import kodi  # noqa: E402


def check(name, got, want):
    assert got == want, "%s: got %r want %r" % (name, got, want)
    print("ok: %s" % name)


# --- time conversion: Kodi {h,m,s,ms} dicts and plain secs ---
check("secs-dict", kodi._time_to_secs(
    {"hours": 1, "minutes": 2, "seconds": 3, "milliseconds": 500}), 3723.5)
check("secs-int", kodi._time_to_secs(90), 90.0)
check("secs-bad", kodi._time_to_secs("nope"), 0)
check("secs-none", kodi._time_to_secs(None), 0)

# --- kind: episode/type wins, else showtitle/season presence -> tv ---
check("kind-episode", kodi._media_kind("episode", "", -1, -1), "tv")
check("kind-movie", kodi._media_kind("movie", "", -1, -1), "movie")
check("kind-show", kodi._media_kind("", "Breaking Bad", -1, -1), "tv")
check("kind-season", kodi._media_kind("unknown", "", 2, 3), "tv")
check("kind-plain", kodi._media_kind("unknown", "", -1, -1), "movie")

# --- normalize: movie ---
movie = kodi.normalize(
    {"title": "Dune", "label": "", "file": "/films/dune.mkv",
     "showtitle": "", "season": -1, "episode": -1, "year": 2021,
     "genre": ["Sci-Fi", "Adventure"], "type": "movie"},
    {"time": {"hours": 0, "minutes": 10, "seconds": 0},
     "totaltime": {"hours": 2, "minutes": 35, "seconds": 0},
     "speed": 1})
check("movie-title", movie["title"], "Dune")
check("movie-kind", movie["kind"], "movie")
check("movie-mode", movie["mode"], "play")
check("movie-season", movie["season"], "")
check("movie-genre", movie["genre"], "Sci-Fi, Adventure")
check("movie-year", movie["year"], "2021")
check("movie-elapsed", movie["elapsed"], 600.0)
check("movie-duration", movie["duration"], 9300.0)

# --- normalize: tv episode, paused, title fallback to label ---
ep = kodi.normalize(
    {"title": "", "label": "Pilot", "file": "smb://nas/bb/s01e01.mkv",
     "showtitle": "Breaking Bad", "season": 1, "episode": 1,
     "year": 2008, "genre": "Drama", "type": "episode"},
    {"time": {"hours": 0, "minutes": 5, "seconds": 0},
     "totaltime": {"hours": 0, "minutes": 50, "seconds": 0},
     "speed": 0})
check("tv-kind", ep["kind"], "tv")
check("tv-pause", ep["mode"], "pause")
check("tv-show", ep["showtitle"], "Breaking Bad")
check("tv-season", ep["season"], "1")
check("tv-episode", ep["episode"], "1")

# --- normalize: non-library file falls back to basename, movie kind ---
raw = kodi.normalize(
    {"title": "", "label": "", "file": "C:\\Videos\\clip-6s.mp4",
     "showtitle": "", "season": -1, "episode": -1, "type": "unknown"},
    {"time": {}, "totaltime": {}, "speed": 1})
check("file-fallback", raw["title"], "clip-6s.mp4")
check("file-kind", raw["kind"], "movie")

# --- end_time: HH:MM 24h, empty without duration ---
check("end-empty", kodi._end_time(0, 0), "")
import re as _re
check("end-shape", bool(_re.match(r"^\d{2}:\d{2}$",
                                  kodi._end_time(600, 9300))), True)

# --- fragment: clears stale LMS slots, formats times, keeps showtitle ---
frag = kodi.to_fragment(movie)
check("frag-artist-blank", frag["artist"], "")
check("frag-album-movie", frag["album"], "")
check("frag-elapsed-str", frag["elapsed_str"], kodi._mmss(600))
check("frag-dura", frag["dura_val"], " / " + kodi._mmss(9300))
check("frag-end-shape",
      bool(_re.match(r"^\d{2}:\d{2}$", frag["end_time"])), True)
check("frag-type", (frag["type"], frag["filetype"]), ("video", "video"))
frag_tv = kodi.to_fragment(ep)
check("frag-album-tv", frag_tv["album"], "Breaking Bad")
song = helper.SongData()
song.artist = "Stale Artist"
song.title = "Stale Title"
base = helper.build_context(song, {})
base.update(frag)
check("no-stale-artist", helper.render_template("{artist} - {title}", base),
      "Dune")
check("tv-page", helper.render_template(
    "S{season}E{episode} {title}", dict(base, **frag_tv)),
    "S1E1 Pilot")
check("generic-both", helper.render_template(
    "{showtitle} {title}", frag_tv), "Breaking Bad Pilot")
check("generic-movie", helper.render_template(
    "{showtitle} {title}", frag), "Dune")
check("end-renders", helper.render_template("{end_time}", frag),
      frag["end_time"])

# --- volatile: end_time ticks must not reset scrollers ---
check("stable-blanks-end",
      helper.stable_context({"end_time": "21:47", "title": "Dune"})["end_time"],
      "")
check("stable-keeps-title",
      helper.stable_context({"end_time": "21:47", "title": "Dune"})["title"],
      "Dune")

# --- page selection: specific wins, generic covers both ---
s = {"pages": "page.kodi", "pages_movie": "page.movie",
     "pages_tv": "page.tv"}
check("sel-tv", kodi.select_page_names(s, "tv"), ["page.tv"])
check("sel-movie", kodi.select_page_names(s, "movie"), ["page.movie"])
check("sel-fallback-tv",
      kodi.select_page_names({"pages": "page.kodi"}, "tv"), ["page.kodi"])
check("sel-fallback-movie",
      kodi.select_page_names({"pages": "page.kodi"}, "movie"), ["page.kodi"])
check("sel-multi", kodi.select_page_names(
    {"pages": "page.a, page.b"}, "movie"), ["page.a", "page.b"])

# --- settings: absent/disabled/empty-host -> None; hostname kept as-is ---
c0 = configparser.ConfigParser()
c0.read(os.path.join(os.path.dirname(__file__), "..", "home", "oled4pcp.cfg"))
helper._fold_default_section(c0)
check("shipped-no-kodi", helper.get_kodi_settings(c0), None)

c1 = configparser.ConfigParser()
c1.read_dict({"kodi": {"host": "kodi.lan", "port": "8080"}})
st = helper.get_kodi_settings(c1)
check("host-kept", st["host"], "kodi.lan")
check("port", st["port"], 8080)
check("poll-default", st["polling_interval"], 5.0)
check("pages-default", st["pages"], "")

c1.set("kodi", "enabled", "false")
check("disabled", helper.get_kodi_settings(c1), None)
c1.set("kodi", "enabled", "true")
c1.set("kodi", "host", "")
check("empty-host", helper.get_kodi_settings(c1), None)
c1.set("kodi", "host", "192.168.1.20")
c1.set("kodi", "port", "bogus")
c1.set("kodi", "pages_movie", "page.movie")
check("bad-port-fallback", helper.get_kodi_settings(c1)["port"], 8080)
check("movie-pages", helper.get_kodi_settings(c1)["pages_movie"],
      "page.movie")

# --- validation: shipped cfg clean, kodi typos/bad values warn ---
warned = []


class _Cap(logging.Handler):
    def emit(self, record):
        warned.append(record.getMessage())


helper.logger.addHandler(_Cap())
del warned[:]
helper.validate_config(c0)
check("cfg-shipped-clean", warned, [])
c2 = configparser.ConfigParser()
c2.read(os.path.join(os.path.dirname(__file__), "..", "home", "oled4pcp.cfg"))
c2.add_section("kodi")
c2.set("kodi", "host", "kodi.lan")
c2.set("kodi", "port", "99999")
c2.set("kodi", "timeout", "soon")
c2.set("kodi", "polling_interval", "-1")
c2.set("kodi", "rotate_secs", "soon")
c2.set("kodi", "wait_for_scroll", "maybe")
c2.set("kodi", "bogus_key", "1")
helper.validate_config(c2)
for _needle in ("99999", "soon", "-1", "maybe", "bogus_key"):
    check("kodi-warn-" + _needle,
          any(_needle in m for m in warned), True)

# --- GetItem props: label/type are returned by default, never requested
# (requesting them fails strict Kodi versions and blanks all metadata) ---
check("props-no-label", "label" in kodi.ITEM_PROPS, False)
check("props-no-type", "type" in kodi.ITEM_PROPS, False)
check("props-has-title", "title" in kodi.ITEM_PROPS, True)
check("props-has-show", "showtitle" in kodi.ITEM_PROPS, True)

# --- GetItem fallback: full-set error still yields the minimal item ---
_real_rpc = kodi._rpc


def _fake_rpc(url, auth, timeout, method, params):
    props = (params or {}).get("properties", None)
    if props == kodi.ITEM_PROPS:
        return None  # strict server rejects the full set
    return {"item": {"title": "", "label": "Pilot",
                     "file": "smb://nas/bb/s01e01.mkv",
                     "showtitle": "Breaking Bad", "season": 1,
                     "episode": 2, "type": "episode"}}


kodi._rpc = _fake_rpc
try:
    item = kodi._get_item("http://x:8080/jsonrpc", None, 2, 1)
    check("fallback-title", item.get("label"), "Pilot")
    check("fallback-show", item.get("showtitle"), "Breaking Bad")
    st_fb = kodi.normalize(item, {"time": {"hours": 0, "minutes": 5},
                                  "totaltime": {"hours": 0, "minutes": 50},
                                  "speed": 1})
    check("fallback-kind", st_fb["kind"], "tv")
    check("fallback-ep", st_fb["episode"], "2")
finally:
    kodi._rpc = _real_rpc


def _bare_rpc(url, auth, timeout, method, params):
    props = (params or {}).get("properties", None)
    if props is not None:
        return None
    return {"item": {"label": "clip-6s.mp4",
                     "file": "/v/clip-6s.mp4", "type": "unknown"}}


kodi._rpc = _bare_rpc
try:
    item = kodi._get_item("http://x:8080/jsonrpc", None, 2, 1)
    st_bare = kodi.normalize(item, {"time": {}, "totaltime": {},
                                    "speed": 1})
    check("bare-title", st_bare["title"], "clip-6s.mp4")
    check("bare-kind", st_bare["kind"], "movie")
finally:
    kodi._rpc = _real_rpc

# --- live fragment: elapsed ticks between polls while playing, frozen
# while paused; end_time recomputed per frame ---
import time as _time
base_mono = _time.monotonic() - 10.0
playing = dict(movie)
playing["mode"] = "play"
playing["polled_mono"] = base_mono
playing["elapsed"] = 600.0
playing["duration"] = 9300.0
frag_live = kodi.to_fragment(playing, base_mono + 10.0, _time.time())
check("live-elapsed",
      abs(frag_live["elapsed"] - 610.0) < 2.0, True)
check("live-elapsed-str", frag_live["elapsed_str"], kodi._mmss(
    frag_live["elapsed"]))
paused = dict(playing)
paused["mode"] = "pause"
frag_paused = kodi.to_fragment(paused, base_mono + 10.0, _time.time())
check("paused-frozen", frag_paused["elapsed"], 600.0)
check("live-clamped",
      kodi.to_fragment(dict(playing, elapsed=9299.0),
                       base_mono + 100.0, _time.time())["elapsed"],
      9300.0)
check("live-end-shape",
      bool(__import__("re").match(r"^\d{2}:\d{2}$",
                                  frag_live["end_time"])), True)
# --- end_time uses the fresh per-frame value, not poll-time stale ---
_wall = _time.time()
_stale = dict(playing, end_time="00:00")
_frag_fresh = kodi.to_fragment(_stale, base_mono + 10.0, _wall)
check("live-end-fresh",
      _frag_fresh["end_time"],
      _time.strftime("%H:%M", _time.localtime(
          _wall + (9300.0 - _frag_fresh["elapsed"]))))
check("live-end-ignores-stale", _frag_fresh["end_time"] == "00:00", False)
check("no-duration-no-end",
      kodi.to_fragment(dict(_stale, duration=0, elapsed=0),
                       base_mono + 10.0, _wall)["end_time"], "")

print("ALL KODI CHECKS PASSED")
