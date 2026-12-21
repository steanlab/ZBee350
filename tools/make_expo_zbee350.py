#!/usr/bin/env python3
"""Ultra-crisp 4-color BWRY scenes for ZBee350 Hanshow Polaris Pro 350EQ-HN (480x232 & 232x480)."""
from __future__ import annotations

import argparse
import base64
import copy
import json
import struct
import zlib
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

try:
    import qrcode
except ImportError:
    qrcode = None

# Hardware constants for Hanshow Polaris Pro 350EQ-HN (ZBee350)
LONG_SIDE = 480
SHORT_SIDE = 232
STRIDE = SHORT_SIDE // 4        # 58 bytes per scanline (232 px @ 2bpp, zero padding)
RAW_BYTES = LONG_SIDE * STRIDE  # 27,840 bytes uncompressed
MAX_PAYLOAD = 20224             # 0x2E000..0x32FFF: 256 B header + 20,224 B compressed data

BLACK = (0, 0, 0)         # 0
WHITE = (255, 255, 255)   # 1
YELLOW = (255, 210, 0)    # 2
RED = (210, 0, 0)         # 3
PALETTE = (BLACK, WHITE, YELLOW, RED)
COLOR_MAP = {BLACK: 0, WHITE: 1, YELLOW: 2, RED: 3}

BAYER_ORANGE = ((YELLOW, RED), (RED, YELLOW))
BAYER_GRAY_50 = ((BLACK, WHITE), (WHITE, BLACK))
BAYER_CREAM = ((YELLOW, WHITE), (WHITE, YELLOW))

FONT_BOLD_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
)
FONT_REG_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)

