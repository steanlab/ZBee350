# Hardware Reference & Reverse-Engineering Specification (Hanshow Polaris Pro 350EQ-HN)

This document consolidates every verified hardware, flash-layout, register, GPIO, ADC, UART, RF-trim, NFC, power, and waveform parameter established through static analysis of stock dumps (`V20241202`) and live hardware bring-up across multiple physical **Hanshow Polaris Pro 350EQ-HN** (`ZBee350`) units.

---

## 1. Device Identification & Observed Physical Markings

| Subsystem | Observed Marking / Value | Notes |
|---|---|---|
| Commercial Model | **Hanshow Polaris Pro 350EQ-HN** | 3.50-inch four-color (Black / White / Yellow / Red) ESL |
| RF Module | **Hanshow HS9118** | Shielded module housing SoC, 24 MHz crystal, RF matching, and PCB antenna |
| SoC / Core | **Telink TLSR8258 / TLSR8359** (TC32) | Live `SWS` Chip ID `02 62 55` (registers `0x7D..0x7F`) |
| Main PCB Silkscreen | **`HSEL4Q_03_50M_46`** | Verified across inspected retail units |
| Battery Holder | **`CR2450-2P3.0V-1200mAh`** | Two CR2450 lithium primary cells in parallel (`2P`, `3.0 V` nominal, `1200 mAh`) |
| Display FPC Marking | **`HS-E3.5LE-V4.0`** | Permanently bonded (ACF/hot-bar) to main PCB; not a ZIF socket |
| Display Assembly Labels | `AN0350S480-232H06...3-L14`, `NS19-05083-L5`, `3PU150-V01 050754`, `25-03-10 04:52` | `0350` = 3.50", `480-232` = native resolution, `25-03-10` = panel lot date |
| Display Controller IC | **Jadard `JD7966x` BWRY family** (Hanshow model `0x2B`, `drv_id 19`) | Identified via register signature (`0x4D 0x78`, `0xAE 0xAF`, `0xBD 0x80`, `0xB0 0x13`, `0xAD 0x17`, `0xB6 0x0F`, `0xBA 0x2A`) |
| NFC Tag IC | **FM11NT083V** (Fudan Micro, I2C `0xAE`) | Hardware I2C + Chip Select + volatile IRQ wakeup |

### Inspected Physical Units Summary

| Unit | SPI Flash JEDEC / UID | Backup `before-1.bin` SHA-256 | `0x0F8000` Waveform | `0x0FF000` XTAL Trim | Hardware Outcome |
|---|---|---|---|---|---|
| **Unit 0** (cracked corner glass) | `eb6014`, `11200424000606253a00f500ffffffff` | `2987b59b4addec128d108abe8928022ffae67df253c0d83aa36d57c4c2abaf57` | `0xFFFF` (blank) | — | Glass crack shorted `PB6` (`MOSI`), `PB7` (`DC`), and `PA1` (`BUSY`) to `0 V`; MCU/radio fully functional |
| **Unit 1** (provisioned) | `eb6014` (`1 MiB`), `SR = 0x2C` | `83293dd5bc608a1accc53f78bb67e2ac13bdc3f676ca264ebe9648d6ca479df5` | **Valid (`CRC = 0xDA9E`)** | `50 00` (`0x50`) | Immediately booted and rendered `ZBee350 / Waiting...` via external LUT |
| **Unit 2** (unprovisioned) | `eb6014`, `1120042400060625ac001700ffffffff` | `128d72ec9f7b75d4de8f248f42378d60dbede6ba3c681ab819cf4a361cbd031e` | `0xFFFF` (blank) | `44 00` (`0x44`) | Solid maroon under OTP test; rendered cleanly immediately after copying Unit 1's `0x0F8000..0x0FAFFF` |

---

## 2. MCU Architecture & Internal Memory-Mapped Registers

The Telink TLSR8258 (`TC32` 16/32-bit RISC core) runs directly from internal 1 MiB XIP SPI flash with `32 KiB` retention SRAM (`0x840000..0x847FFF`) preserved across deep sleep.

