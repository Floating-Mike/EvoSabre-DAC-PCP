# OLED Control for PCP 7.x to 11.x & Configuration for Audiophonics EvoSabre DAC

## Background

This project began to allow me to control the second OLED screen on the excellent Audiophonics EvoSabre DAC when using PCP, since the supplied option for LMS was to use a very old version of DietPi. However, overtime I realised that the project was really 2 things. Firstly, it was info on how to configure PCP to work with this DAC, but much more it was just a general program to display LMS information on an OLED display. Since it uses the luma.core and luma.oled modules, it should support any device supported by luma.oled, which you can see at https://luma-oled.readthedocs.io/en/latest/. You can specify SPI or I2C interfaces by editing the configuration for your OLED in the oled4pcp.cfg.

As such, there's now 2 sections to this document. The first section involves the installation and configuration of the OLED scripts for PCP, and the second relates to configuration of PCP for the Audiophonics EvoSabre DAC, setup Infrared etc..

Both of these processes assume that you're starting with a fresh install of PCP, which is connected to your network via ethernet or WiFi and that you have the ability to SSH onto your PCP. You can use either 32bit or 64bit versions of PCP.

## Functionality

The purpose of the script is to display information from the LMS on the OLED.

- Alternate between Title/Track-Info and Artist/Album when playing, with automatic scrolling when required
- Auto discover LMS IP and player MAC address
- Use combination of subscription for state changes (power, play etc.) and jsonrpc polling when playing, with separate backup polling in case subscription doesn't update
- Font sizes, text locations etc. are configurable in external .cfg file
- Potential support for any device supported by luma.oled
- Auto switching between day and night contrast, with contrast levels defined in external .cfg
- Separate screen saver contrast setting, with screen saver contrast and screen saver delay in external .cfg
- Display clock when player is stopped or off
- With Audiophonics EvoSabre and RaspDAC Mini, correctly configured Infrared, using native Squeezelite IR control.

## Display templates

What appears on screen is built from text templates with `{placeholders}`, configured per player state in `oled4pcp.cfg`. Section titles are case-insensitive throughout (`[ssd1322]`, `[State.Playing]`, `[DEFAULT]` all match). The config file is the single source of truth for what is displayed: the shipped `[state.*]`/`[page.*]` sections mimic the historical screens, so upgrading changes nothing until you edit them. Define `pages` for every state you use: a state with no usable pages shows a centred "Undefined Page" message and logs a warning; list the reserved `page.blank` for an intentionally blank screen.

### States

The player is in one of three states, derived from the LMS `power` and `mode` fields:

| State | Meaning |
|---|---|
| `playing` | powered on and `mode` is `play` or `pause` |
| `stopped` | powered on and `mode` is `stop` |
| `off` | `power` is 0 |

```ini
[state.playing]
pages = page.title, page.artist
rotate_secs = 7.5
wait_for_scroll = true
```

- `pages` — comma-separated `[page.*]` sections to rotate through.
- `rotate_secs` — seconds per page (`7.5` is the historical swap interval).
- `wait_for_scroll` — wait for scrolling lines to finish before changing page (the historical behaviour).

If `[state.stopped]` or `[state.off]` is absent, the one that exists applies to **both** — so a single idle definition covers stopped and off. `alias = stopped` (or `off`) inside the section pins it explicitly.

Pause is not a separate state: when `mode` is `pause`, any item whose template shows `{elapsed}`/`{elapsed_str}` becomes the pause glyph (icon font, line size) in its own slot; other items draw normally, and with no elapsed item anywhere there is no glyph. (Historically the whole time readout was replaced — keep time and duration in one item to preserve that.)

### Template syntax

`{title}`, `{artist} - {title}`, `{album} ({year})`, `{sys.time}`. Rules:

- Unknown placeholders render as empty: `{nope}` → `""`.
- Fallback: `{artist|No Artist}` uses the fallback when the value is empty.
- Orphan separators are cleaned up: `{artist} - {title}` with no artist renders `Blue in Green`, not ` - Blue in Green`. Runs of whitespace collapse to one space.

