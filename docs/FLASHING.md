# Flashing, Backup, and Recovery Guide (ZBee350 / Polaris Pro 350EQ-HN)

## Hardware Overview and Power

The Hanshow Polaris Pro 350EQ-HN (`HSEL4Q_03_50M_46`, `FPC HS-E3.5LE-V4.0`) uses a Telink TLSR8258 / TLSR8359 SoC (`chip_id 02 62 55`), `1 MiB` internal SPI flash (verified live with JEDEC `eb6014`, Status Register `0x2C`), and is powered by **`CR2450-2P3.0V-1200mAh`** (two parallel CR2450 `3.0 V` lithium coin cells).

## Python CLI vs. Browser Tools

Wired flashing (sector erase and page programming) is supported exclusively through `tools/nebular_debug_350.py`. Browser WebSerial timing is sensitive to USB-CDC latency and host scheduling jitter, so attempting wired writes from browser tools is unsupported. After initial wired installation via `tools/nebular_debug_350.py`, subsequent firmware updates deploy wirelessly over Zigbee OTA (`.zigbee`, `IMAGE_TYPE = 0x8350`, `MANUFACTURER_CODE = 0x1141`).

## Hardware and Software Prerequisites

The programmer requires an RP2040-Zero or Raspberry Pi Pico running bridge firmware v1.6 (`CAFE:4012`). On the host machine (Linux, macOS, or Windows with Python 3.10+), install the required USB and serial libraries:

    python3 -m pip install pyserial pyusb libusb-package

`tools/nebular_debug_350.py` uses helper modules from `gerard780/hanshow-rp2040-programmer` pinned to commit `6a044d631763308db7dfca55a9e2ec87ba63513b` (`tools/speed/benchmark_readback.py`, `tools/speed/flash_backend.py`, `tools/speed/write_validation.py`, and `vendor/TLSR825xComFlasher.py`). It automatically uses a local checkout matching that commit (or `--programmer-dir`), or fetches the pinned commit via `git`/HTTPS into `nebular-debug-cache/`. Because upstream `flash_backend.py` hardcodes a `524,288`-byte (`512 KiB`) limit in `Flash.read_sector()`, `tools/nebular_debug_350.py` transparently extends sector reads up to `1 MiB` (`0x100000`) with automatic per-sector retries on transient SWire glitches.

The RP2040 bridge exposes two USB CDC interfaces (`if00` for SWS and `if02` for Tag UART). Both CDC ports must enumerate even when `TX` and `RX` pads are not wired, and USB control transfers are sent via `pyusb`. On Linux, run with `sudo` or add a `udev` rule (`ATTRS{idVendor}=="cafe", ATTRS{idProduct}=="4012", MODE="0666"`) so non-root users can open the bridge without access errors.

When re-flashing an existing `ZBee350` installation over wire while keeping Zigbee network pairing and saved display state intact, append `--no-wipe-nv` to skip erasing `0x2E000..0x41FFF` and `0x6E000..0x77FFF` (only the first OTA sector `0x40000..0x40FFF` is cleared to prevent stale OTA header conflicts).

## Mandatory Safety Rules and Wiring

Disconnect or remove **both primary `3.0 V` CR2450 battery cells** before attaching any programmer leads. Primary lithium cells must never receive external `3.3 V` back-feeding. Power the tag exclusively from the RP2040 `3V3` pin and never from `5 V`. The `350EQ-HN` uses a monolithic ABS housing with no rear access (`TP35 -` and `TP36 +` battery pads are the only contacts on the rear side). To reach the `TP31` header (`GND`, `VCC`, `SWS`, `RX`, `TX`, `RST`) on the display-facing side of the PCB, carefully slice the polyurethane adhesive under one edge of the polycarbonate front lens with a thin utility blade, then cut the glue film around the perimeter of the inner e-ink cradle latches (2 per long side) without touching the fragile glass before lifting the cradle. Connect only to the 4 marked `TP31` pads (`GND`, `VCC`, `SWS`, `RST`, leaving `RX` and `TX` unconnected) and never touch the FPC-side high-voltage test pads (`VGH`, `VGL`, `VSH1`, `SH2`, `VSL`, `VCOM`).

| RP2040-Zero Pin | Wiring | 350EQ-HN (`HSEL4Q_03_50M_46`) Pad (MCU Side) |
|---|---|---|
| `GP0` | Through `1 kOhm` resistor | `SWS` |
| `GP1` | Direct wire | `SWS` (tag side of resistor) |
| `GP2` | Direct wire | `NRST` |
| `3V3` | Direct wire (never `5 V`) | `VCC` (both CR2450 cells removed) |
| `GND` | Direct wire | `GND` |

## What `tools/nebular_debug_350.py` Enforces