### Key Verified Memory-Mapped Register Addresses (`0x800000` Base)
Observed directly in stock firmware (`0x00000..0x40000`) and verified over live SWire:


| Address | Register / Peripheral | Verified Behavior |
|---|---|---|
| `0x800090..0x80009E` | Hardware UART | Used in `0x304CC`, `0x33E9C..0x33FCC` |
| `0x8000B8..0x8000BA` | Analog Bridge (`addr`, `data`, `ctrl`) | `0x40` = read start, `0x60` = write start, bit `0x80` = busy |
| `areg 0x8A` | 24 MHz XTAL Capacitor Trim | Written from `0x0FF000` (`0x26FA6`), fallback `0x4D` |
| `areg 0xBD` | `PB` Input Enable (`areg_gpio_pb_ie`) | Read `0x20` (`PB5_INPUT_ENABLE = 1`) at runtime |
| `areg 0xC0` | `PC` Input Enable (`areg_gpio_pc_ie`) | Read `0x10` (`PC4_INPUT_ENABLE = 1` for `NFC_IRQ`) at runtime |
| `areg 0xF2`, `0xF9`, `0xFC` | SAR ADC Analog Control / Vref | Configured in `0x32BE0..0x32CA0` |
| `0x800580..0x800586` | Port `PA` (`IN`, `IE`, `OEN`, `OUT`, `POL`, `DS`, `FUNC`) | `PA7` kept `AS_SWIRE` (`FUNC = 0x7F`); `OEN` bit `0` = output enabled |
| `0x800588..0x80058E` | Port `PB` (`IN`, `-`, `OEN`, `OUT`, `-`, `-`, `FUNC`) | All pins `AS_GPIO` (`FUNC = 0xFF`) |
| `0x800590..0x800596` | Port `PC` (`IN`, `-`, `OEN`, `OUT`, `-`, `-`, `FUNC`) | Hardware I2C (`PC0`/`PC1`) + `PC4`/`PC6` |
| `0x800598..0x80059E` | Port `PD` (`IN`, `IE`, `OEN`, `OUT`, `-`, `-`, `FUNC`) | All pins `AS_GPIO` (`FUNC = 0xFF`) |
| `0x8005B5..0x8005B7` | GPIO Alternate Function Mux | Used in `0x33B54`, `0x33CB4..0x33CB8` |
| `0x800602` | CPU Halt / Stall Status | `0x05` = CPU halted by SWire |
| `0x800624..0x800630` | System Timer / Tick Registers | Used by delays & ADC polling (`0x30580`) |
| `0x800B08` | ADC DMA / `DFIFO2` Buffer Register | Sampled during `PB3` battery measurement (`0x32D1C`) |

---

## 3. Complete GPIO & Peripheral Pinout (`HSEL4Q_03_50M_46`)

### 3.1. E-Paper Display Bus (Verified in Stock `V20241202` + Live Hardware)
Stock HAL supports three interface modes selected by `[0x843C10]`. Because `(rec[0x2C] >> 7) | ((rec[0x2D] & 3) << 1) = (0x84 >> 7) | ((0x04 & 3) << 1) = 1`, `350EQ-HN` runs in **Mode `1`**:

| Signal | Pin | Telink Code | Direction & Polarity | Idle / Sleep State | Verified Evidence |
|---|---|---|---|---|---|
| `EPD_ENABLE` | **`PB5`** | `0x0120` | Output, **active LOW (`0` = ON)** | Input + `1M` pull-up (`3`) | Stock `0x3A22C` (`OUT=0`), `0x3A294` (`OEN=in, PU=1M`); live Unit 1/2 |
| `EPD_RESET` | **`PD4`** | `0x0310` | Output | Output `0` | Stock `0x3A312`: `1(20ms)->0(20ms)->1(200ms)->0(20ms)->1(20ms)` |
| `EPD_CS` | **`PD2`** | `0x0304` | Output, **active LOW** | Output `0` | Stock `0x3AE40..0x3AF80`; `ZBee350` bit-bang SPI |
| `EPD_DC` | **`PB7`** | `0x0180` | Output (`0`=CMD, `1`=DATA) | Output `0` | Stock `0x3AE40..0x3AF80` |
| `EPD_CLK` | **`PD7`** | `0x0380` | Output | Output `0` | Stock `0x3AE40..0x3AF80` |
| `EPD_MOSI` | **`PB6`** | `0x0140` | Bidirectional half-duplex SPI | Output `0` | Stock `0x3A4AA`, `0x3AD00` (switched to input for `CMD 0x40` read) |
| `EPD_BUSY` | **`PA1`** | `0x0002` | Input, **active LOW (`1` = IDLE, `0` = BUSY)** | Input disabled, floating | Stock `0x3B2A0`; live Unit 1 & Unit 2 (`EPD350_BUSY_ACTIVE_LOW = 1`) |

**Unused Stock Legacy / Multi-IC Pins:** Stock HAL (`0x3A380..0x3B2A0`) references `PB4` (`mode 0` CS), `PB2`/`PA5` (legacy branch), and `PB3` (`0x3A56C`, gated on dual-IC `0x16`). None of these are used by single-IC `350EQ-HN`.

### 3.2. RGB LED & SWire Debug Sharing

| Signal | Pin | Polarity | Notes |
|---|---|---|---|
| `LED_RED` | **`PB4`** | Active LOW (`0` = ON) | Safe GPIO output (`1` = OFF) |
| `LED_GREEN` | **`PD3`** | Active LOW (`0` = ON) | Safe GPIO output (`1` = OFF) |
| `LED_BLUE` / `SWS` | **`PA7`** | Active LOW (`0` = ON) | **Shared with SWire (`SWS`).** Must remain `AS_SWIRE` with `1M` pull-up whenever idle (switched to `AS_GPIO` only while blinking blue). Disconnect programmer `SWS`/`NRST` during standalone battery operation. |

### 3.3. NFC Tag IC (`FM11NT083V`, 7-bit I2C `0x57` / 8-bit `0xAE`)

| Signal | Pin | Configuration | Notes |
|---|---|---|---|
| `NFC_SDA` | **`PC0`** | Hardware I2C (`400 kHz`), `10K` pull-up | `I2C_GPIO_GROUP_C0C1` |
| `NFC_SCL` | **`PC1`** | Hardware I2C (`400 kHz`), `10K` pull-up | — |
| `NFC_CS` | **`PC6`** | Output, active LOW (`10K` pull-up) | Pulled LOW `500 us` before I2C transactions (`nfc_open()`) |
| `NFC_IRQ` | **`PC4`** | Input + wakeup, active LOW (`10K` pull-up) | Armed via volatile registers `0xFFFA=0xE6`, `0xFFFB=0x0F`, `0xFFFC=0x18`, `0xFFFD=0x03`; status read at `0xFFF7..0xFFF9`; cleared via `0xFFF1=0xFF` |

### 3.4. Power Sensing, UART & Remaining Board GPIOs

| Signal / Pin | Assignment | Verified Stock Evidence & Status |
|---|---|---|
| `SHL_ADC_VBAT` (`PB3`) | `B3P` (`GPIO_PB3`, `0x0108`) | **Confirmed in stock firmware** (`0x27038` calls ADC pin init on `0x84<<1 = 0x108`; `0x32CA0..0x32D44` samples `PB3` via SAR ADC `0x800B08`). Pending live Z2M `voltage` check to confirm external divider ratio. |
| `DEBUG_INFO_TX_PIN` (`PB1`) | `GPIO_PB1` (`0x0102`) | **Confirmed in stock firmware** (`0x3041A` configures `0x81<<1 = 0x102` right before writing `0x800090` UART data). Stock SDK also includes general `uart_gpio_set` mux (`0x33AE0..0x33D40`) with `PC2/PC3` / `PD7` options. |
| `PA2`, `PA3`, `PA4` | Optional inputs | Initialized in `0x325E0` (`AS_GPIO`, `input_en=1`, `1M` pull-up) only when `[0x8433EC + 11] == 1`; unused in `ZBee350`. |
| `PD6`, `PB0`, `PA6`, `PD5` | Unused / helper | `PD6` (`0x32660`), `PB0` (`0x21AE0`), and `PA6` (`0x32D46`, separate helper after `adc_sample_vbat` returns) are unused by EPD/LED/NFC. `PD5` is configured as dummy pull-up input `BUTTON1`. Sleep current draw and exact board pull-ups/downs on unused pins remain unmeasured until multimeter / current-profiler testing. |

