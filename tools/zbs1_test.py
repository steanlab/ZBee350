#!/usr/bin/env python3
"""Generates and optionally sends a compact ZBS1 24h sparkline payload via Zigbee2MQTT."""
import argparse
import base64
import json
import math
import subprocess

ALPHA = "0123456789ABCDEFGHIJKLMNOPQRSTUV"

PRESET_CARDS = [
    (1,  "Room",    "°C",  1, 19.0, 24.5, 22.8, True),
    (2,  "Bath",    "%",   0, 42.0, 68.0, 54.0, False),
    (32, "Power",   "kW",  1, 0.2,  3.4,  1.4,  False),
    (29, "CO2",     "ppm", 0, 420,  1120, 640,  False),
]


def encode_spark(vals, vmin, vmax):
    span = vmax - vmin
    out = []
    for v in vals:
        if v is None:
            out.append(".")
        elif span <= 0:
            out.append("G")
        else:
            idx = max(0, min(31, round(((v - vmin) / span) * 31)))
            out.append(ALPHA[idx])
    return "".join(out)


def build_zbs1(cards=4, hours=24, z2m_compat=False):
    lines = [f"ZBS1,{cards},{hours}"]
    for c_idx in range(cards):
        ic, title, unit, dec, lo, hi, cur, has_gap = PRESET_CARDS[c_idx]
        vals = []
        for h in range(hours):
            if has_gap and h == hours - 2:
                vals.append(None)
                continue
            phase = (h / max(1, hours - 1)) * 2.0 * math.pi + c_idx * 0.9
            v = lo + (hi - lo) * (0.5 + 0.45 * math.sin(phase))
            vals.append(v)
        vals[-1] = cur
        fmt = f"{{:.{dec}f}}"
        spark = encode_spark(vals, lo, hi)
        lines.append(f"{ic}|{title}|{fmt.format(cur)}{unit}|{fmt.format(lo)}|{fmt.format(hi)}|{spark}")
    text = ("\n" if z2m_compat else "") + "\n".join(lines)
    if len(text.encode("utf-8")) > 512:
        raise ValueError(f"ZBS1 payload exceeds 512 B ({len(text.encode('utf-8'))} B)")
    return text


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cards", type=int, choices=(1, 2, 3, 4), default=4)
    ap.add_argument("--hours", type=int, default=24)
    ap.add_argument("--rot", choices=("0", "90", "180", "270"), default="0")
    ap.add_argument("--accent", choices=("normal", "yellow", "red"), default="normal")
    ap.add_argument("--invert", action="store_true")
    ap.add_argument("--z2m-compat", action="store_true", help="Prepend leading newline for unpatched Z2M 26.146/26.147")
    ap.add_argument("--raw", action="store_true", help="Print raw ZBS1 UTF-8 text before JSON")
    ap.add_argument("--mqtt-host", help="Optional Mosquitto host to publish directly")
    ap.add_argument("--topic", help="MQTT topic, e.g. zigbee2mqtt/ZBee350/set")
    args = ap.parse_args()

    if not 1 <= args.hours <= 48:
        ap.error("--hours must be 1..48")

    zbs1 = build_zbs1(cards=args.cards, hours=args.hours, z2m_compat=args.z2m_compat)
    raw_bytes = zbs1.encode("utf-8")
    payload = {
        "custom_image": base64.b64encode(raw_bytes).decode("ascii"),
        "rotation": args.rot,
        "accent": args.accent,
        "invert": args.invert,
    }
    js = json.dumps(payload, ensure_ascii=False)

    if args.raw:
        print(zbs1)
        print("---")
    print(f"# ZBS1 raw={len(raw_bytes)} B, base64={len(payload['custom_image'])} B")
    print(js)

    if args.mqtt_host and args.topic:
        subprocess.run(["mosquitto_pub", "-h", args.mqtt_host, "-t", args.topic, "-m", js], check=True)


if __name__ == "__main__":
    main()