The tool verifies chip ID (`02 62 55`), detects the SPI flash JEDEC ID (`856014`, `c86014`, `eb6014`, `681014` for `1 MiB` tags or `856013`, `c86013`, `eb6013`, `681013` for `512 KiB` variants), and validates the 16-byte flash UID. It captures two independent full snapshots (`before-1.bin` and `before-2.bin`) and aborts if they differ by a single byte.

Before writing, it verifies the factory record at `0x0FE000` (`1 MiB`) or `0x07E000` (`512 KiB`) for `0x12..0x17 == e800e0015e01` (`232 x 480`, `3.50"`) and model code `0x2B` at `+0x2F`. It patches `flash_backend.Flash.spi` in memory to raise `PermissionError` on chip erase (`0x60`, `0xC7`), security register program/erase (`0x42`, `0x44`), and any write or erase targeting `>= 0x78000`, protecting both `512 KiB` and `1 MiB` upper factory regions.

It validates the Telink `KNLT` header and length field, requires the `ZBee350` string unless `--allow-non-zbee` is passed, rejects images above `188,416` bytes (`0x2E000`), wipes stale custom-image and NV regions (`0x2E000..0x41FFF` and `0x6E000..0x77FFF`) unless `--no-wipe-nv` is given, clears and restores `0x2C`/`0x382C` protection cleanly, and verifies the entire flash into `after.bin` (`upper_flash_equal: true`) with automatic rollback on failure.

## Measured Timing (1 MiB `eb6014` Tag, Bridge v1.6)

| Phase | Transport | Measured Duration |
|---|---|---|
| Single `1 MiB` backup snapshot (`before-1.bin` or `before-2.bin`) | `2,000,000` baud SWS (`~15.3 KiB/s`) | **~67 s** |
| Backup-only run (`before-1` + `before-2`, no writes) | `2,000,000` baud SWS | **~2 min 15 s** |
| Conservative sector write & verify (`73` sectors) | `921,600` baud SWS, `64 B` chunks | **~6 min 11 s** (~7.1 s/app sector, ~1.7 s/erased sector) |
| Full post-flash verification (`after.bin`, `1 MiB`) | `921,600` baud SWS (`~7.8 KiB/s`) | **~2 min 12 s** |
| **Total `--apply` session** (excl. `--seconds` UART monitor) | Conservative mode | **~10.5–11 min** |

## Step-by-Step Usage

### Step 1: Read-Only Factory Backup

Capture and archive a full factory backup before your first flash.

    python3 tools/nebular_debug_350.py --list-ports
    python3 tools/nebular_debug_350.py --custom-firmware ZBee350.bin --seconds 5

**Activation tip:** TLSR8258 stock firmware enters deep sleep rapidly. If the script stalls at `Activate (3000 ms)...`, briefly tap `NRST` to `GND` (or cycle `3V3` power on the tag) right as `Activate (3000 ms)...` appears.

Keep the resulting `zbee350-debug-<timestamp>/before-1.bin` in permanent storage. Unprovisioned `HS-E3.5LE-V4.0` units lack a factory internal OTP LUT and require a populated external waveform at `0x0F8000..0x0FAFFF` (otherwise `ZBee350` reports `waveform_bad`, which can be restored from a donor backup using `tools/restore_wf_350.py`). You can check whether your tag carries a valid waveform CRC-16 offline with Python:

    python3 - <<'EOF'
    import struct
    from pathlib import Path
    data = Path("before-1.bin").read_bytes()
    off = 0x0F8000 if len(data) >= 0x100000 else 0x078000
    wf = data[off:off + 0x3000]
    stored = struct.unpack_from("<H", wf, 0)[0]
    crc = 0x1D0F
    for b in wf[2:]:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if (crc & 0x8000) else (crc << 1) & 0xFFFF
    print(f"off=0x{off:06X} stored=0x{stored:04X} calc=0x{crc:04X} ok={stored == crc}")
    EOF

### Step 2: Flashing `ZBee350.bin`

    python3 tools/nebular_debug_350.py --apply --custom-firmware ZBee350.bin --seconds 15

Allow ~11 minutes for the full dual-backup, conservative write, and `1 MiB` post-flash verification cycle. A successful session logs `whole_flash_verified` (`upper_flash_equal: true`), `protection_restored`, and `cpu_reset_verified`.

### Step 3: Standalone Verification

Disconnect `SWS` and `NRST` from the tag after flashing finishes because `PA7` is shared between `SWS` and the blue LED. Reinstall the two fresh `3.0 V` CR2450 cells (or apply a clean bench `3.3 V` supply). Within 1 second the green LED (`PD3`) pulses twice, and the display renders the `ZBee350 / Waiting...` boot splash showing the build version and `ID 8350`.

## Restoring Stock Firmware

To restore stock firmware from a saved `before-1.bin` backup (`bootloader + app` at `0x00000..0x3FFFF`), note that stock dual-image dumps span `0x00000..0x3FFFF` (`256 KiB`) and require writing up to `0x40000` with an external programmer script if full stock recovery is ever needed. Keep `before-1.bin` archived for complete recovery.