---

## 4. Internal 1 MiB SPI Flash & Protection Architecture

### 4.1. Supported JEDEC Flash Chips (from Stock `.rodata` `0x03480C..0x034A84` & Bootloader `0x0AB48`)

| JEDEC ID | Capacity | Protection Mask | Live Status |
|---|---|---|---|
| `eb6014` (`0x1460EB`) | **`1 MiB` (`1,048,576` B)** | `SR1 = 0x2C` | **Verified on all 3 inspected `350EQ-HN` units** |
| `856014` (`0x146085`) | `1 MiB` (Puya) | `SR1 = 0x2C` | Listed in stock table & `nebular_debug_350.py` |
| `c86014` (`0x1460C8`) | `1 MiB` (GigaDevice) | `SR1 = 0x2C` | Listed in stock table & `nebular_debug_350.py` |
| `681014` (`0x141068`) | `1 MiB` (Boya) | `SR1 = 0x2C` | Listed in stock table & `nebular_debug_350.py` |
| `856013`, `c86013`, `eb6013`, `681013` | `512 KiB` (`524,288` B) | `SR1 = 0x2C` | Supported by tooling (`0x078000` upper guard) |

* **Hardware Write Protection (`SR1 = 0x2C` / `0x382C`):** Status Register 1 bits `0x2C` protect the upper flash region (`0x0F8000..0x0FFFFF` on `1 MiB`, `0x078000..0x07FFFF` on `512 KiB`). Firmware flash helpers temporarily clear protection only around legitimate `< 0x78000` sector erases/writes and immediately restore the original `(SR2 << 8) | SR1` (and force `0x2C` at boot if unlocked).
* **Hard Flash Safety Guards:**
  1. Firmware flash primitives drop any `flash_erase_sector` or `flash_write_page` targeting `addr >= 0x78000UL`.
  2. All `512K` **and** `1M` Telink SDK NV/config macros (`FLASH_ADDR_OF_F_CFG_INFO_1M`, `0xE6000..0xFF000`) are remapped below `0x78000`, and `FLASH_CAP_SIZE_1M` is barred at compile time. This prevents the Telink SDK from interpreting Hanshow's `0x0FE000` factory block or `0x0FF000` XTAL trim as Telink calibration or IEEE MAC.
  3. `tools/nebular_debug_350.py` overrides `flash_backend.Flash.spi` in memory to raise `PermissionError` on chip erase (`0x60`, `0xC7`), security register write/erase (`0x42`, `0x44`), and any write/erase `>= 0x78000`, while extending `Flash.read_sector()` past upstream `flash_backend.py`'s hardcoded `524,288`-byte (`0x80000`) cap so full `1 MiB` snapshots verify cleanly.

### 4.2. Stock `1 MiB` Flash Map vs. `ZBee350` Safe Flash Map

