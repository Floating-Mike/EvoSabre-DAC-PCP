"""Kodi video provider (plugin-lite).

Accessed only when a [kodi] section is present in oled4pcp.cfg. The main
script parses the cfg into a plain dict (see helper.get_kodi_settings)
and passes it here, so future providers can follow the same pattern:
cfg dict in, status dict out, no ConfigParser knowledge here.

Video-only: movies and TV episodes share one `kodi` state. Callers pick
pages via select_page_names(settings, kind): pages_tv/pages_movie win
when set, otherwise the generic pages fallback covers both.
"""

import logging
import time

logger = logging.getLogger("oled")

SECTION = "kodi"

KNOWN_KEYS = {
    "enabled", "host", "port", "username", "password",
    "timeout", "polling_interval",
    "pages", "pages_movie", "pages_tv",
    "rotate_secs", "wait_for_scroll",
}

# "label"/"type" are returned by default -- requesting them risks
# "Invalid params" on strict Kodi versions (which fails the whole call
# and blanks every item-derived field while times still work).
ITEM_PROPS = [
    "title", "showtitle", "season", "episode",
    "year", "genre", "runtime", "duration", "file", "tvshowid",
]

MINIMAL_PROPS = ["title", "showtitle", "season", "episode", "file"]


def select_page_names(settings, kind):
    """Page names for a kind, split already. tv/movie-specific wins,
    generic pages covers both when the specific one is absent."""
    settings = settings or {}
    if kind == "tv":
        raw = settings.get("pages_tv", "") or settings.get("pages", "")
    elif kind == "movie":
        raw = settings.get("pages_movie", "") or settings.get("pages", "")
    else:
        raw = settings.get("pages", "")
    return [p.strip() for p in str(raw).split(",") if p.strip()]


def fetch(settings):
    """Poll Kodi, return normalized status dict or None.

    None means idle or unreachable -- the caller falls back to LMS idle
    silently. Never raises (network/auth/parse all collapse to None).
    settings: plain dict from helper.get_kodi_settings.
    """
    try:
        if not settings or not settings.get("host"):
            return None
        host = str(settings["host"]).strip()
        port = int(settings.get("port", 8080))
        timeout = float(settings.get("timeout", 2) or 2)
        auth = None
        user = str(settings.get("username", "") or "")
        pw = str(settings.get("password", "") or "")
        if user or pw:
            auth = (user, pw)
        url = "http://%s:%d/jsonrpc" % (host, port)

        players = _rpc(url, auth, timeout,
                       "Player.GetActivePlayers", None)
        if not players:
            return None
        # Video-only: prefer a video player, else first player.
        pid = None
        for p in players:
            if isinstance(p, dict) and p.get("type") == "video":
                pid = p.get("playerid")
                break
        if pid is None:
            pid = players[0].get("playerid") if isinstance(
                players[0], dict) else None
        if pid is None:
            return None

        item = _get_item(url, auth, timeout, pid)
        props = _rpc(url, auth, timeout, "Player.GetProperties",
                     {"playerid": pid,
                      "properties": ["time", "totaltime", "speed"]}) or {}
        if not isinstance(props, dict):
            props = {}
        status = normalize(item, props)
        if status is not None:
            status["polled_at"] = time.time()
            status["polled_mono"] = time.monotonic()
            logger.debug("Kodi item: kind=%s title=%r show=%r S%sE%s "
                         "elapsed=%.0f duration=%.0f",
                         status.get("kind"), status.get("title"),
                         status.get("showtitle"), status.get("season"),
                         status.get("episode"), status.get("elapsed"),
                         status.get("duration"))
        return status
    except Exception:
        return None