### Placeholders

Names match the LMS `status` response keys verbatim. A few awkward keys have friendlier aliases — both spellings work.

Track (LMS): `{title}` `{artist}` `{album}` `{genre}` `{year}` `{tracknum}` `{disc}` `{duration}` (secs) `{bitrate}` `{samplerate}` (e.g. `44.1k`, `DSD64`) `{samplesize}` (e.g. `16 Bit / `) `{type}` / `{filetype}` (codec) `{url}` `{remote_title}` (radio) `{current_title}` `{player_name}` `{playlist_index}` `{playlist_tracks}` `{mode}` `{power}` `{volume}` / `{mixer volume}` `{time}` / `{elapsed}` (secs, float).

Preformatted (match the historical screens): `{elapsed_str}` (`3:12`) `{duration_str}` `{remaining_str}` `{dura_val}` (` / 5:27`, empty when duration unknown) `{bitrate_val}` (` / 320kbps…`, with the ` / ` only when a samplerate exists — so `{samplesize}{samplerate}{bitrate_val} {filetype}` reproduces the old tech line).

Device: `{sys.time}` (clock, `21:03:11`) `{sys.ip}` `{sys.lms_name}` `{sys.lms_ip}` `{sys.player_mac}` `{sys.wifi}` (`wifi`/`lan`).

(The template layer only sees this flat placeholder dict, which is why a future source — e.g. Kodi progress while the player is off — can feed the same `{title}`/`{elapsed_str}` slots without changing any page.)

### Pages and lines

```ini
[page.title]
line1 = {title}
line1_h = 35
line2 = {samplesize}{samplerate}{bitrate_val} {filetype}
line2_h = 32
line3 = {elapsed_str}{dura_val}
line3_h = 33
line3_scroll = false
line3_right = {volume}
progress_position = 3
```

A line has up to three items: `lineN` (also writable as `lineN_left`), `lineN_center`, `lineN_right`. One item honours `lineN_scroll`/`lineN_align`; several items pin left/centre/right when they fit, otherwise they join with 3-space gaps and scroll as one line (per-item fonts are preserved). Multi-item lines never honour `lineN_scroll` alone — scrolling is automatic on overflow. `lineN_<slot>_font` overrides the font file per item (e.g. icon fonts).

Status icons are automatic, not configured: any static item showing `{volume}` gains the speaker icon and any showing `{sys.ip}` gains the network icon (link/wifi follows the connection), glued directly left of its value as one block. Single-item static lines get them too. Scrolling/overflow lines never show icons.

Per-line keys:

| Key | Meaning | Default |
|---|---|---|
| `lineN` / `lineN_left`, `lineN_center`, `lineN_right` | item templates | (a row needs at least one) |
| `lineN_h` | row height, % of panel height (see below) | equal share of the remainder (below) |
| `lineN_x` | absolute x in px — wins over `lineN_align` | unset |
| `lineN_scale` | glyph size as a ratio of the row height (`size_px = round(row_h × scale)`) | page/display/`[DEFAULT]` `font_scale` (below) |
| `lineN_size` | glyph size in absolute px — escape hatch, wins over all scales | unset |
| `lineN_fit_max` | shrink-to-fit from this px until the text fits (big clocks) | unset |
| `lineN_scroll` | `true`/`false` — scrolling vs static (single-item lines) | `true` |
| `lineN_align` | `left`/`center`/`right` — single-item static lines | `left` |
| `lineN_valign` | `top`/`center`/`bottom` — glyph placement inside the slot | `top` |
| `lineN_dy` | px nudge added to the computed y | `0` |
| `lineN_font`, `lineN_<slot>_font` | font file override | page `font`, else display `font_default` |
| `font` (page) | typeface for the page | display `font_default` |
| `font_scale` (page, display section, or `[DEFAULT]` — most specific wins, default `0.7`) | fallback scale for rows without `lineN_scale`/`lineN_size` | `0.7` |
| `progress_position` (page) | bar after line N (`0` = top strip, `≥ lines` = bottom strip); empty = no bar | unset |
| `progress_h` (page, or `progress_h` in the display section, default `3`) | bar thickness in px | `3` |