| Address Range | Size | Stock `350EQ-HN` Layout (`V20241202`) | `ZBee350` Firmware Layout |
|---|---|---|---|
| `0x000000..0x00ABCF` | `44` KiB | Stock TC32 bootloader (`KNLT` at `+0x08`) | **Image A: `ZBee350.bin` (`0x000000..0x02DFFF`, `<= 184 KiB`)** |
| `0x00B000..0x00C7FF` | `6` KiB | `boot version2.0:V20241202` + sig (`0x00C000`) | *(Overwritten by `ZBee350.bin`)* |
| `0x00D000..0x03EFFF` | `204` KiB | Stock main app (`KNLT` at `0x00D008`) | `0x02E000..0x032FFF`: **Custom Image Slot (`20 KiB`)** (`256 B` header + `20,224 B` LZ4/XOR payload)<br>`0x034000..0x03FFFF`: **`NV_1` (`48 KiB`)** (NWK/APS/ZCL) |
| `0x040000..0x06DFFF` | `184` KiB | Erased (`0xFF`) | **OTA Image B (`184 KiB`)** (`IMAGE_TYPE = 0x8350`, `MFG = 0x1141`) |
| `0x06E000..0x077FFF` | `40` KiB | Erased (`0xFF`) | `0x06E000`: `CFG_PRE_INSTALL_CODE`<br>`0x06F000`: `CFG_FACTORY_RST_CNT`<br>`0x070000..0x075FFF`: **`NV_2` (`24 KiB`)** (App NV `0x5A36` + Keypair)<br>`0x076000..0x077FFF`: `CFG_MAC_ADDRESS` + `F_Cfg` |
| `0x078000..0x0F7FFF` | `512` KiB | Mostly `0xFF`; `0x0D7400..0x0E4D87` holds optional `55,680 B` 4-bpp display canvas on provisioned store tags | **Untouched safety buffer** (keeps `512 KiB` factory area `0x078000..0x07FFFF` untouched) |
| `0x0F8000..0x0FAFFF` | `12` KiB | **External Waveform LUT Slot** (CRC-16 `0x1D0F`; populated on provisioned Unit 1, `0xFF` on unprovisioned Unit 0/2) | **Protected Read-Only** (read at runtime by the EPD driver) |
| `0x0FB000..0x0FFFFF` | `20` KiB | `0x0FB000`: Vendor records (`0x31 0x01`)<br>`0x0FD000`: Per-unit serial strings<br>`0x0FE000`: **Factory Record (`231` B)**<br>`0x0FF000`: Per-unit 24 MHz XTAL trim (`50 00` / `44 00`) | **Protected Read-Only** (never erased or modified) |

### 4.3. Per-Unit Identification & RF Crystal Calibration (`0x0FD000`, `0x0FF000`)
Cross-unit comparison (`Unit 1` vs `Unit 2`) proved which upper-flash regions are board-specific vs. shared:
* **`0x0FD000` (Per-unit serials & config blocks):** Contains ASCII serial/barcode strings (`005566042638047873` / `0055662638047873` on Unit 1 vs `005566042637998209` / `0055662637998209` on Unit 2) alongside fixed-length structured blocks at `0x0FD000`, `0x0FD100`, `0x0FD200`, `0x0FD300`.
* **`0x0FE000` (Shared platform record):** Identical across Unit 1 and Unit 2 (`0` differing bytes across `0x0FE000..0x0FE0FF`).
* **`0x0FF000` (Per-unit 24 MHz XTAL trim):** `50 00` on Unit 1 vs `44 00` on Unit 2 (followed by `0xFF`; `0x0FF100` is `0xFF` on both units). Stock `0x26F70..0x27020` reads `0x0FF000` (`1 MiB`) / `0x07F000` (`512 KiB`), rejects `0xFF / 0xFE / 0x20 / 0x00` (fallback `0x4D`), and writes the value to **`analog_write(0x8A, trim)`** (`areg_xtal_cap`). Any future **BLE port** on `350EQ-HN` should apply `0x0FF000[0]` to `areg 0x8A` to keep 24 MHz RF carrier offset calibrated.

---

## 5. Factory Record (`0x0FE000`, 231 Bytes)

Observed identically across inspected units (`0x0FE000..0x0FE0E6`):