def _get_item(url, auth, timeout, pid):
    """GetItem with fallbacks: full props, then minimal, then bare.

    A single bad property name fails the whole call on strict Kodi
    versions, so never let one bad name blank the screen. The bare call
    still returns label/file/type, which is enough for a title fallback.
    Returns the item dict (possibly {})."""
    attempts = (
        {"playerid": pid, "properties": ITEM_PROPS},
        {"playerid": pid, "properties": MINIMAL_PROPS},
        {"playerid": pid},
    )
    for i, params in enumerate(attempts):
        try:
            res = _rpc(url, auth, timeout, "Player.GetItem", params)
        except Exception:
            res = None
        item = (res or {}).get("item", {}) if isinstance(res, dict) else {}
        if isinstance(item, dict) and item and any(
                _str(item.get(k, "")) for k in
                ("title", "label", "file", "showtitle")):
            if i:
                logger.debug("Kodi GetItem fallback %d worked", i)
            return item
        if isinstance(item, dict) and item:
            return item
    logger.debug("Kodi GetItem returned no usable item")
    return {}


def normalize(item, props):
    """Pure mapping: Kodi GetItem/GetProperties dicts -> status dict."""
    item = item or {}
    props = props or {}
    showtitle = _str(item.get("showtitle", ""))
    season_raw = item.get("season", -1)
    episode_raw = item.get("episode", -1)
    kind = _media_kind(item.get("type", ""), showtitle,
                       season_raw, episode_raw)
    title = (_str(item.get("title", ""))
             or _str(item.get("label", ""))
             or _basename(_str(item.get("file", ""))))
    elapsed = _time_to_secs(props.get("time", {}))
    duration = _time_to_secs(props.get("totaltime", {}))
    if not duration:
        duration = _num(item.get("duration", 0)) or _num(
            item.get("runtime", 0))
    try:
        paused = int(props.get("speed", 1)) == 0
    except Exception:
        paused = False
    return {
        "title": title,
        "showtitle": showtitle,
        "season": _int_str(season_raw),
        "episode": _int_str(episode_raw),
        "year": _year_str(item.get("year", "")),
        "genre": _genre_str(item.get("genre", "")),
        "duration": float(duration or 0),
        "elapsed": float(elapsed or 0),
        "mode": "pause" if paused else "play",
        "kind": kind,
        "type": _str(item.get("type", "")),
        "file": _str(item.get("file", "")),
        "end_time": _end_time(elapsed, duration),
    }


def effective_elapsed(status, now_mono=None):
    """Elapsed secs extrapolated to now: frozen at poll time while paused,
    wall-clock advanced while playing (clamped to duration). Makes the
    time readout and progress bar move every frame even though Kodi is
    only polled every polling_interval secs."""
    s = status or {}
    try:
        elapsed = float(s.get("elapsed", 0) or 0)
    except Exception:
        return 0
    try:
        duration = float(s.get("duration", 0) or 0)
    except Exception:
        duration = 0
    if (s.get("mode") or "play") == "pause":
        return elapsed
    try:
        base = float(s.get("polled_mono", 0) or 0)
    except Exception:
        base = 0
    if base:
        now = now_mono if now_mono is not None else time.monotonic()
        try:
            elapsed += max(0, float(now) - base)
        except Exception:
            pass
    if duration:
        elapsed = min(elapsed, duration)
    return max(0, elapsed)