Line 1 renders white, other lines render dimmed — the historical colour scheme. Wherever a setting can live in more than one section, the most specific section wins: line item, then page (the `[screensaver]` section counts as a page here), then display section, then `[DEFAULT]`, then the builtin default. A `font_scale` under `[CONFIG]` is rejected like any other unknown option. Sizes follow the row: `size_px = round(row_height_px × scale)`, so the same page looks the same on any panel height (a clock that must fit a narrow panel pairs a generous scale with `lineN_fit_max`, which shrinks it until it fits the width). Clock/elapsed ticks refresh static text in place without resetting scrolling or page rotation; only a real track/state change rebuilds scrollers from the start. Avoid fast-changing placeholders (`{elapsed_str}`, `{sys.time}`) in *scrolling* lines anyway: a changed scroll text still rebuilds that line from the beginning.

### Row heights — one system

There is exactly one layout mechanism. Slots stack top-down; each slot is `h% × panel height`, plus `lineN_dy`:

- Explicit `lineN_h` values are fixed. Rows without `h` **split the remaining space equally**: with `line1_h = 50` on a 3-line page, lines 2–3 get 25 each. Nothing set → equal thirds/halves.
- Leftover space (explicit heights summing under 100) becomes **equal gaps between rows**; a single row is centred instead. Totals over 100 overlap rows equally (handy for fonts with generous leading). One global rule on purpose: per-row tweaks belong in `lineN_dy`.
- Inside its slot the glyph is anchored by `lineN_valign`; static x comes from `lineN_align` (default `left`) or `lineN_x`.

The shipped pages set every `h` explicitly (35/32/33 playing, 65/35 idle on 64px panels), which reproduces the historical rows. The progress bar is an overlay strip — it never reserves space, so leave room for it in the layout. Retired in favour of this system: absolute `lineN_y`, the old pixel-position keys for text rows, the fixed icon positions (`time_ip_logo_xy`, `time_vol_icon_xy`, `title_line3_volume_icon_xy` — icons are automatic now, see above), state-level `footer`/`footer_right`/`footer_align`/`show_progress`, `progress_bottom`, the panel-level template fallbacks (`title_artist_line_1_font_size`, `title_artist_line_2_font_size`, `info_font_size`, `time_large_font_size`), the clock face (`font_time`), the screensaver face (`font_screensave`/`screensave_font_size` — the `[screensaver]` face below defaults to display `font_default`) and per-line `lineN_size_pct` — sizes now scale with the row (above).

Known approximations vs the old screens (all tunable above): the SSD1306 progress bar moves from mid-screen to the bottom strip; the idle clock/IP/volume sit in rows instead of free 2D positions (volume shares line 2 with the IP, left/right); whitespace in footers collapses to single spaces.

### Checking your config

`test/test_templates.py` (`python3 test/test_templates.py`, stdlib only) covers the template syntax, placeholders, state fallback, the height-distribution rule and progress geometry against the shipped config. At startup the script also logs a warning for any unknown option or invalid value anywhere in the cfg (a mistyped name or out-of-range number), then falls back to defaults — so a typo is never silently ignored.

### Screensaver

After `screensave_timeout` idle ticks (stopped/off only; playing never screensaves, volume wakes), an overlay configured by `[screensaver]` takes over at `contrast_screensave`. No pages here — just a mode:

```ini
[screensaver]
mode = clock        # blank | animation | clock (animation: same face/size)
font =              # empty = display font_default
line_h = 50         # reference row height, % of panel height (as lineN_h)
font_scale = 0.7    # glyph ratio within the row (as lineN_scale);
                # unset = display font_scale, else [DEFAULT], else 0.7
size =              # absolute px escape hatch, wins over both
clock_seconds = true
clock_zero = false  # true = print leading zero on hour (08:05 not 8:05)
clock_12h = false   # false = 24h, no AM/PM
```