```text
+0x00..+0x04 : 65 ae 15 0c 21          Header / flags
+0x10..+0x11 : 14 00                   Record length / type field (20)
+0x12..+0x13 : e8 00                   Panel width  = 232 px (u16 LE)
+0x14..+0x15 : e0 01                   Panel height = 480 px (u16 LE)
+0x16..+0x17 : 5e 01                   Diagonal     = 350 -> 3.50" (u16 LE)
+0x18..+0x1B : 98 00 40 10             Panel timing / VCOM flags
+0x2C..+0x2F : 84 04 03 2b             Pin config (0x84, 0x04) -> pin_mode = 1; HW rev 0x03; Model = 0x2B (drv_id 19)
+0x30..+0x45 : 61 20 80 00 ... 8a 23   Config & checksum trailer
+0x5C..+0xE6 : 84 00 07 ... e8 03      Dual redundant calibration blocks (+0x77, +0xBF)
```

In stock `0x13440` (`0x06400`) and `0x3B3C0` (`0x2E340`):
* `g_epd_cfg[0x10] = (rec[0x2C] >> 7) | ((rec[0x2D] & 3) << 1) = 1`
* `rec[0x2F] == 0x2B` maps to `drv_id = 19` (`0x13`), dispatching to `0x3D8A4` (`0x3D8BE`).

---

## 6. Display Controller, Pixel Pipeline & External Waveforms (`0x0F8000`)

### 6.1. Critical Finding: External Waveform Requirement on `HS-E3.5LE-V4.0`
Testing across live Unit 1 (`wf@0xF8000` present) and Unit 2 (`wf@0xF8000` erased `0xFF`) proved:
1. Stock `model 0x2B` code (`0x3D8BE`) contains **external-LUT support only** (`CMD 0x20` + `CMD 0x00 = {0x27, 0xA8}`). If `0x0F8000` CRC-16 fails, stock firmware logs `"reload wf"` and requests the 12 KiB waveform over RF.
2. Live OTP experiments on Unit 2 confirmed that **unprovisioned `HS-E3.5LE-V4.0` panels do not contain a usable 4-color internal OTP LUT**:
   * Generic guessed `PWR`/`BTST` values caused `CMD 0x04` (`PON`) to hang in `BUSY` (`20s` timeout).
   * Applying Unit 1's exact `PWR`/`BTST`/`VCOM` registers with `CMD 0x00 = {0x07, 0xA8}` allowed `PON` and `DRF` to run, but the unprogrammed OTP bank drove the entire panel **solid dark burgundy/red** with only faint white ghosts of the prior image.
   * Applying Jadard `JD7966x` OTP sequence `{0x07, 0x29}` with `PON` before `CMD 0x10` produced no screen flash.
   * Writing Unit 1's `12 KiB` external waveform block (`0x0F8000..0x0FAFFF`) into Unit 2's blank `0x0F8000..0x0FAFFF` immediately restored crisp, normal `ZBee350 / Waiting...` rendering.
3. Accordingly, production firmware sets **`EPD350_ALLOW_OTP_FALLBACK = 0`**, reporting `ZBEE350_PANEL_STATUS_WF_BAD` (`waveform_bad`) if `0x0F8000` (or `0x078000`) lacks a valid CRC-16 block.

### 6.2. External `12 KiB` Waveform Structure (`0x0F8000..0x0FAFFF`)
Verified byte-for-byte from provisioned Unit 1 (`before-1.bin`, `CRC-16 = 0xDA9E`):

* **Integrity Header (`0x0F8000..0x0F8001`):** `uint16_t LE` stored checksum (`0xDA9E`). Computed via **CRC-16 (`poly = 0x1021`, `init = 0x1D0F`)** over the remaining `12,286` bytes (`0x0F8002..0x0FAFFF`).
* **Temperature Band Table (`0x0F805E..0x0F80FD`, 8 × 20-byte entries = 160 B):**
  Each 20-byte entry defines a temperature band upper limit (`int16_t LE` at `+0x02..+0x03`, in `0.01 °C`) and two 7-byte pass descriptors: Pass 0 (`+0x04..+0x0A`, `type = 0x01`, `u16 LE len`, `u24 LE addr`) and Pass 1 (`+0x0B..+0x11`, `type = 0x02`, `u16 LE len`, `u24 LE addr`).