def to_fragment(status, now_mono=None, now_wall=None):
    """Status dict -> template-context fragment. Overwrites LMS track
    slots (clearing stale artist/etc.) and adds kodi-specific keys plus
    the preformatted time helpers the pages expect. Elapsed/end_time are
    extrapolated to now so they tick between polls (frozen when paused)."""
    s = status or {}
    try:
        duration = float(s.get("duration", 0) or 0)
    except Exception:
        duration = 0
    elapsed = effective_elapsed(s, now_mono)
    if duration:
        elapsed = min(elapsed, duration)
    remaining = max(0, duration - elapsed) if duration else 0
    if now_wall is None:
        now_wall = time.time()
    end_time = ""
    if duration:
        # Finish clock like the Kodi OSD: wall clock + remaining.
        # Recomputed every frame from the (possibly extrapolated)
        # elapsed, so it ticks between polls; frozen elapsed while
        # paused still drifts forward with the wall clock.
        try:
            end_time = time.strftime(
                "%H:%M", time.localtime(float(now_wall) + remaining))
        except Exception:
            end_time = _str(s.get("end_time", ""))
    showtitle = _str(s.get("showtitle", ""))
    return {
        # generic slots (stale LMS values must not leak into kodi pages)
        "title": _str(s.get("title", "")),
        "artist": "",
        "album": showtitle,
        "genre": _str(s.get("genre", "")),
        "year": _str(s.get("year", "")),
        "tracknum": "",
        "disc": "",
        "duration": duration,
        "bitrate": "",
        "samplerate": "",
        "samplesize": "",
        "type": "video",
        "filetype": "video",
        "url": _str(s.get("file", "")),
        "remote_title": "",
        "current_title": "",
        "mode": s.get("mode", "play") or "play",
        "time": elapsed,
        "elapsed": elapsed,
        "elapsed_str": _mmss(elapsed),
        "duration_str": _mmss(duration) if duration else "",
        "remaining_str": _mmss(remaining) if duration else "",
        "dura_val": (" / " + _mmss(duration)) if duration else "",
        # kodi-specific slots
        "showtitle": showtitle,
        "season": _str(s.get("season", "")),
        "episode": _str(s.get("episode", "")),
        "kind": _str(s.get("kind", "")),
        "end_time": _str(s.get("end_time", "")),
    }


def _rpc(url, auth, timeout, method, params):
    import requests

    payload = {"jsonrpc": "2.0", "method": method, "id": 1}
    if params is not None:
        payload["params"] = params
    r = requests.post(url, json=payload, auth=auth, timeout=timeout,
                      headers={"Content-Type": "application/json"})
    r.raise_for_status()
    data = r.json()
    if isinstance(data, dict) and "result" in data:
        return data["result"]
    return None


def _media_kind(itype, showtitle, season, episode):
    t = str(itype or "").strip().lower()
    if t == "episode":
        return "tv"
    if t == "movie":
        return "movie"
    if showtitle or _int_str(season) or _int_str(episode):
        return "tv"
    return "movie"


def _time_to_secs(v):
    if v is None or v == "":
        return 0
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, dict):
        try:
            h = int(v.get("hours", 0) or 0)
            m = int(v.get("minutes", 0) or 0)
            s = int(v.get("seconds", 0) or 0)
            ms = int(v.get("milliseconds", 0) or 0)
            return h * 3600 + m * 60 + s + ms / 1000.0
        except Exception:
            return 0
    try:
        return float(v)
    except Exception:
        return 0


def _end_time(elapsed, duration):
    """Clock time (24h HH:MM, no seconds) the media finishes, like the
    Kodi OSD. Recomputed each poll; empty when duration unknown."""
    try:
        duration = float(duration or 0)
        elapsed = float(elapsed or 0)
    except Exception:
        return ""
    if duration <= 0:
        return ""
    remaining = max(0, duration - elapsed)
    return time.strftime("%H:%M", time.localtime(time.time() + remaining))


def _mmss(secs):
    try:
        secs = float(secs)
    except Exception:
        return ""
    if secs < 0:
        secs = 0
    return "%2d:%02d" % (int(secs // 60), int(secs % 60))


def _str(v):
    return "" if v is None else str(v).strip()


def _num(v):
    try:
        return float(v or 0)
    except Exception:
        return 0


def _int_str(v):
    try:
        i = int(v)
    except Exception:
        return ""
    return "" if i < 0 else str(i)


def _year_str(v):
    s = _str(v)
    return "" if s in ("", "0") else s


def _genre_str(v):
    if isinstance(v, (list, tuple)):
        return ", ".join([str(x).strip() for x in v if str(x).strip()])
    return _str(v)


def _basename(path):
    if not path:
        return ""
    return path.replace("\\", "/").split("/")[-1].strip()