No `[screensaver]` section means `animation` at the defaults above. `blank` is fully black. Unknown options and invalid values log a warning and fall back to defaults. Each branch owns its sleep cycle — normal pages tick at 10 Hz, blank/animation at 1 Hz, the clock at 5 Hz with seconds and 0.5 Hz without (redrawing only when the text or position changes, so second boundaries are never skipped). Sizing mirrors page lines — `size_px = round(panel height × line_h/100 × font_scale)`, shrunk until the worst-case string fits — so values carry straight over from info pages: the idle clock's `line1_h = 65` + `line1_scale = 1.19` become `line_h = 65` + `font_scale = 1.19` here. The clock box is sized from the worst case for the switches (`28:88:88`, down to `8:88`) so it never clips, and walks a diagonal zigzag over every position that keeps it on screen — 1px every 60s wall clock, ping-pong direction, random start per entry.

## Installing OLED Control for PCP

The OLED control for PCP requires various components, including some standard PCP extensions, such as Python 3, a dedicated extension for OLED, some python scripts and fonts. Before installing these extensions, you're likely to need to expand the file system on your SD card. This can be done through the PCP interface under Main Page, Additional Functions, Resize FS. Once you've expanded the file system, you can install all of these by downloading and executing a setup script.

SSH onto your PCP then

```bash
wget https://raw.githubusercontent.com/peteS-UK/EvoSabre-DAC-PCP/main/SetupOLED4.sh
chmod +x ./SetupOLED4.sh
./SetupOLED4.sh
```

This will execute a script to download and install the OLED control script and components and add the startup command for the script to the USER_COMMAND_1 entry in Tweaks in PCP. At boot the script waits up to 2 minutes for the network (wired or wifi DHCP) before failing loudly to the log — a missing route that early is a boot-timing issue, not a crash. The setup script will detect your architecture and install the appropriate components, so you can use this on both 32 bit and 64 bit versions of PCP. All installation files will be placed under ~/.oled4pcp directory.

During installation, you're asked for your OLED device. For example, for EvoSabre, this is SSD1322 and for RaspDAC Mini, it's SSD1306. You can see the potentially supported device names at https://luma-oled.readthedocs.io/en/latest/.

When running, the program will take its configuration, including device control, font sizes, text locations etc. from a file, oled4pcp.cfg. On installation, this file has sections for SSD1322, SSD1306 and SSD1309 displays. If you're using a different display, you'll need to create an appropriate section in the oled4pcp.cfg file, by copying the SSH1322 section, and adjusting accordingly.

At the end of the installation, you'll be instructed to reboot your PCP

```bash
pcp rb
```

After installation, if you selected either SSD1322, SSD1306 or SSD1309, your device should begin to work on reboot. For other devices, you'll need to modify oled4pcp.cfg, backup and reboot.

If you do add other devices, please contribute them back to repo.

### Command Line Options

The command to start the script for the display is added during installation to the USER_COMMAND_1 line in the Tweaks page on PCP. By default, this will be

```
python3 /home/tc/oled4pcp_4.py
```

#### LOGFILE=

If you specify LOGFILE=Y, the logger output from the script will be written to /var/log/oled4pcp.log, rather than to standard out.

### OLED4PCP.CFG

The oled4pcp.cfg file contains a [CONFIG] section, which contains some general settings for the app, and then a section for each display type - e.g. [SSD1322]

#### [CONFIG]

The [CONFIG] section contains a number of settings for the app. These include

```
[CONFIG]
oled_section=SSD1322
latitude=0
longitude=0
```

##### oled_section=

This setting identifies the section in the .cfg file which actually contains the settings for the display.

##### Latitude and Longitude

If you specify the latitude and longitude, the app will use these to lookup the dusk and dawn for your location and use these to adjust the contrast to the `contrast_day` and `contrast_night` settings. If you leave these both equal to zero, the app will try and lookup your location based on your public IP address and use this instead.

#### [DISPLAY SECTION]