| Band | Upper Temp (`0.01 °C`) | Pass 0 Addr (Len) | Pass 1 Addr (Len) |
|---|---|---|---|
| `0` | `< 200` (`< 2.0 °C`) | `0x0F8188` (`552` B) | `0x0F83B0` (`552` B) |
| `1` | `< 600` (`< 6.0 °C`) | `0x0F85D8` (`552` B) | `0x0F8800` (`552` B) |
| `2` | `< 900` (`< 9.0 °C`) | `0x0F8A28` (`552` B) | `0x0F8C50` (`552` B) |
| `3` | `< 1500` (`< 15.0 °C`) | `0x0F8E78` (`552` B) | `0x0F90A0` (`552` B) |
| `4` | `< 2000` (`< 20.0 °C`) | `0x0F92C8` (`552` B) | `0x0F94F0` (`552` B) |
| `5` | `< 2500` (`< 25.0 °C`) | `0x0F9718` (`552` B) | `0x0F9940` (`552` B) |
| `6` | `< 3000` (`< 30.0 °C`) | `0x0F9B68` (`552` B) | `0x0F9D90` (`552` B) |
| `7` | `< 12700` (`< 127.0 °C`) | `0x0F9FB8` (`552` B) | `0x0FA1E0` (`552` B) |

* **552-Byte Waveform Record Layout (Example: Band 5, `20..25 °C`):**
  * `rec[0..534]` (`535` B = `REC_PW`): Uploaded directly via **`CMD 0x20`**. Validation requires `rec[0] == 0x00` and `rec[2] == 0x78`.
    * **Pass 0 `rec[0..6]`:** `00 2B 78 2E 2B 28 02` -> **`CMD 0x01`** `{0x07, 0x00, 0x2B, 0x78, 0x2E, 0x2B}`, **`CMD 0x82`** (`0x28 ^ 0x80` = `0xA8`), **`CMD 0x30`** (`0x02`).
    * **Pass 1 `rec[0..6]`:** `00 14 78 14 14 14 02` -> **`CMD 0x01`** `{0x07, 0x00, 0x14, 0x78, 0x14, 0x14}`, **`CMD 0x82`** (`0x14 ^ 0x80` = `0x94`), **`CMD 0x30`** (`0x02`).
  * `rec[535..536]` (`2` B): TLV total length `tl = 15` (`0x000F` LE).
  * `rec[537..551]` (`15` B): TLV list (`[cmd, len, payload...]`):
    * `06 07  07 05 22 1F 16 2A 16` -> **`CMD 0x06` (`BTST`)** `{0x07, 0x05, 0x22, 0x1F, 0x16, 0x2A, 0x16}` (both passes)
    * `65 04  00 00 00 00` -> **`CMD 0x65` (`GSST`)** `{0x00, 0x00, 0x00, 0x00}` (both passes)

### 6.3. Full Two-Pass Refresh Sequence & Color Mapping
Each frame refresh executes **two passes** separated by **`PASS_GAP_MS = 4000 ms`** (`panel_power(0)` between passes):