PX_FONT_5X7 = {
    " ": ("...", "...", "...", "...", "...", "...", "..."),
    ".": (".", ".", ".", ".", ".", ".", "#"),
    ":": (".", "#", ".", ".", ".", "#", "."),
    "-": ("...", "...", "...", "###", "...", "...", "..."),
    "+": ("...", ".#.", ".#.", "###", ".#.", ".#.", "..."),
    "_": (".....", ".....", ".....", ".....", ".....", ".....", "#####"),
    "/": ("...#", "...#", "..#.", ".#..", ".#..", "#...", "#..."),
    "%": ("#...#", "....#", "...#.", "..#..", ".#...", "#....", "#...#"),
    "·": (".", ".", ".", "#", ".", ".", "."),
    "!": ("#", "#", "#", "#", "#", ".", "#"),
    "°": ("##.", "#.#", "##.", "...", "...", "...", "..."),
    "0": ("###.", "#..#", "#..#", "#..#", "#..#", "#..#", ".###"),
    "1": (".#.", "##.", ".#.", ".#.", ".#.", ".#.", "###"),
    "2": ("###.", "...#", "...#", ".##.", "#...", "#...", "####"),
    "3": ("###.", "...#", "...#", ".##.", "...#", "...#", "###."),
    "4": ("#..#", "#..#", "#..#", "####", "...#", "...#", "...#"),
    "5": ("####", "#...", "###.", "...#", "...#", "...#", "###."),
    "6": (".###", "#...", "###.", "#..#", "#..#", "#..#", ".##."),
    "7": ("####", "...#", "..#.", "..#.", ".#..", ".#..", ".#.."),
    "8": (".##.", "#..#", "#..#", ".##.", "#..#", "#..#", ".##."),
    "9": (".##.", "#..#", "#..#", ".###", "...#", "...#", "###."),
    "A": (".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "B": ("####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."),
    "C": (".####", "#....", "#....", "#....", "#....", "#....", ".####"),
    "D": ("####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."),
    "E": ("#####", "#....", "#....", "####.", "#....", "#....", "#####"),
    "F": ("#####", "#....", "#....", "####.", "#....", "#....", "#...."),
    "G": (".####", "#....", "#....", "#..##", "#...#", "#...#", ".####"),
    "H": ("#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "I": ("###", ".#.", ".#.", ".#.", ".#.", ".#.", "###"),
    "J": ("..###", "...#.", "...#.", "...#.", "#..#.", "#..#.", ".##.."),
    "K": ("#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"),
    "L": ("#....", "#....", "#....", "#....", "#....", "#....", "#####"),
    "M": ("#...#", "##.##", "#.#.#", "#...#", "#...#", "#...#", "#...#"),
    "N": ("#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"),
    "O": (".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "P": ("####.", "#...#", "#...#", "####.", "#....", "#....", "#...."),
    "Q": (".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"),
    "R": ("####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"),
    "S": (".####", "#....", "#....", ".###.", "....#", "....#", "####."),
    "T": ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."),
    "U": ("#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "V": ("#...#", "#...#", "#...#", "#...#", ".#.#.", ".#.#.", "..#.."),
    "W": ("#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"),
    "X": ("#...#", ".#.#.", "..#..", "..#..", "..#..", ".#.#.", "#...#"),
    "Y": ("#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."),
    "Z": ("#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"),
    "c": ("...", "...", ".##", "#..", "#..", "#..", ".##"),
    "d": ("...#", "...#", ".###", "#..#", "#..#", "#..#", ".###"),
    "g": ("....", "....", ".###", "#..#", ".###", "...#", ".##."),
    "h": ("#...", "#...", "###.", "#..#", "#..#", "#..#", "#..#"),
    "k": ("#...", "#..#", "#.#.", "##..", "#.#.", "#..#", "#..#"),
    "m": (".....", ".....", "#.#.#", "#####", "#.#.#", "#.#.#", "#.#.#"),
    "o": ("....", "....", ".##.", "#..#", "#..#", "#..#", ".##."),
    "p": ("....", "....", "###.", "#..#", "###.", "#...", "#..."),
    "v": ("....", "....", "#..#", "#..#", "#..#", ".##.", ".##."),
    "x": ("...", "...", "#.#", ".#.", ".#.", "#.#", "..."),
    "z": ("....", "....", "####", "..#.", ".#..", "#...", "####"),
}

ICONS_10 = {
    "server": ("1111111111", "1.1.....11", "1111111111", "..........", "1111111111", "1.1.....11", "1111111111", "..........", "1111111111", "1.1.....11"),
    "thermo": ("....11....", "...1..1...", "...1..1...", "...1.11...", "...1..1...", "...1.11...", "..111111..", ".11111111.", ".11111111.", "..111111.."),
    "wifi": ("..........", ".11111111.", "1........1", "..111111..", ".1......1.", "...1111...", "..........", "....11....", "....11....", ".........."),
    "nfc": ("......11..", "....1..1..", "..1..1..1.", "1..1..1..1", "1..1..1..1", "1..1..1..1", "..1..1..1.", "....1..1..", "......11..", ".........."),
}

DEFAULT_DATA = {
    "01_showcase": {
        "qr_url": "https://github.com/steanlab",
        "spec": "480x232 · 158 DPI · 1M",
    },
    "02_home_weather": {
        "header": "WARSAW · SMART HOME",
        "press": "1018 hPa",
        "time": "13:45",
        "temp": "22.8°",
        "cond": "Partly Cloudy",
        "climate": "48% RH · CO2 540",
        "security": "ARMED · 6 ZONES OK",
        "days": [
            {"name": "SUN", "icon": "sun", "hi": "24°", "lo": "14°", "style": "yellow"},
            {"name": "MON", "icon": "rain", "hi": "18°", "lo": "11°", "style": "white"},
            {"name": "TUE", "icon": "storm", "hi": "15°", "lo": "8°", "style": "red"},
        ],
    },
    "03_printer": {
        "header": "VORON 2.4 · ABS",
        "status": "PRINTING",
        "pct": 74,
        "layer": "L188/254",
        "eta": "42m",
        "file": "POGO_JIG_V3.GCODE",
        "noz": "245°",
        "bed": "105°",
        "chm": "52°",
        "fan": "100%",
    },
    "04_transit": {
        "stop": "CENTRUM · LIVE",
        "time": "14:28",
        "rows": [
            {"line": "M1", "dest": "Kabaty", "eta": "NOW", "style": "red"},
            {"line": "175", "dest": "Lotnisko Chopin", "eta": "4 min", "style": "yellow"},
            {"line": "S2", "dest": "Warszawa Wschodnia", "eta": "11 min", "style": "white"},
        ],
        "footer": "GTFS-RT · NFC TAP TO REFRESH",
    },
    "05_energy": {
        "badge": "SELF 92%",
        "solar_kw": "3.8 kW",
        "home_kw": "1.4 kW",
        "batt_pct": 86,
        "solar": [0, 0, 4, 16, 38, 64, 86, 98, 92, 74, 48, 22, 6, 0],
        "load": [18, 16, 15, 24, 36, 32, 28, 30, 38, 52, 72, 66, 44, 24],
    },
    "06_media": {
        "tag1": "HI-FI",
        "tag2": "FLAC",
        "title": "Midnight City",
        "artist": "M83 · Hurry Up, We're Dreaming",
        "pos": "02:29",
        "dur": "04:03",
        "pct": 62,
        "eq": [35, 65, 92, 55, 80, 96, 68, 48],
    },
    "07_portrait": {
        "header": "STUDIO · ENTRY",
        "mode": "HOME MODE",
        "sub": "6 ZONES OK",
        "temp": "22.8°",
        "rh": "46% RH",
        "co2": "540",
        "mail": "2 PARCELS",
        "solar_kw": "3.8 kW",
        "bars": [14, 28, 52, 76, 96, 88, 64, 38, 18],
        "nfc": "TAP NFC: NEXT",
    },
    "08_homelab": {
        "node": "PVE-01 · ZFS OK",
        "uptime": "UP 42d",
        "cpu": 18,
        "temp": 49,
        "ups": "98% 44m",
        "svc_ok": 24,
        "svc_tot": 24,
        "net": "940M",
        "curve": [16, 22, 18, 34, 62, 78, 44, 24, 18, 22, 52, 32, 24, 19, 17, 18],
        "nfc": "SILENCE 30m",
    },
    "09_office": {
        "on_air": False,
        "until": "15:30",
        "co2": 940,
        "temp": "22.4°",
        "rh": "46%",
        "next_time": "15:00",
        "next_title": "Arch Sync",
        "soon": True,
    },
    "10_guest_wifi": {
        "room": "GUEST WI-FI",
        "ssid": "ZBee_Guest",
        "pass": "Smart2026!",
        "valid": "VALID 24H",
        "nfc": "NFC: NEW KEY",
    },
    "11_freezer": {
        "name": "FREEZER-01",
        "temp": "-18.6°",
        "door_open": False,
        "door_info": "DOOR CLOSED",
        "watts": "42 W",
        "comp": "RUN",
        "series": [-19.2, -19.0, -18.8, -18.4, -17.8, -18.1, -18.7, -19.1, -18.9, -18.6],
        "nfc": "SUPERFREEZE",
    },
}


def get_font(bold: bool, size: int):
    for p in (FONT_BOLD_CANDIDATES if bold else FONT_REG_CANDIDATES):
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                pass
    return ImageFont.load_default()


def new_canvas(w: int, h: int, bg=WHITE):
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    d.fontmode = "1"
    return im, d


def px_glyph(ch: str):
    return PX_FONT_5X7[ch] if ch in PX_FONT_5X7 else PX_FONT_5X7.get(ch.upper(), PX_FONT_5X7[" "])


def px_width(txt: str, scale: int = 1) -> int:
    if not txt:
        return 0
    return (sum(len(px_glyph(c)[0]) for c in txt) + (len(txt) - 1)) * scale


def draw_px(d, x: int, y: int, txt: str, fill, scale: int = 1):
    cx = x
    for ch in txt:
        g = px_glyph(ch)
        for ry, row in enumerate(g):
            for rx, bit in enumerate(row):
                if bit == "#":
                    if scale == 1:
                        d.point((cx + rx, y + ry), fill=fill)
                    else:
                        d.rectangle(
                            [cx + rx * scale, y + ry * scale, cx + (rx + 1) * scale - 1, y + (ry + 1) * scale - 1],
                            fill=fill,
                        )
        cx += (len(g[0]) + 1) * scale


def center_px(d, box, txt: str, fill, scale: int = 1):
    x0, y0, x1, y1 = box
    draw_px(d, x0 + (x1 - x0 - px_width(txt, scale)) // 2, y0 + (y1 - y0 - 7 * scale) // 2, txt, fill, scale)


def left_px(d, x: int, y0: int, y1: int, txt: str, fill, scale: int = 1):
    draw_px(d, x, y0 + (y1 - y0 - 7 * scale) // 2, txt, fill, scale)


def right_px(d, x_right: int, y0: int, y1: int, txt: str, fill, scale: int = 1):
    draw_px(d, x_right - px_width(txt, scale), y0 + (y1 - y0 - 7 * scale) // 2, txt, fill, scale)


def measure_box(d, txt: str, font):
    b = d.textbbox((0, 0), txt, font=font)
    return b[2] - b[0], b[3] - b[1], b[0], b[1]


def fit_text(d, txt: str, bold: bool, max_w: int, start_sz: int, min_sz: int = 10):
    sz = start_sz
    while sz >= min_sz:
        f = get_font(bold, sz)
        if measure_box(d, txt, f)[0] <= max_w:
            return txt, f
        sz -= 1
    f = get_font(bold, min_sz)
    s = txt
    while len(s) > 1 and measure_box(d, s + "...", f)[0] > max_w:
        s = s[:-1]
    return (s + "...") if s != txt else s, f


def center_ttf(d, box, txt: str, font, fill):
    x0, y0, x1, y1 = box
    tw, th, bx, by = measure_box(d, txt, font)
    d.text((x0 + (x1 - x0 - tw) // 2 - bx, y0 + (y1 - y0 - th) // 2 - by), txt, font=font, fill=fill)


def left_ttf(d, x: int, y0: int, y1: int, txt: str, font, fill):
    _, th, bx, by = measure_box(d, txt, font)
    d.text((x - bx, y0 + (y1 - y0 - th) // 2 - by), txt, font=font, fill=fill)


def right_ttf(d, x_right: int, y0: int, y1: int, txt: str, font, fill):
    tw, th, bx, by = measure_box(d, txt, font)
    d.text((x_right - tw - bx, y0 + (y1 - y0 - th) // 2 - by), txt, font=font, fill=fill)


def draw_bayer_rounded(im, box, pat2x2, radius=0, outline=None, width=1):
    x0, y0, x1, y1 = box
    w, h = x1 - x0 + 1, y1 - y0 + 1
    mask = Image.new("1", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=1)
    px, mpx = im.load(), mask.load()
    for yy in range(h):
        gy = y0 + yy
        if 0 <= gy < im.height:
            row = pat2x2[gy & 1]
            for xx in range(w):
                gx = x0 + xx
                if 0 <= gx < im.width and mpx[xx, yy]:
                    px[gx, gy] = row[gx & 1]
    if outline is not None:
        ImageDraw.Draw(im).rounded_rectangle(box, radius=radius, outline=outline, width=width)


def fill_pattern_box(im, box, pat2x2):
    x0, y0, x1, y1 = box
    px = im.load()
    for yy in range(max(0, y0), min(im.height, y1 + 1)):
        row = pat2x2[yy & 1]
        for xx in range(max(0, x0), min(im.width, x1 + 1)):
            px[xx, yy] = row[xx & 1]


def draw_hazard_strip(im, box, c1=YELLOW, c2=BLACK, stripe_w=6):
    x0, y0, x1, y1 = box
    px = im.load()
    for yy in range(max(0, y0), min(im.height, y1 + 1)):
        for xx in range(max(0, x0), min(im.width, x1 + 1)):
            px[xx, yy] = c1 if ((xx + yy) // stripe_w) % 2 == 0 else c2


def draw_icon(d, x: int, y: int, name: str, col, scale: int = 2):
    for ry, row in enumerate(ICONS_10[name]):
        for cx, ch in enumerate(row):
            if ch == "1":
                if scale == 1:
                    d.point((x + cx, y + ry), fill=col)
                else:
                    d.rectangle(
                        [x + cx * scale, y + ry * scale, x + (cx + 1) * scale - 1, y + (ry + 1) * scale - 1],
                        fill=col,
                    )


def draw_sun(d, cx: int, cy: int, r: int, ray: int, col, width: int = 2):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        d.line([cx + dx * (r + 3), cy + dy * (r + 3), cx + dx * (r + ray), cy + dy * (r + ray)], fill=col, width=width)
    d1, d2 = int((r + 3) * 0.7), int((r + ray) * 0.7)
    for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
        d.line([cx + sx * d1, cy + sy * d1, cx + sx * d2, cy + sy * d2], fill=col, width=width)


def draw_cloud(d, x: int, y: int, fill_c, out_c):
    d.ellipse([x + 6, y + 6, x + 28, y + 26], fill=fill_c, outline=out_c, width=2)
    d.ellipse([x + 20, y, x + 46, y + 26], fill=fill_c, outline=out_c, width=2)
    d.ellipse([x + 34, y + 8, x + 54, y + 26], fill=fill_c, outline=out_c, width=2)
    d.rectangle([x + 12, y + 12, x + 46, y + 26], fill=fill_c)
    d.line([x + 12, y + 26, x + 46, y + 26], fill=out_c, width=2)


def draw_house(d, x: int, y: int, col, accent):
    d.polygon([(x + 16, y), (x, y + 14), (x + 32, y + 14)], fill=accent, outline=col)
    d.rectangle([x + 4, y + 14, x + 28, y + 32], fill=col)
    d.rectangle([x + 12, y + 20, x + 20, y + 32], fill=accent)


def draw_envelope(d, x: int, y: int, col, bg):
    d.rounded_rectangle([x, y, x + 32, y + 22], radius=3, fill=col)
    d.line([x + 3, y + 3, x + 16, y + 13], fill=bg, width=2)
    d.line([x + 29, y + 3, x + 16, y + 13], fill=bg, width=2)


def draw_arrow_right(d, x0: int, x1: int, y: int, col):
    d.line([x0, y, x1 - 6, y], fill=col, width=3)
    d.polygon([(x1, y), (x1 - 8, y - 6), (x1 - 8, y + 6)], fill=col)


def draw_qr_box(im, d, x: int, y: int, size: int, url: str):
    if qrcode is None:
        d.rectangle([x, y, x + size - 1, y + size - 1], fill=WHITE, outline=BLACK, width=2)
        center_px(d, (x, y, x + size, y + size), "NO QR", RED, scale=2)
        return
    qr = qrcode.QRCode(border=1, box_size=1, error_correction=qrcode.constants.ERROR_CORRECT_L)
    qr.add_data(url)
    qr.make(fit=True)
    raw = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    scale = max(1, size // raw.size[0])
    target = raw.size[0] * scale
    im.paste(raw.resize((target, target), Image.NEAREST), (x + (size - target) // 2, y + (size - target) // 2))


def draw_area_curve(im, d, box, values, fill_pat, line_col, min_col=YELLOW, max_col=RED):
    x0, y0, x1, y1 = box
    vals = [float(v) for v in values]
    vmin, vmax = min(vals), max(vals)
    span = max(0.1, vmax - vmin)
    px, pts = im.load(), []
    for xx in range(x0, x1 + 1):
        t = (xx - x0) * (len(vals) - 1) / max(1, (x1 - x0))
        idx = min(len(vals) - 2, int(t))
        v = vals[idx] * (1.0 - (t - idx)) + vals[idx + 1] * (t - idx)
        yy = int(y1 - ((v - vmin) / span) * (y1 - y0))
        pts.append((xx, yy))
        for fy in range(yy, y1 + 1):
            px[xx, fy] = fill_pat[fy & 1][xx & 1]
    for i in range(len(pts) - 1):
        d.line([pts[i], pts[i + 1]], fill=line_col, width=2)
    for idx_m, mcol in ((vals.index(vmin), min_col), (vals.index(vmax), max_col)):
        mx = int(x0 + idx_m * (x1 - x0) / max(1, len(vals) - 1))
        my = int(y1 - ((vals[idx_m] - vmin) / span) * (y1 - y0))
        d.ellipse([mx - 4, my - 4, mx + 4, my + 4], fill=mcol, outline=BLACK, width=1)


def make_01_showcase(cfg: dict):
    im, d = new_canvas(480, 232, WHITE)
    draw_bayer_rounded(im, (12, 12, 304, 224), BAYER_GRAY_50, radius=10)
    d.rounded_rectangle([6, 6, 298, 218], radius=10, fill=BLACK)

    draw_bayer_rounded(im, (16, 16, 198, 40), BAYER_ORANGE, radius=5)
    center_px(d, (16, 16, 198, 40), "ZIGBEE 3 · BWRY", BLACK, scale=2)
    d.rounded_rectangle([206, 16, 288, 40], radius=5, fill=RED)
    center_px(d, (206, 16, 288, 40), "NO HUB", WHITE, scale=2)

    left_ttf(d, 16, 48, 96, "ZBee350", get_font(True, 40), WHITE)
    right_ttf(d, 288, 50, 74, '3.50"', get_font(True, 18), YELLOW)
    left_px(d, 16, 100, 118, cfg["spec"], YELLOW, scale=2)
    d.line([16, 125, 288, 125], fill=YELLOW, width=2)

    pills = (
        (16, WHITE, BLACK, "0 mW", RED, "STATIC"),
        (110, YELLOW, BLACK, "NFC", BLACK, "WAKEUP"),
        (204, RED, WHITE, "Z2M", WHITE, "OTA OK"),
    )
    f20 = get_font(True, 20)
    for px0, bg, fg1, t1, fg2, t2 in pills:
        d.rounded_rectangle([px0, 134, px0 + 84, 206], radius=7, fill=bg)
        center_ttf(d, (px0, 140, px0 + 84, 174), t1, f20, fg1)
        center_px(d, (px0, 178, px0 + 84, 200), t2, fg2, scale=2)

    draw_bayer_rounded(im, (316, 12, 474, 224), BAYER_GRAY_50, radius=10)
    d.rounded_rectangle([310, 6, 468, 218], radius=10, fill=WHITE, outline=BLACK, width=2)
    draw_qr_box(im, d, 320, 14, 138, cfg["qr_url"])
    d.rounded_rectangle([320, 174, 458, 206], radius=6, fill=RED)
    center_px(d, (320, 174, 458, 206), "SCAN GITHUB", WHITE, scale=2)
    return im


def make_02_home_weather(cfg: dict):
    im, d = new_canvas(480, 232, WHITE)

    d.rectangle([0, 0, 479, 36], fill=BLACK)
    left_ttf(d, 12, 4, 32, cfg["header"], get_font(True, 16), WHITE)
    d.rounded_rectangle([294, 6, 388, 30], radius=5, fill=YELLOW)
    center_ttf(d, (294, 6, 388, 30), cfg["press"], get_font(True, 13), BLACK)
    right_ttf(d, 452, 4, 32, cfg["time"], get_font(True, 16), WHITE)
    d.ellipse([460, 13, 470, 23], fill=RED)

    draw_sun(d, 42, 74, 15, 8, YELLOW, width=2)
    draw_cloud(d, 24, 76, WHITE, BLACK)
    left_ttf(d, 92, 48, 108, cfg["temp"], get_font(True, 46), BLACK)
    left_ttf(d, 14, 114, 140, cfg["cond"], get_font(True, 16), BLACK)

    d.rounded_rectangle([10, 148, 214, 224], radius=8, fill=BLACK)
    left_ttf(d, 20, 154, 180, cfg["climate"], get_font(True, 15), WHITE)
    d.rounded_rectangle([18, 188, 206, 216], radius=5, fill=YELLOW)
    center_ttf(d, (18, 188, 206, 216), cfg["security"], get_font(True, 13), BLACK)

    d.line([224, 46, 224, 222], fill=BLACK, width=2)

    card_specs = ((232, 310), (316, 394), (400, 474))
    for day, (x0, x1) in zip(cfg["days"][:3], card_specs):
        st = day["style"]
        cx = (x0 + x1) // 2
        if st == "yellow":
            d.rounded_rectangle([x0, 46, x1, 224], radius=10, fill=YELLOW, outline=BLACK, width=2)
            fg = BLACK
        elif st == "red":
            d.rounded_rectangle([x0, 46, x1, 224], radius=10, fill=RED)
            fg = WHITE
        else:
            d.rounded_rectangle([x0, 46, x1, 224], radius=10, fill=WHITE, outline=BLACK, width=2)
            fg = BLACK

        center_ttf(d, (x0, 54, x1, 78), day["name"], get_font(True, 16), fg)
        if day["icon"] == "sun":
            draw_sun(d, cx, 114, 14, 7, BLACK, width=2)
            d.ellipse([cx - 8, 106, cx + 8, 122], fill=RED)
        elif day["icon"] == "rain":
            draw_cloud(d, cx - 28, 88, WHITE, BLACK)
            for rx in (cx - 12, cx, cx + 12):
                d.line([rx, 120, rx - 5, 134], fill=RED, width=2)
        else:
            draw_cloud(d, cx - 28, 86, WHITE, WHITE)
            d.polygon([(cx + 4, 110), (cx - 8, 128), (cx + 2, 128), (cx - 4, 142), (cx + 14, 122), (cx + 3, 122)], fill=YELLOW)

        center_ttf(d, (x0, 148, x1, 184), day["hi"], get_font(True, 24), fg)
        center_ttf(d, (x0, 186, x1, 214), day["lo"], get_font(False, 16), fg)
    return im


def make_03_printer(cfg: dict):
    im, d = new_canvas(480, 232, WHITE)
    d.rounded_rectangle([6, 6, 473, 225], radius=10, fill=BLACK)

    draw_hazard_strip(im, (6, 6, 56, 38), YELLOW, BLACK, stripe_w=6)
    d.rectangle([56, 6, 473, 38], fill=YELLOW)
    left_ttf(d, 66, 8, 36, cfg["header"], get_font(True, 16), BLACK)
    d.rounded_rectangle([358, 10, 467, 34], radius=5, fill=RED)
    center_px(d, (358, 10, 467, 34), cfg["status"], WHITE, scale=2)

    d.rounded_rectangle([14, 46, 250, 217], radius=8, fill=BLACK, outline=YELLOW, width=2)
    left_ttf(d, 24, 52, 108, f"{int(cfg['pct'])}%", get_font(True, 46), WHITE)
    right_px(d, 240, 56, 74, cfg["layer"], YELLOW, scale=2)
    d.rounded_rectangle([166, 82, 240, 108], radius=5, fill=RED)
    center_ttf(d, (166, 82, 240, 108), cfg["eta"], get_font(True, 15), WHITE)

    d.rectangle([24, 122, 240, 160], outline=WHITE, width=2)
    filled = max(0, min(10, int(round(int(cfg["pct"]) / 10))))
    for i in range(10):
        sx = 29 + i * 21
        box = (sx, 127, sx + 16, 155)
        if i < max(0, filled - 2):
            d.rectangle(box, fill=YELLOW)
        elif i < filled:
            fill_pattern_box(im, box, BAYER_ORANGE)
        else:
            fill_pattern_box(im, box, BAYER_GRAY_50)

    ft, ff = fit_text(d, cfg["file"], True, 214, 15)
    left_ttf(d, 24, 174, 206, ft, ff, WHITE)

    cards = (
        (258, 46, RED, YELLOW, "NOZZLE", WHITE, cfg["noz"]),
        (365, 46, YELLOW, BLACK, "HOTBED", BLACK, cfg["bed"]),
        (258, 135, WHITE, BLACK, "CHAMBER", BLACK, cfg["chm"]),
        (365, 135, WHITE, BLACK, "FAN", RED, cfg["fan"]),
    )
    f26 = get_font(True, 26)
    for cx, cy, bg, c1, title, c2, val in cards:
        d.rounded_rectangle([cx, cy, cx + 100, cy + 82], radius=8, fill=bg)
        left_px(d, cx + 10, cy + 10, cy + 28, title, c1, scale=2)
        left_ttf(d, cx + 10, cy + 36, cy + 74, val, f26, c2)
    return im


def make_04_transit(cfg: dict):
    im, d = new_canvas(480, 232, WHITE)
    d.rounded_rectangle([6, 6, 473, 225], radius=10, fill=BLACK)

    d.rectangle([6, 6, 473, 38], fill=YELLOW)
    left_ttf(d, 16, 8, 36, cfg["stop"], get_font(True, 16), BLACK)
    d.rounded_rectangle([382, 10, 466, 34], radius=5, fill=BLACK)
    center_ttf(d, (382, 10, 466, 34), cfg["time"], get_font(True, 15), WHITE)

    styles = {
        "red": (RED, WHITE, RED, WHITE),
        "yellow": (YELLOW, BLACK, BLACK, YELLOW),
        "white": (WHITE, BLACK, BLACK, WHITE),
    }
    rows = cfg["rows"][:4]
    row_h = 152 // max(1, len(rows))
    for idx, row in enumerate(rows):
        ry = 44 + idx * row_h
        rbg, rfg, ebg, efg = styles[row["style"]]
        d.rounded_rectangle([14, ry + 4, 82, ry + row_h - 6], radius=6, fill=rbg)
        center_ttf(d, (14, ry + 4, 82, ry + row_h - 6), row["line"], get_font(True, 20), rfg)
        dt, df = fit_text(d, row["dest"], True, 268, 22)
        left_ttf(d, 94, ry + 4, ry + row_h - 6, dt, df, WHITE)
        if ebg != BLACK:
            d.rounded_rectangle([376, ry + 4, 465, ry + row_h - 6], radius=6, fill=ebg)
            center_ttf(d, (376, ry + 4, 465, ry + row_h - 6), row["eta"], get_font(True, 18), efg)
        else:
            right_ttf(d, 465, ry + 4, ry + row_h - 6, row["eta"], get_font(True, 20), efg)
        if idx < len(rows) - 1:
            fill_pattern_box(im, (14, ry + row_h - 2, 465, ry + row_h - 1), BAYER_GRAY_50)

    d.ellipse([16, 204, 24, 212], fill=RED)
    left_ttf(d, 32, 198, 220, cfg["footer"], get_font(True, 12), WHITE)
    return im


def make_05_energy(cfg: dict):
    im, d = new_canvas(480, 232, WHITE)
    d.rectangle([6, 6, 473, 225], outline=BLACK, width=2)

    d.rectangle([6, 6, 473, 36], fill=BLACK)
    left_ttf(d, 16, 8, 34, "HOME ENERGY FLOW", get_font(True, 15), WHITE)
    d.rounded_rectangle([350, 10, 466, 32], radius=5, fill=YELLOW)
    center_px(d, (350, 10, 466, 32), cfg["badge"], BLACK, scale=2)

    d.rounded_rectangle([14, 44, 144, 122], radius=8, fill=YELLOW, outline=BLACK, width=2)
    draw_sun(d, 34, 64, 8, 5, RED, width=2)
    left_px(d, 54, 54, 72, "SOLAR", BLACK, scale=2)
    center_ttf(d, (16, 80, 142, 114), cfg["solar_kw"], get_font(True, 22), BLACK)

    draw_arrow_right(d, 148, 168, 83, BLACK)
    d.rounded_rectangle([172, 44, 302, 122], radius=8, fill=BLACK)
    draw_house(d, 180, 49, WHITE, YELLOW)
    left_px(d, 222, 54, 72, "HOME", YELLOW, scale=2)
    center_ttf(d, (174, 80, 300, 114), cfg["home_kw"], get_font(True, 22), WHITE)

    draw_arrow_right(d, 306, 326, 83, RED)
    d.rounded_rectangle([330, 44, 465, 122], radius=8, fill=WHITE, outline=BLACK, width=2)
    left_px(d, 340, 54, 72, "BATT", BLACK, scale=2)
    left_ttf(d, 340, 80, 114, f"{int(cfg['batt_pct'])}%", get_font(True, 24), RED)
    d.rectangle([416, 66, 452, 98], outline=BLACK, width=2)
    d.rectangle([452, 76, 457, 88], fill=BLACK)
    fill_w = max(2, int(30 * max(0, min(100, int(cfg["batt_pct"]))) / 100))
    fill_pattern_box(im, (419, 69, 419 + fill_w, 95), BAYER_ORANGE)

    d.rectangle([14, 130, 465, 217], fill=WHITE, outline=BLACK, width=2)
    left_px(d, 22, 138, 156, "SOLAR", BLACK, scale=2)
    left_px(d, 22, 162, 180, "LOAD", RED, scale=2)
    left_px(d, 22, 186, 204, "24H", BLACK, scale=2)

    solar = cfg["solar"][:14]
    load = cfg["load"][:14]
    for i in range(len(solar)):
        bx = 102 + i * 25
        sh = int(solar[i] * 60 / 100)
        lh = int(load[i] * 60 / 100)
        if sh > 0:
            d.rectangle([bx, 200 - sh, bx + 10, 200], fill=YELLOW, outline=BLACK, width=1)
        d.rectangle([bx + 11, 200 - lh, bx + 21, 200], fill=RED if load[i] >= 65 else BLACK)
    d.line([98, 201, 456, 201], fill=BLACK, width=2)
    f10 = get_font(False, 10)
    for hx, lbl in ((102, "00h"), (188, "06h"), (274, "12h"), (360, "18h"), (436, "24h")):
        d.text((hx, 203), lbl, font=f10, fill=BLACK)
    return im


def make_06_media(cfg: dict):
    im, d = new_canvas(480, 232, WHITE)
    d.rectangle([6, 6, 473, 225], fill=BLACK)

    d.rounded_rectangle([14, 14, 194, 217], radius=10, fill=YELLOW)
    cx, cy = 104, 116
    d.ellipse([cx - 76, cy - 76, cx + 76, cy + 76], fill=BLACK)
    for r in (64, 50, 36):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=WHITE, width=1)
    d.ellipse([cx - 22, cy - 22, cx + 22, cy + 22], fill=RED)
    d.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=WHITE)
    d.line([172, 28, 160, 96], fill=WHITE, width=3)
    d.line([160, 96, 142, 130], fill=RED, width=3)

    d.rounded_rectangle([206, 16, 276, 40], radius=5, fill=RED)
    center_px(d, (206, 16, 276, 40), cfg["tag1"], WHITE, scale=2)
    d.rounded_rectangle([394, 16, 464, 40], radius=5, fill=YELLOW)
    center_px(d, (394, 16, 464, 40), cfg["tag2"], BLACK, scale=2)

    tt, tf = fit_text(d, cfg["title"], True, 256, 28)
    left_ttf(d, 206, 48, 88, tt, tf, WHITE)
    at, af = fit_text(d, cfg["artist"], True, 256, 16)
    left_ttf(d, 206, 92, 120, at, af, YELLOW)

    draw_bayer_rounded(im, (206, 134, 464, 144), BAYER_GRAY_50, radius=4)
    px_end = 206 + int(258 * max(0, min(100, int(cfg["pct"]))) / 100)
    d.rounded_rectangle([206, 134, px_end, 144], radius=4, fill=YELLOW)
    d.ellipse([px_end - 7, 131, px_end + 7, 145], fill=RED, outline=WHITE, width=2)
    left_px(d, 206, 152, 168, cfg["pos"], WHITE, scale=2)
    right_px(d, 464, 152, 168, cfg["dur"], WHITE, scale=2)

    d.polygon([(220, 184), (206, 196), (220, 208)], fill=WHITE)
    d.polygon([(236, 180), (236, 212), (260, 196)], fill=YELLOW)
    d.polygon([(274, 184), (288, 196), (274, 208)], fill=WHITE)

    for i, val in enumerate(cfg["eq"][:8]):
        ex = 328 + i * 17
        eh = max(4, int(val * 38 / 100))
        d.rectangle([ex, 214 - eh, ex + 12, 214], fill=RED if val >= 85 else YELLOW)
    return im


def make_07_portrait(cfg: dict):
    im, d = new_canvas(232, 480, WHITE)

    d.rectangle([6, 6, 225, 42], fill=BLACK)
    left_ttf(d, 16, 8, 40, cfg["header"], get_font(True, 16), WHITE)
    d.ellipse([204, 18, 216, 30], fill=RED)

    draw_bayer_rounded(im, (18, 56, 222, 168), BAYER_GRAY_50, radius=10)
    d.rounded_rectangle([12, 50, 216, 162], radius=10, fill=YELLOW, outline=BLACK, width=2)
    draw_house(d, 98, 58, BLACK, RED)
    center_ttf(d, (16, 98, 212, 130), cfg["mode"], get_font(True, 22), BLACK)
    center_px(d, (16, 134, 212, 152), cfg["sub"], BLACK, scale=2)

    d.rounded_rectangle([12, 174, 219, 272], radius=10, fill=BLACK)
    left_px(d, 22, 182, 198, "TEMP", YELLOW, scale=2)
    left_ttf(d, 22, 204, 238, cfg["temp"], get_font(True, 26), WHITE)
    left_ttf(d, 22, 242, 264, cfg["rh"], get_font(True, 13), YELLOW)
    d.line([122, 186, 122, 260], fill=WHITE, width=2)
    left_px(d, 132, 182, 198, "CO2", YELLOW, scale=2)
    left_ttf(d, 132, 204, 238, cfg["co2"], get_font(True, 24), WHITE)
    left_ttf(d, 132, 242, 264, "ppm OK", get_font(True, 13), WHITE)

    d.rounded_rectangle([12, 282, 219, 344], radius=10, fill=RED)
    draw_envelope(d, 22, 302, WHITE, RED)
    left_px(d, 64, 290, 306, "MAILBOX", YELLOW, scale=2)
    left_ttf(d, 64, 310, 338, cfg["mail"], get_font(True, 20), WHITE)

    d.rounded_rectangle([12, 354, 219, 472], radius=10, fill=WHITE, outline=BLACK, width=2)
    left_px(d, 22, 362, 378, "SOLAR", BLACK, scale=2)
    right_ttf(d, 209, 360, 382, cfg["solar_kw"], get_font(True, 15), RED)
    for i, val in enumerate(cfg["bars"][:9]):
        bx = 22 + i * 21
        bh = max(4, int(val * 48 / 100))
        box = (bx, 438 - bh, bx + 15, 438)
        if val >= 90:
            d.rectangle(box, fill=RED)
        elif val >= 50:
            fill_pattern_box(im, box, BAYER_ORANGE)
        else:
            d.rectangle(box, fill=BLACK)
    d.line([20, 440, 210, 440], fill=BLACK, width=2)
    center_px(d, (16, 446, 215, 466), cfg["nfc"], RED, scale=2)
    return im


def make_08_homelab(cfg: dict):
    im, d = new_canvas(480, 232, WHITE)
    ok, tot = int(cfg["svc_ok"]), int(cfg["svc_tot"])
    temp = int(cfg["temp"])
    err = ok < tot or temp >= 80
    d.rectangle([6, 6, 473, 225], fill=BLACK)

    d.rectangle([6, 6, 473, 38], fill=RED if err else YELLOW)
    fg = WHITE if err else BLACK
    draw_icon(d, 14, 12, "server", fg, scale=2)
    left_ttf(d, 42, 8, 36, cfg["node"], get_font(True, 16), fg)
    right_ttf(d, 463, 8, 36, cfg["uptime"], get_font(True, 15), fg)

    d.line([278, 39, 278, 225], fill=WHITE, width=2)
    left_px(d, 16, 46, 62, "CPU LOAD", YELLOW, scale=2)
    left_ttf(d, 16, 66, 110, f"{int(cfg['cpu'])}%", get_font(True, 40), WHITE)
    if temp >= 75:
        d.rounded_rectangle([196, 66, 266, 98], radius=6, fill=RED)
        center_ttf(d, (196, 66, 266, 98), f"{temp}°C", get_font(True, 18), WHITE)
    else:
        right_ttf(d, 266, 68, 100, f"{temp}°C", get_font(True, 20), YELLOW)

    draw_area_curve(im, d, (16, 118, 266, 212), cfg["curve"][:16], BAYER_GRAY_50, WHITE)
    d.line([16, 213, 266, 213], fill=WHITE, width=2)

    for yy in (84, 131, 178):
        d.line([279, yy, 473, yy], fill=WHITE, width=2)
    f16 = get_font(True, 16)
    left_px(d, 288, 39, 84, "UPS", YELLOW, scale=2)
    right_ttf(d, 464, 39, 84, cfg["ups"], f16, WHITE)
    if ok < tot:
        d.rectangle([279, 85, 473, 130], fill=RED)
    left_px(d, 288, 85, 131, "SVC", WHITE if ok < tot else YELLOW, scale=2)
    right_ttf(d, 464, 85, 131, f"{ok}/{tot}", f16, WHITE)
    left_px(d, 288, 132, 178, "NET", YELLOW, scale=2)
    right_ttf(d, 464, 132, 178, cfg["net"], f16, WHITE)
    draw_icon(d, 288, 192, "nfc", YELLOW, scale=2)
    right_ttf(d, 464, 179, 225, cfg["nfc"], get_font(True, 14), WHITE)
    return im


def make_09_office(cfg: dict):
    im, d = new_canvas(480, 232, WHITE)
    on_air = bool(cfg["on_air"])
    co2 = int(cfg["co2"])
    d.rectangle([6, 6, 473, 225], outline=BLACK, width=2)

    if on_air:
        d.rectangle([6, 6, 473, 40], fill=RED)
        d.ellipse([16, 16, 28, 28], fill=WHITE)
        left_ttf(d, 38, 8, 38, "ON AIR · BUSY", get_font(True, 16), WHITE)
        right_ttf(d, 464, 8, 38, cfg["until"], get_font(True, 16), YELLOW)
        nfc_txt = "NFC: SET FREE"
    else:
        d.rectangle([6, 6, 473, 40], fill=BLACK)
        d.ellipse([16, 16, 28, 28], fill=YELLOW)
        left_ttf(d, 38, 8, 38, "STUDIO · FREE", get_font(True, 16), WHITE)
        nfc_txt = "NFC: SET BUSY"

    c_bg, c_fg, tag = (RED, WHITE, "HIGH CO2!") if co2 >= 1200 else ((YELLOW, BLACK, "VENTILATE") if co2 >= 800 else (WHITE, BLACK, "AIR GOOD"))
    d.rectangle([7, 41, 266, 224], fill=c_bg)
    d.line([267, 41, 267, 225], fill=BLACK, width=2)
    left_px(d, 16, 50, 68, f"CO2 · {tag}", c_fg, scale=2)

    f_num, f_ppm = get_font(True, 56), get_font(True, 20)
    num_s = f"{co2}"
    nw, _, _, _ = measure_box(d, num_s, f_num)
    left_ttf(d, 16, 80, 162, num_s, f_num, c_fg)
    left_ttf(d, 16 + nw + 10, 114, 158, "ppm", f_ppm, c_fg)

    d.line([7, 180, 266, 180], fill=BLACK, width=2)
    left_ttf(d, 16, 184, 222, f"{cfg['temp']}  ·  {cfg['rh']} RH", get_font(True, 15), c_fg)

    if cfg["soon"]:
        d.rounded_rectangle([278, 52, 462, 84], radius=6, fill=YELLOW)
        center_ttf(d, (278, 52, 462, 84), f"NEXT · {cfg['next_time']}", get_font(True, 15), BLACK)
    else:
        center_ttf(d, (278, 52, 462, 84), f"NEXT {cfg['next_time']}", get_font(True, 15), BLACK)
    mt, mf = fit_text(d, cfg["next_title"], True, 188, 24)
    center_ttf(d, (274, 92, 466, 174), mt, mf, BLACK)

    d.rectangle([267, 180, 473, 225], fill=BLACK)
    draw_icon(d, 278, 193, "nfc", YELLOW, scale=2)
    left_ttf(d, 306, 182, 224, nfc_txt, get_font(True, 14), WHITE)
    return im


def make_10_guest_wifi(cfg: dict):
    im, d = new_canvas(480, 232, WHITE)
    d.rectangle([6, 6, 473, 225], outline=BLACK, width=2)
    draw_qr_box(im, d, 14, 14, 172, f"WIFI:T:WPA;S:{cfg['ssid']};P:{cfg['pass']};;")
    d.rectangle([14, 190, 186, 218], fill=YELLOW, outline=BLACK, width=2)
    center_px(d, (14, 190, 186, 218), "SCAN WI-FI", BLACK, scale=2)

    d.rectangle([196, 6, 473, 225], fill=BLACK)
    d.rectangle([196, 6, 473, 40], fill=YELLOW)
    draw_icon(d, 206, 13, "wifi", BLACK, scale=2)
    left_ttf(d, 234, 8, 38, cfg["room"], get_font(True, 16), BLACK)

    left_px(d, 210, 48, 64, "SSID", YELLOW, scale=2)
    st, sf = fit_text(d, cfg["ssid"], True, 250, 26)
    left_ttf(d, 210, 68, 108, st, sf, WHITE)
    d.line([210, 113, 460, 113], fill=WHITE, width=2)
    left_px(d, 210, 120, 136, "PASSWORD", YELLOW, scale=2)
    pt, pf = fit_text(d, cfg["pass"], True, 250, 26)
    left_ttf(d, 210, 140, 180, pt, pf, WHITE)

    d.line([196, 184, 473, 184], fill=WHITE, width=2)
    left_ttf(d, 210, 186, 223, cfg["valid"], get_font(True, 13), YELLOW)
    right_ttf(d, 462, 186, 223, cfg["nfc"], get_font(True, 13), WHITE)
    return im


def make_11_freezer(cfg: dict):
    im, d = new_canvas(232, 480, WHITE)
    open_d = bool(cfg["door_open"])
    d.rectangle([6, 6, 225, 473], outline=BLACK, width=2)
    d.rectangle([6, 6, 225, 46], fill=BLACK)
    draw_icon(d, 14, 16, "thermo", YELLOW, scale=2)
    left_ttf(d, 42, 8, 44, cfg["name"], get_font(True, 16), WHITE)

    center_ttf(d, (12, 56, 219, 138), cfg["temp"], get_font(True, 46), RED if open_d else BLACK)
    d.rounded_rectangle([16, 144, 215, 182], radius=6, fill=RED if open_d else YELLOW)
    center_ttf(d, (16, 144, 215, 182), cfg["door_info"], get_font(True, 15), WHITE if open_d else BLACK)

    d.line([6, 194, 225, 194], fill=BLACK, width=2)
    left_px(d, 16, 202, 218, "24H TEMP", BLACK, scale=2)
    draw_area_curve(im, d, (16, 226, 215, 356), cfg["series"], BAYER_CREAM, BLACK)
    d.line([16, 357, 215, 357], fill=BLACK, width=2)

    d.line([6, 368, 225, 368], fill=BLACK, width=2)
    d.line([116, 368, 116, 434], fill=BLACK, width=2)
    left_px(d, 16, 374, 390, "DRAW", BLACK, scale=2)
    left_ttf(d, 16, 394, 430, cfg["watts"], get_font(True, 20), BLACK)
    left_px(d, 126, 374, 390, "COMP", BLACK, scale=2)
    left_ttf(d, 126, 394, 430, cfg["comp"], get_font(True, 20), BLACK)

    d.rectangle([6, 434, 225, 473], fill=BLACK)
    draw_icon(d, 14, 444, "nfc", YELLOW, scale=2)
    left_ttf(d, 42, 436, 472, cfg["nfc"], get_font(True, 15), WHITE)
    return im


SCENES = {
    "01_showcase": ("land", make_01_showcase),
    "02_home_weather": ("land", make_02_home_weather),
    "03_printer": ("land", make_03_printer),
    "04_transit": ("land", make_04_transit),
    "05_energy": ("land", make_05_energy),
    "06_media": ("land", make_06_media),
    "07_portrait": ("port", make_07_portrait),
    "08_homelab": ("land", make_08_homelab),
    "09_office": ("land", make_09_office),
    "10_guest_wifi": ("land", make_10_guest_wifi),
    "11_freezer": ("port", make_11_freezer),
}


def rgb_to_bwry(im: Image.Image) -> list[int]:
    out = []
    for p in im.getdata():
        c = COLOR_MAP.get(p)
        if c is not None:
            out.append(c)
        else:
            r, g, b = p
            best = min(
                range(4),
                key=lambda k: (r - PALETTE[k][0]) ** 2 + (g - PALETTE[k][1]) ** 2 + (b - PALETTE[k][2]) ** 2,
            )
            out.append(best)
    return out


def pack_scanlines(px_list: list[int], rot: int) -> bytes:
    """Pack 480x232 or 232x480 BWRY indices into 480 scanlines x 58 bytes (MSB-first 2bpp)."""
    out = bytearray(RAW_BYTES)
    for scan_y in range(LONG_SIDE):
        base = scan_y * STRIDE
        for px in range(SHORT_SIDE):
            if rot == 1:
                c = px_list[scan_y * SHORT_SIDE + px]
            elif rot == 3:
                c = px_list[(LONG_SIDE - 1 - scan_y) * SHORT_SIDE + (SHORT_SIDE - 1 - px)]
            elif rot == 2:
                c = px_list[px * LONG_SIDE + (LONG_SIDE - 1 - scan_y)]
            else:
                c = px_list[(SHORT_SIDE - 1 - px) * LONG_SIDE + scan_y]
            out[base + (px >> 2)] |= (c & 3) << (6 - 2 * (px & 3))
    return bytes(out)


def xor_lines(raw: bytes) -> bytes:
    out = bytearray(RAW_BYTES)
    prev = bytearray(STRIDE)
    for y in range(LONG_SIDE):
        b = y * STRIDE
        for i in range(STRIDE):
            v = raw[b + i]
            out[b + i] = v ^ prev[i]
            prev[i] = v
    return bytes(out)


def lz_compress(src: bytes) -> bytes:
    n = len(src)
    head = [-1] * 4096
    out = bytearray()
    anchor = pos = 0

    def push_len(v: int):
        while v >= 255:
            out.append(255)
            v -= 255
        out.append(v)

    while pos + 4 <= n:
        h = ((int.from_bytes(src[pos:pos + 4], "little") * 2654435761) >> 20) & 0xFFF
        m = head[h]
        head[h] = pos
        if m >= 0 and 1 <= pos - m <= 2048 and src[m:m + 4] == src[pos:pos + 4]:
            ml = 4
            while pos + ml < n and src[m + ml] == src[pos + ml]:
                ml += 1
            lit = pos - anchor
            ml_c = ml - 4
            out.append(((15 if lit >= 15 else lit) << 4) | (15 if ml_c >= 15 else ml_c))
            if lit >= 15:
                push_len(lit - 15)
            out.extend(src[anchor:pos])
            off = pos - m
            out.extend((off & 0xFF, (off >> 8) & 0xFF))
            if ml_c >= 15:
                push_len(ml_c - 15)
            for i in range(pos + 1, min(pos + ml, n - 3)):
                hi = ((int.from_bytes(src[i:i + 4], "little") * 2654435761) >> 20) & 0xFFF
                head[hi] = i
            pos += ml
            anchor = pos
            continue
        pos += 1

    rem = n - anchor
    if rem > 0:
        out.append((15 if rem >= 15 else rem) << 4)
        if rem >= 15:
            push_len(rem - 15)
        out.extend(src[anchor:n])
    return bytes(out)


def lz_decompress(src: bytes) -> bytes:
    """Reference decoder matching ZBee format 2 for self-verification."""
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        tok = src[i]
        i += 1
        lit = tok >> 4
        if lit == 15:
            while i < n:
                ext = src[i]
                i += 1
                lit += ext
                if ext != 255:
                    break
        out.extend(src[i:i + lit])
        i += lit
        if i >= n:
            break
        off = src[i] | (src[i + 1] << 8)
        i += 2
        ml = (tok & 15) + 4
        if (tok & 15) == 15:
            while i < n:
                ext = src[i]
                i += 1
                ml += ext
                if ext != 255:
                    break
        start = len(out) - off
        for k in range(ml):
            out.append(out[start + k])
    return bytes(out)


def export_scene(out_dir: Path, name: str, im: Image.Image, rot: int):
    stem = f"zbee350_polaris350eq_{name}"
    im.save(out_dir / f"{stem}.png")
    im.resize((im.width * 3, im.height * 3), Image.NEAREST).save(out_dir / f"{stem}_3x.png")

    xored = xor_lines(pack_scanlines(rgb_to_bwry(im), rot))
    comp = lz_compress(xored)
    if lz_decompress(comp) != xored:
        raise RuntimeError(f"{stem}: LZ round-trip verification failed")
    print(f"{stem:40s} ({im.width}x{im.height}, rot={rot * 90:3d}deg): {len(comp):5d} / {MAX_PAYLOAD} B ({len(comp) * 100.0 / MAX_PAYLOAD:.1f}%)")
    if len(comp) > MAX_PAYLOAD:
        raise RuntimeError(f"{stem} exceeds {MAX_PAYLOAD} B payload limit ({len(comp)} B)")

    crc = zlib.crc32(comp) & 0xFFFFFFFF
    zb_blob = b"ZB" + bytes([2]) + struct.pack("<I", crc) + comp
    payload = {"custom_image": base64.b64encode(zb_blob).decode("ascii")}
    (out_dir / f"{stem}.json").write_text(json.dumps(payload), encoding="utf-8")


def save_contact_sheet(out_dir: Path, rendered: list[tuple[str, Image.Image]]):
    cell_w, cell_h, cols = 520, 520, 3
    rows = (len(rendered) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (24, 24, 28))
    sd = ImageDraw.Draw(sheet)
    sd.fontmode = "1"
    f_lbl = get_font(True, 13)
    for idx, (name, im) in enumerate(rendered):
        r, c = divmod(idx, cols)
        ox, oy = c * cell_w, r * cell_h
        sd.text((ox + 16, oy + 10), f"zbee350_{name} ({im.width}x{im.height})", font=f_lbl, fill=YELLOW)
        sheet.paste(im, (ox + (cell_w - im.width) // 2, oy + 32 + (cell_h - 42 - im.height) // 2))
    sheet.save(out_dir / "zbee350_polaris350eq_00_contact_sheet.png")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scene", choices=("all", *SCENES.keys()), default="all")
    ap.add_argument("--data", type=Path, help="Optional JSON file overriding scene values")
    ap.add_argument("--dump-schema", action="store_true", help="Print default JSON schema and exit")
    ap.add_argument("--out", type=Path, default=Path("expo_pol350"))
    ap.add_argument("--flip", action="store_true", help="Rotate 180 deg (rot 2 for landscape, rot 3 for portrait)")
    ap.add_argument("--land-rot", type=int, choices=(0, 1, 2, 3), help="Override landscape scanline rotation")
    ap.add_argument("--port-rot", type=int, choices=(0, 1, 2, 3), help="Override portrait scanline rotation")
    args = ap.parse_args()

    if args.dump_schema:
        print(json.dumps(DEFAULT_DATA, indent=2, ensure_ascii=False))
        return

    cfg_all = copy.deepcopy(DEFAULT_DATA)
    if args.data:
        overrides = json.loads(args.data.read_text(encoding="utf-8"))
        for k, v in overrides.items():
            if k in cfg_all and isinstance(v, dict):
                cfg_all[k].update(v)

    args.out.mkdir(parents=True, exist_ok=True)
    land_rot = args.land_rot if args.land_rot is not None else (2 if args.flip else 0)
    port_rot = args.port_rot if args.port_rot is not None else (3 if args.flip else 1)
    targets = list(SCENES.keys()) if args.scene == "all" else [args.scene]

    rendered = []
    for name in targets:
        orient, builder = SCENES[name]
        im = builder(cfg_all[name])
        rot = port_rot if orient == "port" else land_rot
        export_scene(args.out, name, im, rot)
        rendered.append((name, im))

    if len(rendered) > 1:
        save_contact_sheet(args.out, rendered)


if __name__ == "__main__":
    main()