The oled4pcp.cfg contains entries specific to the OLED device in a section referenced by the oled)section= entry. For the [SSD1322], these are

```
type=ssd1322
serial_interface=spi
serial_params={"port":0, "device":0, "gpio_DC":27, "gpio_RST":24}
device_params={"rotate":0, "mode":"1"}
```

Take care to make sure the "type" matches your actual display and is listed at https://luma-oled.readthedocs.io/en/latest. Check the "serial_interface" is correctly set to either spi or i2c and that the "serial_params" and "device_params" are set correctly for your device and connection and don't interfere with any other GPIOs in use.

If you make any changes to the oled4pcp.cfg file, you need to backup and reboot, either through the PCP UI, or through SSH

```bash
pcp bu
pcp rb
```

## Configuring PCP for Audiophonics EvoSabre DAC

Once you've setup the OLED, if you're using the Audiophonics EvoSabre, you need to also setup Squeezelite etc.

### Setup Squeezelite

Configure the Squeezelite player for the Audiophonics DAC.

1. in the PCP Web UI, select the Squeezelite Settings tab
2. In **Audio output device settings**, set card to **Audiophonics ISabre Q2M**
3. Save and Reboot

After reboot, again in the Squeezelite Settings Tab

1. Click on **Card Control**
2. In **Raspberry Pi Built-in Audio**, untick Enable/disable built-in audio to disable the built in audio.
3. Save and Reboot

After reboot, again in the Squeezelite Settings Tab

1. Type **Digital** in **ALSA volume control** setting to enable Hardware Volume Control
2. Enter a **Name of your player**
3. Type **0:dop** in **Device supports DSD/DoP** to enable DOP support
4. Choose **Save** to save the Squeezelite changes

### Poweroff/Shutdown Overlays

The DAC has built in power monitor to allow smooth shutdown. When you powerdown the DAC using the supplied remote, this script will shutdown the pi before powering off the DAC

1. In the PCP Web UI, select the Tweaks tab
2. In the **Poweroff/Shutdown Overlays** section
3. Set gpio-shutdown to Yes, GPIO-17, Active Low, Pull Up
4. Click gpio-shutdown to save the values.
5. Reboot

### HDMI Power

Unless you intend to use HDMI, you should disable HDMI power.

1. In the PCP Web UI, select the Tweaks tab
2. In PCP System Tweaks section
3. Select Off for HDMI Power
4. Save

## Configure IR Remote Control

The supplied infrared can be used to control squeezelite through configuring Infrared in PCP. Actions are configured for

- Volume Up
- Volume Down
- Next -> Forward
- Prev -> Rewind
- Up -> Next
- Down -> Previous
- Stop
- Power

To configure the IR Remote Control

1. In PC Web UI
2. Tweaks Tab
3. In IR Remote Control, select **IR Page**
4. select **Install** to Install LIRC for Squeezelite
5. In **IR device Settings** set **IR GPIO in number (IR receiver)** to 4

After rebooting, you can install the device specific control files. SSH into the PCP

```bash
wget https://raw.githubusercontent.com/peteS-UK/EvoSabre-DAC-PCP/main/SetupLirc.sh
chmod +x ./SetupLirc.sh
./SetupLirc.sh
pcp rb
```

## Credits

I've leant heavily on other people's work to try and build this extension and script. In particular, I'd like to reference

**Python2 Audiophonics script**. I started with the original python2 DietPi script, updated it to Python3, and then over time, I've removed pretty much all of the original code, but this was the genesis.

**luma.core and luma.oled and examples**. The OLED control is based on luma.core and luma.oled, and I've also used the example from https://github.com/rm-hull/luma.examples. This is copyright (c) 2017-2020 Richard Hull & Contributors.

**PyLMS**. I reused from the server.py telnet cli wrapper, but had to extend it to include a read function to implement subscription.

Dawn & Dusk timings are loaded from https://sunrise-sunset.org/api

## License

In line with the reuse of luma.core, the software is available under MIT license

The MIT License (MIT)

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