1. **Power On & Reset:** `PB5 = 0`, wait `100 ms`; `PD4` pulse `1(20ms)->0(20ms)->1(200ms)->0(20ms)->1(20ms)`.
2. **Temperature Probe:** `CMD 0x41 0x00`, `CMD 0x40`, wait `PA1 == 1`, read 2 bytes (`Q8.8`, `t100 = (int8_t)b[0]*100 + b[1]*100/256`). Thermal caching (`t_ref` valid `1800 s`, self-heating guard `180 s` after refresh, `+8 °C` spike filter, `23.0 °C` fallback).
3. **Register Initialization & LUT Load:**
   * Vendor preamble: `0x4D 0x78`, `0xAE 0xAF`, `0xBD 0x80`, `0xB0 0x13`, `0xAD 0x17`, `0xB6 0x0F`, `0xBA 0x2A`
   * `0x00`: `{0x27, 0xA8}` (External REG LUT active)
   * `0x01`: `{0x07, rec[0..4]}` (`PWR`)
   * `0x03`: `{0x10, 0x54, 0x44}` (`PFS`)
   * `0x06`: TLV `0x06` (`{0x07, 0x05, 0x22, 0x1F, 0x16, 0x2A, 0x16}`)
   * `0x30`: `rec[6]` (`0x02` PLL)
   * `0x50`: `0x37` (Pass 0) / `0x97` (Pass 1) (`CDI`)
   * `0xF0`: `0x7D`
   * `0x60`: `{0x02, 0x02}` (`TCON`)
   * `0x61`: `{0x00, 0xE8, 0x01, 0xE0}` (`TRES` = `232 x 480`)
   * `0x65`: TLV `0x65` (`{0x00, 0x00, 0x00, 0x00}`)
   * `0x82`: `rec[5] ^ 0x80` (`VDCS` = `0xA8` Pass 0 / `0x94` Pass 1)
   * `0xE3`: `{0x22}`, `0xE7`: `{0x1C}`, `0xE9`: `{0x01}`
   * `0x20`: `rec[0..534]` (`535` B LUT)
4. **Pixel Streaming (`CMD 0x10`, `27,840` bytes = `480` lines × `58` bytes/line @ 2 bpp):**
   * Internal 2-bpp colors: `0 = Black`, `1 = White`, `2 = Yellow`, `3 = Red`.
   * Each 58-byte row is bit/nibble-reversed via `rev4()` across the row (`rowbuf[i] <-> rowbuf[57 - i]`) and remapped per pass:
     * **Pass 0 (`LUT_P0 = 0xE5`):** `Black->White (1)`, `White->White (1)`, `Yellow->Yellow (2)`, `Red->Red (3)` (drives White/Yellow/Red high-voltage stage).
     * **Pass 1 (`LUT_P1 = 0x54`):** `Black->Black (0)`, `White->White (1)`, `Yellow->White (1)`, `Red->White (1)` (drives crisp Black low-voltage stage).
5. **Drive & Power Off:**
   * Wait `PA1 == 1`, send `CMD 0x04` (`PON`), wait `PA1 == 1` (`<= 20 s`), send `CMD 0x12 0x00` (`DRF`), wait `PA1 == 1` (`<= 120 s`).
   * End sequence: `CMD 0x00 {0x27, 0xA9}`, `CMD 0x02 0x00` (`POF`), wait `PA1 == 1`, `CMD 0x07 0xA5` (`DSLP`), `panel_power(0)`.

---

## 7. Electrical & Programming Interface (RP2040-Zero Bridge v1.6)

* **USB IDs:** `VID = 0xCAFE`, `PID = 0x4012` (`if00` SWS CDC, `if02` Tag UART CDC, plus USB control transfers `0xC0/0x40` with status magic `0x31505348`).
* **Wired Connection (`TP31`, display side):** `TP31` exposes 6 pads (`GND`, `VCC`, `SWS`, `RX`, `TX`, `RST`), while the rear PCB side carries only battery contacts `TP35 (-)` and `TP36 (+)`. Wire `GP0` via `1 kOhm` -> `SWS`, `GP1` -> `SWS` (tag side), `GP2` -> `RST`, `3V3` -> `VCC` (both `CR2450` cells removed), `GND` -> `GND`, leaving `RX` and `TX` unconnected.
* **Measured Performance (`eb6014` 1 MiB Flash):**
  * `2,000,000` baud SWS full `1 MiB` read: `~67 s` (`~15.3 KiB/s`)
  * `921,600` baud conservative `64 B` sector write (`73` sectors): `~6 min 11 s`
  * `921,600` baud full `1 MiB` post-flash verification: `~2 min 12 s`
  * Wakeup tip: if stock/sleep blocks `Activate (3000 ms)...`, briefly tap `NRST` to `GND` during the `Activate` window.

