# ZBee350: Zigbee 3.0 Firmware for 3.50" Hanshow Polaris Pro 350EQ-HN E-Ink Price Tags

[![GitHub release](https://img.shields.io/github/v/release/steanlab/ZBee350?style=flat-square)](https://github.com/steanlab/ZBee350/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square)](LICENSE)
[![Zigbee 3.0](https://img.shields.io/badge/Zigbee-3.0-red.svg?style=flat-square&logo=zigbee)](https://csa-iot.org/)
[![Zigbee2MQTT](https://img.shields.io/badge/Zigbee2MQTT-26.146.0%2B_built--in-brightgreen?style=flat-square)](https://github.com/Koenkk/zigbee-herdsman-converters/pull/14238)
[![Home Assistant ZHA](https://img.shields.io/badge/Home%20Assistant-ZHA-41BDF5.svg?style=flat-square&logo=home-assistant)](zha/quirk_zbee350.py)
[![Tag](https://img.shields.io/badge/Tag-Hanshow%203.50%22%20480x232%20BWRY-orange.svg?style=flat-square)](#key-capabilities)
[![SoC](https://img.shields.io/badge/SoC-Telink%20TLSR8258%20%2F%20TLSR8359-purple.svg?style=flat-square)](docs/HARDWARE.md)

Standalone Zigbee 3.0 custom firmware for surplus **Hanshow Polaris Pro 350EQ-HN** electronic shelf labels (3.50-inch four-color Black/White/Yellow/Red panel, `480x232`, PCB `HSEL40_03_50M_46`, FPC `HS-E3.5LE-V4.0`, `CR2450-2P3.0V-1200mAh` battery pack, Telink `TLSR8258` / `TLSR8359` SoC on Hanshow `HS9118` module).

> **Project pages:** [Hackaday.io](https://hackaday.io/project/207886-zbee350-zbee420-35-bwry-42-zigbee-esls) | [HA Community](https://community.home-assistant.io/t/zbee-open-source-zigbee-3-0-firmware-for-15-hanshow-e-ink-price-tags-1-54-to-4-37-native-z2m-merged-zha-blueprints/1040825) | [Reddit](https://www.reddit.com/r/homeassistant/comments/1yqxkcw/a_comment_here_convinced_me_to_finish_the_42/) | [Releases & OTA](https://github.com/steanlab/ZBee350/releases) | [Flashing Guide](docs/FLASHING.md) | [Hardware Reference](docs/HARDWARE.md)

<img src="docs/images/zbee350_demo.jpg" alt="Hanshow Polaris 3.5&quot; tag running ZBee350 Zigbee 3.0 firmware" width="100%">

## Why ZBee350 Exists

The Polaris Pro 350EQ-HN packs a wide `480x232` four-color BWRY canvas, `1200 mAh` of parallel coin-cell capacity, an RGB LED, and NFC wakeup hardware into a compact shelf-bar form factor. Unlike smaller tags that rely solely on an internal OTP waveform table, provisioned 350EQ-HN tags store their `12 KiB` external waveform LUT, serial records, and RF crystal trim in protected upper regions of the `1 MiB` SPI flash (`0x0F8000..0x0FFFFF`).

ZBee350 turns these tags into native Zigbee 3.0 Sleepy End Devices that pair directly with Zigbee2MQTT or Home Assistant ZHA while keeping all factory upper-flash regions strictly read-only.

## ZBee Firmware Family

| Repository | Size | Resolution & Colors | SoC | Supported Tag Models | Protocol Engine |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **[ZBee154](https://github.com/steanlab/ZBee154)** | 1.54" / 1.60" | `200×200` (BWRY / BWR) | `TLSR8359` | Nebular 154Q-N / Plus / Pro, Nebular 154R-N, Stellar Pro-154R-N, Polaris 160SQ-NP | `0xFC00` v1 (5 layouts, 24 icons) |
| **[ZBee213](https://github.com/steanlab/ZBee213)** | 2.13" / 2.30" | `250×122` BWR/BWRY, `212×104` BW | `TLSR8359` | Stellar Pro-213R-N, Stellar-M3N@ (`JD79656`/`SSD1680`/`UC`), Stellar-MN@, Stellar-MFN@, Polaris Pro 230SQ-N | `0xFC00` v2 (7 layouts, `dashboard`, LZ4 + `ZBS1`, 32 icons) |
| **[ZBee350](https://github.com/steanlab/ZBee350)** *(this repo)* | 3.50" | `480×232` (BWRY) | `TLSR8258` / `TLSR8359` | Polaris Pro 350EQ-HN (`HSEL40_03_50M_46`) | `0xFC00` v2 (7 layouts, `dashboard`, 20 KiB LZ4 + `ZBS1`, 32 icons) |
| **[ZBee420](https://github.com/steanlab/ZBee420)** | 4.20" | `400×300` (BWR / BWRY) | `TLSR825x` / `TLSR8359` | Stellar-XL-3N@ E31PA *(reed switch)*, Stellar Pro 420R-N D5LW, Polaris Pro 420 QN (`HSEL3_04_20M_32`) | `0xFC00` v2 (7 layouts, `dashboard`, 16 KiB LZ4 + `ZBS1`, 32 icons) |
| **[ZBee437](https://github.com/steanlab/ZBee437)** | 4.37" | `480×176` (BWRY) | `TLSR8258` | Nebular Pro 437Q-N (`HSEL4Q_04_37M_32`) | `0xFC00` v2 (7 layouts, `dashboard`, 12 KiB LZ4 + `ZBS1`, 32 icons) |

Hardware warning: Flash layouts, upper-flash waveform addresses, and unlock sequences differ between tag families. Always use the binary and flasher from the repository matching your exact hardware model.

## Key Capabilities

* **480x232 Four-Color BWRY Streaming Engine:** Zero-framebuffer scanline renderer driving Black, White, Yellow, and Red via two-pass external LUT refresh (`480x232` landscape or `232x480` portrait).
* **Custom Cluster `0xFC00` (7 Built-In Layouts + `ZBS1` Sparklines):** Supports `classic`, `sensor`, `alert`, `qr` (`<= 106` bytes), `chart` (up to 44 bars), `dashboard` (adaptive 1–4 `key|value` tiles with inline `[icon]` tags), and `custom` (`20 KiB` flash slot at `0x2E000..0x32FFF` holding up to `20,224` B LZ4/XOR bitmaps or compact ~220–300 B `ZBS1` 1–4 sensor 24h sparkline scenes with auto-`custom` switching, all 4 rotations, and hash deduplication).
* **Runtime Orientation & Multi-Size Fonts:** `0° / 90° / 180° / 270°` rotation persisted in NV, 32 native `32x32` icons (scaled `2x` in hero layouts), and packed UTF-8 fonts (`14` px regular, `19` px bold, `34` px / `44` px hero glyphs) covering Latin Extended, Polish, Lithuanian, German, French, and Cyrillic.
* **NFC Tap (`FM11NT083V`) & RGB LED:** Volatile IRQ wakeup pulses the green LED, opens a `30 s` fast-poll window, sends Zigbee `CheckIn`, and emits a Zigbee `On/Off` `toggle` event; `notify_led` supports `red`, `green`, `blue`, and `yellow` alerts.
* **1 MiB Flash Safety & Zigbee OTA:** Dual-verified `1024 KiB` backup (`tools/nebular_debug_350.py`), strict `< 0x78000` write ceiling protecting `0x0F8000..0x0FFFFF` factory waveform/serials/XTAL trim, `2550 mV` EPD brownout guard, and wireless Zigbee OTA (`IMAGE_TYPE = 0x8350`).

> **Unprovisioned Hardware Note:** Store-provisioned `HS-E3.5LE-V4.0` panels carry a valid CRC-16 external waveform at `0x0F8000..0x0FAFFF`. Unprovisioned units with blank `0x0F8000` lack an internal 4-color OTP LUT and report `waveform_bad` unless provisioned with a valid waveform block (see [`docs/FLASHING.md`](docs/FLASHING.md) and [`docs/HARDWARE.md`](docs/HARDWARE.md)).

## Quick Start & Flashing

Read [`docs/FLASHING.md`](docs/FLASHING.md) before wiring. `350EQ-HN` has a monolithic ABS enclosure with no rear pad access (front teardown required to reach `TP31` pads `GND`, `VCC`, `SWS`, and `RST`). Remove **both `CR2450` cells**, power strictly at `3.3 V` from an RP2040-Zero or Pico bridge (`v1.6`), and never touch the FPC high-voltage test pads.

Capture and archive the mandatory dual-verified `1 MiB` factory backup (`before-1.bin`):

    python3 -m pip install pyserial pyusb libusb-package
    python3 tools/nebular_debug_350.py --list-ports
    python3 tools/nebular_debug_350.py --custom-firmware ZBee350.bin --seconds 5

Download the latest `ZBee350-*.bin` from [Releases](https://github.com/steanlab/ZBee350/releases) and flash:

    python3 tools/nebular_debug_350.py --apply --custom-firmware ZBee350-v1.0.0.bin --seconds 15

Disconnect `SWS` and `NRST` (`PA7` is shared with the blue LED), reinstall both `CR2450` cells, and pair with your Zigbee coordinator. On upgrades over wire, add `--no-wipe-nv` to keep Zigbee pairing intact.

## Home Assistant & Zigbee2MQTT Setup

### Zigbee2MQTT (Recommended)

> **Native support merged ([#14238](https://github.com/Koenkk/zigbee-herdsman-converters/pull/14238)):** `ZBee350` is built into `zigbee-herdsman-converters >= 26.146.0` (live on Z2M `dev` and arriving in the next stable Z2M release). If your Z2M version already includes it, skip copying `zbee350.mjs` and `enable_external_js` (you only need the `ota:` section if you want OTA override).

On older Zigbee2MQTT releases, copy [`z2m/zbee350.mjs`](z2m/zbee350.mjs) into your Zigbee2MQTT `external_converters/` directory, then enable external converters and the OTA index in `configuration.yaml`:

    advanced:
      enable_external_js: true

    ota:
      zigbee_ota_override_index_location: https://raw.githubusercontent.com/steanlab/ZBee350/main/docs/ota/index.json

Restart Zigbee2MQTT, pair the tag, and publish updates to `zigbee2mqtt/<friendly_name>/set`:

    {
      "layout": "dashboard",
      "rotation": "0",
      "line1": "[thermometer] Living|23.4°C",
      "line2": "[humidity] RH|46%",
      "line3": "[energy] Solar|3.8kW",
      "line4": "[home] Armed|OK",
      "accent": "yellow",
      "notify_led": "green"
    }

### Custom 4-Color BWRY Images & `ZBS1` 24h Sparklines (`tools/`)

Generate 11 showcase BWRY cards (`480x232` & `232x480`), convert any PNG/JPG, or send a compact ~250 B `ZBS1` 24h sparkline scene to `custom_image`:

    python3 tools/make_expo_zbee350.py
    python3 tools/img_to_zbee350.py --test > card.json
    python3 tools/zbs1_test.py --cards 4 --hours 24 > zbs1.json
    mosquitto_pub -h <BROKER> -t 'zigbee2mqtt/<TAG_NAME>/set' -f zbs1.json

### Home Assistant ZHA & Blueprints

Copy [`zha/quirk_zbee350.py`](zha/quirk_zbee350.py) into your ZHA `custom_zha_quirks` directory and set `zha: custom_quirks_path` in `configuration.yaml`. ZHA supports all built-in text, sensor, alert, QR, chart, and dashboard layouts and attributes; compressed LZ4 `custom_image` streaming requires Zigbee2MQTT (`zbee350.mjs`). Ready-to-use automation blueprints live in [`ha/`](ha/).

## Documentation & Tools

| Path | Contents |
| :--- | :--- |
| [`docs/HARDWARE.md`](docs/HARDWARE.md) | `HSEL40_03_50M_46` pinouts, `JD7966x` register sequence, `0x0F8000` external LUT structure, `1 MiB` flash protection |
| [`docs/FLASHING.md`](docs/FLASHING.md) | RP2040 bridge wiring, dual backup verification, waveform CRC check, `< 0x78000` safety map, OTA |
| [`tools/nebular_debug_350.py`](tools/nebular_debug_350.py) | RP2040 CLI flasher with dual backup check, `0x2C`/`0x382C` lock handling, and `< 0x78000` write guard |
| [`tools/diag_350.py`](tools/diag_350.py) | Non-destructive SWire GPIO line-short check (`areg 0xBD`) and `mode 1` SPI probe (`0x70`, `0x71`, `0x40`) |
| [`tools/restore_wf_350.py`](tools/restore_wf_350.py) | Donor `12 KiB` external LUT (`0x0F8000..0x0FAFFF`) transplant utility with windowed SPI firewall |
| [`tools/make_expo_zbee350.py`](tools/make_expo_zbee350.py) | Generates 11 `480x232` / `232x480` 4-color BWRY showcase cards (`.png` + Z2M `.json`) |
| [`tools/img_to_zbee350.py`](tools/img_to_zbee350.py) | Converts PNG/JPG images (or test card) to compressed `custom_image` Z2M JSON |
| [`tools/zbs1_test.py`](tools/zbs1_test.py) | Generates or publishes compact `ZBS1` 1–4 sensor 24h sparkline `custom_image` payloads |
| [`z2m/zbee350.mjs`](z2m/zbee350.mjs) | Zigbee2MQTT external converter for older Z2M builds (`26.146.0+` includes native built-in support) |
| [`zha/quirk_zbee350.py`](zha/quirk_zbee350.py) | Home Assistant ZHA quirk |
| [`ha/`](ha/) | Home Assistant blueprints (`sparklines`, `dashboard`, `sensor`, `alert`, `nfc_tap`) |

## License & Credits

Built on [ZigbeeTLc](https://github.com/pvvx/ZigbeeTLc) and the Telink Zigbee SDK (see [`NOTICE.md`](NOTICE.md) for upstream attributions). Integration files, tools, converters, quirks, blueprints, and documentation are released under the [MIT License](LICENSE).
