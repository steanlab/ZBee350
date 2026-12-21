#!/usr/bin/env python3
"""Back up and flash a Polaris Pro 350EQ-HN tag with the Hanshow RP2040 bridge (ZBee350-safe)."""
import argparse
import codecs
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import zipfile

PROGRAMMER_REPO = "https://github.com/gerard780/hanshow-rp2040-programmer.git"
PROGRAMMER_COMMIT = "6a044d631763308db7dfca55a9e2ec87ba63513b"
REQUIRED_FILES = (
    "tools/speed/benchmark_readback.py",
    "tools/speed/flash_backend.py",
    "tools/speed/write_validation.py",
    "vendor/TLSR825xComFlasher.py",
)

APP_LIMIT = 0x2E000
WRITE_CEILING = 0x78000
SECTOR = 4096

WIPE_RANGES = (
    (0x2E000, 0x34000),
    (0x34000, 0x42000),
    (0x6E000, 0x78000),
)

JEDEC_PROFILES = {
    "856014": dict(flash_size=0x100000, product_offset=0x0FE000, factory_start=0x0F8000),
    "c86014": dict(flash_size=0x100000, product_offset=0x0FE000, factory_start=0x0F8000),
    "eb6014": dict(flash_size=0x100000, product_offset=0x0FE000, factory_start=0x0F8000),
    "681014": dict(flash_size=0x100000, product_offset=0x0FE000, factory_start=0x0F8000),
    "856013": dict(flash_size=0x80000,  product_offset=0x07E000, factory_start=0x078000),
    "c86013": dict(flash_size=0x80000,  product_offset=0x07E000, factory_start=0x078000),
    "eb6013": dict(flash_size=0x80000,  product_offset=0x07E000, factory_start=0x078000),
    "681013": dict(flash_size=0x80000,  product_offset=0x07E000, factory_start=0x078000),
}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def utc():
    return datetime.now(timezone.utc).isoformat()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def durable(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def json_file(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _find_reader_file(root_dir):
    direct = root_dir / "vendor/TLSR825xComFlasher.py"
    if direct.exists():
        return direct
    matches = list(root_dir.rglob("TLSR825xComFlasher.py"))
    return matches[0] if matches else None


def _is_valid_prog_dir(cand):
    return (
        (cand / "tools/speed/benchmark_readback.py").exists()
        and (cand / "tools/speed/flash_backend.py").exists()
        and (cand / "tools/speed/write_validation.py").exists()
        and _find_reader_file(cand) is not None
    )


def _git_head(repo_dir):
    git_bin = shutil.which("git")
    if not git_bin or not (repo_dir / ".git").exists():
        return None
    try:
        res = subprocess.run(
            [git_bin, "rev-parse", "HEAD"],
            cwd=repo_dir,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        return res.stdout.strip()
    except Exception:
        return None


def _fetch_via_git(repo_dir):
    git_bin = shutil.which("git")
    if not git_bin:
        return False
    try:
        if _is_valid_prog_dir(repo_dir) and _git_head(repo_dir) == PROGRAMMER_COMMIT:
            return True
        if not (repo_dir / ".git").exists():
            repo_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run([git_bin, "init", "-q"], cwd=repo_dir, stdin=subprocess.DEVNULL, check=True)
            subprocess.run(
                [git_bin, "remote", "add", "origin", PROGRAMMER_REPO],
                cwd=repo_dir,
                stdin=subprocess.DEVNULL,
                check=True,
            )
        else:
            subprocess.run(
                [git_bin, "remote", "set-url", "origin", PROGRAMMER_REPO],
                cwd=repo_dir,
                stdin=subprocess.DEVNULL,
                check=True,
            )
        subprocess.run(
            [git_bin, "fetch", "-q", "--depth", "1", "origin", PROGRAMMER_COMMIT],
            cwd=repo_dir,
            stdin=subprocess.DEVNULL,
            check=True,
            timeout=90,
        )
        subprocess.run(
            [git_bin, "checkout", "-q", "-f", PROGRAMMER_COMMIT],
            cwd=repo_dir,
            stdin=subprocess.DEVNULL,
            check=True,
        )
        return _is_valid_prog_dir(repo_dir)
    except Exception:
        return False


def _fetch_via_https(raw_dir):
    raw_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = raw_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    base = f"https://raw.githubusercontent.com/gerard780/hanshow-rp2040-programmer/{PROGRAMMER_COMMIT}/"
    if manifest.get("commit") != PROGRAMMER_COMMIT:
        manifest = {"commit": PROGRAMMER_COMMIT, "files": {}}
    changed = False
    try:
        for rel in REQUIRED_FILES:
            dst = raw_dir / rel
            expected = manifest["files"].get(rel)
            if dst.exists() and expected and sha(dst.read_bytes()) == expected:
                continue
            print("Downloading " + Path(rel).name, flush=True)
            request = urllib.request.Request(base + rel, headers={"User-Agent": "ZBee350-debug/1"})
            with urllib.request.urlopen(request, timeout=60) as response:
                data = response.read(2 * 1024 * 1024 + 1)
            require(len(data) <= 2 * 1024 * 1024, "Unexpectedly large dependency")
            compile(data.decode("utf-8"), rel, "exec")
            durable(dst, data)
            manifest["files"][rel] = sha(data)
            changed = True
        if changed or not manifest_path.exists():
            durable(manifest_path, (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
        return _is_valid_prog_dir(raw_dir)
    except Exception:
        return False


def load_tools(cache, programmer_dir=None):
    prog_root = None
    local_candidates = (
        Path.cwd(),
        Path(__file__).resolve().parent,
        Path(__file__).resolve().parent.parent,
        Path.home() / "hanshow-rp2040-programmer",
        cache / "hanshow-rp2040-programmer",
    )

    if programmer_dir is not None:
        require(_is_valid_prog_dir(programmer_dir), f"Invalid --programmer-dir: {programmer_dir}")
        prog_root = programmer_dir
    else:
        for cand in local_candidates:
            if _is_valid_prog_dir(cand) and _git_head(cand) == PROGRAMMER_COMMIT:
                prog_root = cand
                break
        if prog_root is None:
            cache.mkdir(parents=True, exist_ok=True)
            git_dir = cache / "hanshow-rp2040-programmer"
            raw_dir = cache / "raw"
            if _fetch_via_git(git_dir):
                prog_root = git_dir
            elif _fetch_via_https(raw_dir):
                prog_root = raw_dir
            else:
                for cand in local_candidates:
                    if _is_valid_prog_dir(cand):
                        prog_root = cand
                        break
        require(prog_root is not None, "Could not obtain hanshow-rp2040-programmer tools")

    sys.path.insert(0, str(prog_root.resolve()))
    sys.path.insert(0, str((prog_root / "tools/speed").resolve()))
    reader_path = _find_reader_file(prog_root)

    import benchmark_readback as bench
    from write_validation import MeasuredFlash, ConservativeFlash
    import flash_backend as fb

    fb.APPLICATION_LIMIT = WRITE_CEILING
    orig_spi = fb.Flash.spi

    def safe_spi(self, command, count=0):
        cmd = bytes(command)
        if cmd:
            if cmd[0] in (0x42, 0x44, 0x60, 0xC7):
                raise PermissionError("Chip erase / security write is forbidden on 350EQ-HN!")
            if cmd[0] in (0x02, 0x20, 0x52, 0x81, 0xD8) and len(cmd) >= 4:
                addr = int.from_bytes(cmd[1:4], "big")
                if cmd[0] == 0x02:
                    end = addr + max(0, len(cmd) - 4)
                elif cmd[0] == 0x81:
                    end = (addr & ~0xFF) + 0x100
                elif cmd[0] == 0x20:
                    end = (addr & ~0xFFF) + 0x1000
                elif cmd[0] == 0x52:
                    end = (addr & ~0x7FFF) + 0x8000
                else:
                    end = (addr & ~0xFFFF) + 0x10000
                if addr >= WRITE_CEILING or end > WRITE_CEILING:
                    raise PermissionError(f"REFUSED write/erase at 0x{addr:06X}..0x{end:06X} (>= 0x{WRITE_CEILING:06X})!")
        return orig_spi(self, cmd, count)

    fb.Flash.spi = safe_spi

    spec = importlib.util.spec_from_file_location("nebular_sws_reader", reader_path)
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    return bench, MeasuredFlash, ConservativeFlash, reader


def get_firmware(fw_path, allow_non_zbee=False):
    data = Path(fw_path).read_bytes()
    require(
        len(data) >= 0x28 and data[8:12] == b"KNLT" and struct.unpack_from("<I", data, 24)[0] == len(data),
        "Firmware: invalid TLNK header or length field",
    )
    require(len(data) <= APP_LIMIT, "Firmware exceeds 184 KiB (0x2E000) application limit")
    if not allow_non_zbee:
        require(
            b"ZBee350" in data,
            "Binary does not contain 'ZBee350' (wrong BOARD_ZBEE350 build?). Use --allow-non-zbee to override.",
        )
    return data


def plan(before, firmware, profile, wipe_nv=True):
    require(len(before) == profile["flash_size"], "Incomplete full backup")
    offset = profile["product_offset"]
    rec = before[offset:offset + 92]
    is_350 = (rec[0x12:0x18] == bytes.fromhex("e800e0015e01") and rec[0x2F] == 0x2B)
    require(is_350, f"Factory record at 0x{offset:06X} does not match 350EQ-HN (232x480 3.50\" 0x2B); no writes")

    padded = firmware + b"\xff" * (-len(firmware) % SECTOR)
    require(SECTOR <= len(padded) <= APP_LIMIT, "Application crosses 0x2E000")

    buf = bytearray(before)
    buf[:len(padded)] = padded
    if wipe_nv:
        for start, end in WIPE_RANGES:
            require(end <= WRITE_CEILING, "Wipe range crosses 0x78000 safety ceiling")
            buf[start:end] = b"\xff" * (end - start)
    else:
        buf[0x40000:0x41000] = b"\xff" * SECTOR
    expected = bytes(buf)
    require(
        expected[WRITE_CEILING:] == before[WRITE_CEILING:],
        "Protected flash (>= 0x78000) would be modified!",
    )

    sectors = list(range(SECTOR, WRITE_CEILING, SECTOR)) + [0]
    order = [off for off in sectors if before[off:off + SECTOR] != expected[off:off + SECTOR]]
    return padded, expected, order


def role(port):
    text = " ".join(str(getattr(port, field, "") or "") for field in ("interface", "hwid", "device", "description"))
    if re.search(r"SWS|MI_00|if00|:1\.0(?:\b|$)", text, re.I):
        return "sws"
    if re.search(r"Tag UART|MI_02|if02|:1\.2(?:\b|$)", text, re.I):
        return "uart"
    return "unknown"


def port_rows(ports):
    return [
        dict(
            device=p.device,
            serial=p.serial_number,
            vid=p.vid,
            pid=p.pid,
            description=p.description,
            interface=p.interface,
            hwid=p.hwid,
            role=role(p),
        )
        for p in ports
    ]


def select_ports(ports, args):
    candidates = [
        p
        for p in ports
        if (p.vid, p.pid) == (0xCAFE, 0x4012) and (not args.bridge_serial or p.serial_number == args.bridge_serial)
    ]
    serials = {p.serial_number for p in candidates}
    require(
        len(serials) == 1 and None not in serials,
        "Expected one Hanshow Zero; use --bridge-serial if several are connected",
    )
    board = next(iter(serials))
    selected = []
    for desired, explicit in (("sws", args.flash_port), ("uart", args.uart_port)):
        matches = (
            [p for p in candidates if p.device == explicit]
            if explicit
            else [p for p in candidates if role(p) == desired]
        )
        require(len(matches) == 1, "Cannot identify " + desired + " port. Run --list-ports, then specify --flash-port and --uart-port")
        require(role(matches[0]) in (desired, "unknown"), "Selected port has the wrong interface role")
        selected.append(matches[0].device)
    require(selected[0] != selected[1], "SWS and UART must be separate ports")
    return board, selected[0], selected[1]


def usb_status(device):
    raw = bytes(device.ctrl_transfer(0xC0, 1, 0, 0, 40, timeout=2000))
    require(len(raw) == 40, "Incomplete programmer status")
    magic, version, flags, sws_baud, uart_baud, rx, tx, faults, uart_rx, uart_drops = struct.unpack("<10I", raw)
    require(magic == 0x31505348, "Unexpected programmer USB protocol")
    return dict(
        version=f"{version >> 16}.{version & 65535}",
        reset_enabled=bool(flags & 1),
        reset_asserted=bool(flags & 2),
        sws_open=bool(flags & 4),
        uart_open=bool(flags & 8),
        sws_baud=sws_baud,
        uart_baud=uart_baud,
        sws_rx=rx,
        sws_tx=tx,
        sws_faults=faults,
        uart_rx=uart_rx,
        uart_drops=uart_drops,
    )


class Uart:
    def __init__(self, serial_module, port, baud, output, log):
        self.serial_module, self.port, self.baud, self.output, self.log = serial_module, port, baud, output, log
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.error = None
        self.thread = threading.Thread(target=self.run, daemon=True)

    def start(self):
        self.thread.start()
        require(self.ready.wait(10), "UART did not open")
        self.check()

    def check(self):
        if self.error:
            raise RuntimeError("UART capture failed: " + self.error)

    def close(self):
        self.stop.set()
        self.thread.join(5)

    def run(self):
        try:
            port = self.serial_module.Serial(port=None, baudrate=self.baud, timeout=0.1)
            port.dtr, port.rts = True, False
            port.port = self.port
            with port, (self.output / "uart.bin").open("xb") as raw, \
                    (self.output / "uart.txt").open("x", encoding="utf-8") as text, \
                    (self.output / "uart-timed.jsonl").open("x", encoding="utf-8") as timed:
                decoder = codecs.getincrementaldecoder("utf-8")("replace")
                started = time.monotonic()
                offset = 0
                self.log("uart_opened", port=self.port, baud=self.baud, receive_only=True)
                self.ready.set()
                while not self.stop.is_set():
                    data = port.read(4096)
                    if not data:
                        continue
                    decoded = decoder.decode(data)
                    raw.write(data)
                    text.write(decoded)
                    timed.write(
                        json.dumps(
                            dict(
                                utc=utc(),
                                elapsed=time.monotonic() - started,
                                offset=offset,
                                count=len(data),
                                raw_hex=data.hex(),
                                text=decoded,
                            )
                        )
                        + "\n"
                    )
                    raw.flush()
                    text.flush()
                    timed.flush()
                    if decoded:
                        self.log("uart_received", offset=offset, count=len(data), text=decoded)
                    offset += len(data)
                text.write(decoder.decode(b"", final=True))
                self.log("uart_finished", bytes=offset)
        except BaseException as error:
            self.error = f"{type(error).__name__}: {error}"
            self.ready.set()
            self.log("uart_failed", error=self.error)


def snapshot(flash, output, name, log, flash_size):
    data = bytearray()
    with (output / name).open("xb") as stream:
        for offset in range(0, flash_size, SECTOR):
            sector = flash.read_sector(offset)
            require(len(sector) == SECTOR, "Short flash read")
            stream.write(sector)
            data.extend(sector)
            if (offset // SECTOR) % 16 == 15:
                stream.flush()
                log("read_progress", file=name, bytes=len(data), total=flash_size)
        stream.flush()
        os.fsync(stream.fileno())
    log("snapshot_saved", file=name, sha256=sha(data), md5=hashlib.md5(data).hexdigest())
    return bytes(data)


def capture_failed_sector(flash, offset, expected, output, log):
    require(0 <= offset < WRITE_CEILING and offset % SECTOR == 0, "Diagnostic read outside writable area")
    wanted = expected[offset:offset + SECTOR]
    reads = []
    for attempt in (1, 2):
        actual = flash.read_sector(offset)
        require(len(actual) == SECTOR, "Short failed-sector capture")
        name = f"failed-sector-{offset:05x}-read{attempt}.bin"
        durable(output / name, actual)
        mismatches = [(index, a, b) for index, (a, b) in enumerate(zip(wanted, actual)) if a != b]
        reads.append(dict(file=name, sha256=sha(actual), mismatch_bytes=len(mismatches)))
    result = dict(
        offset=hex(offset),
        expected_sha256=sha(wanted),
        reads=reads,
        two_reads_equal=reads[0]["sha256"] == reads[1]["sha256"],
    )
    json_file(output / "failed-sector.json", result)
    log("failed_sector_captured", **result)


def install(flash, before, expected, order, output, log, halted, *, conservative=False, flash_size=0x100000):
    touched = []
    verified = True
    try:
        if order:
            verified = False
            flash.unlock()
            for offset in order:
                halted()
                flash.begin_measurement()
                touched.append(offset)
                writer = flash.rewrite_sector if conservative else flash.write_sector
                writer(offset, expected[offset:offset + SECTOR], expected_before=before[offset:offset + SECTOR])
                log("sector_verified", offset=hex(offset), completed=len(touched), total=len(order))
        after = snapshot(flash, output, "after.bin", log, flash_size)
        require(after == expected, "Whole-flash readback differs from expected bytes")
        verified = True
        log(
            "whole_flash_verified",
            sha256=sha(after),
            upper_flash_equal=after[WRITE_CEILING:] == before[WRITE_CEILING:],
        )
        return dict(ok=True, image_verified=True, touched=touched)
    except BaseException as error:
        log("install_failed", error=f"{type(error).__name__}: {error}")
        if touched:
            try:
                capture_failed_sector(flash, touched[-1], expected, output, log)
            except BaseException as capture_error:
                log("failed_sector_capture_failed", error=f"{type(capture_error).__name__}: {capture_error}")
        try:
            flash.prepare_recovery()
            recovery = flash.recovery()
            for offset in sorted(set(touched) - {0}) + ([0] if 0 in touched else []):
                halted()
                recovery.begin_measurement()
                recovery.rewrite_sector(offset, before[offset:offset + SECTOR], recovery.read_sector(offset))
                log("rollback_sector_verified", offset=hex(offset))
            restored = snapshot(recovery, output, "recovered.bin", log, flash_size)
            require(restored == before, "Flash rollback mismatch")
            verified = True
            log("rollback_verified", sha256=sha(restored))
        except BaseException as recovery_error:
            verified = False
            log("rollback_failed", error=f"{type(recovery_error).__name__}: {recovery_error}")
        return dict(ok=False, image_verified=verified, touched=touched, error=f"{type(error).__name__}: {error}")


def flash_350_class(base):
    class Flash350(base):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._target_flash_size = 0x80000

        def set_flash_size(self, size):
            self._target_flash_size = size

        def read_sector(self, offset):
            if not isinstance(offset, int) or offset < 0 or offset % SECTOR or offset + SECTOR > self._target_flash_size:
                raise ValueError("Read outside flash sector boundaries")
            last_err = None
            for attempt in range(4):
                try:
                    if offset + SECTOR <= 524288:
                        data = super().read_sector(offset)
                    else:
                        data = self.spi([3, offset >> 16, (offset >> 8) & 255, offset & 255], SECTOR)
                    require(len(data) == SECTOR, "Short sector read")
                    return data
                except (RuntimeError, TimeoutError) as err:
                    last_err = err
                    if attempt == 3:
                        raise
                    time.sleep(0.05)
                    try:
                        self.port.reset_input_buffer()
                    except Exception:
                        pass
            raise last_err

        def unlock(self):
            if not self.allow_writes:
                raise PermissionError("Flash writes are disabled")
            if self.protection is not None:
                raise RuntimeError("Session already saved a protection value")
            value = self.status()
            if value not in (0x2C, 0x382C, 0x00, 0x3800):
                print(f"WARNING: clearing unexpected flash protection layout {hex(value)}", flush=True)
            if value & 0x40FC:
                for cmd in ([0x01, 0x00, 0x00], [0x01, 0x00], [0x31, 0x00]):
                    self.spi([0x06])
                    self.spi(cmd)
                    for _ in range(50):
                        if not (self.spi([0x05], 1)[0] & 1):
                            break
                        time.sleep(0.005)
                    if not (self.status() & 0x40FC):
                        break
            unlocked = self.status()
            if unlocked & 0x40FC:
                raise RuntimeError(
                    f"Failed to clear flash protection: {hex(unlocked)} "
                    f"(sr1={hex(unlocked & 0xFF)}, sr2={hex(unlocked >> 8)})"
                )
            self.protection = (unlocked & 0x3800) | 0x2C
            self.unlocked = True
    return Flash350


def run_flash(args, output, device, tools, firmware, log, uart):
    import serial
    bench, MeasuredFlash, ConservativeFlash, reader = tools
    MeasuredFlash = flash_350_class(MeasuredFlash)
    ConservativeFlash = flash_350_class(ConservativeFlash)
    bench.select_825x_width(device)
    result = dict(ok=False, cpu_reset_verified=False, image_verified=False, protection_verified=True)
    connection = serial.Serial(port=None, baudrate=args.baud, timeout=0.1, write_timeout=3)
    connection.dtr, connection.rts = False, False
    connection.port = args.flash_port
    with connection as port:
        FlashClass = ConservativeFlash if args.write_mode == "conservative" else MeasuredFlash
        flash = FlashClass(reader, port, device, allow_writes=args.apply)
        flash_size = 0x80000

        def halted():
            require(bench.block_read(reader, port, device, 0x602, 1) == b"\x05", "CPU halt does not verify")

        def slow_transport():
            device.ctrl_transfer(0x40, 0x12, 0, 0, b"", timeout=2000)
            time.sleep(0.06)
            port.reset_input_buffer()
            require(reader.rd_wr_usbcom_blk(port, reader.sws_code_end()), "Speed-change stop echo failed")
            port.baudrate = 921600
            require(reader.set_sws_speed(port, 24000000), "Slow speed calibration failed")
            halted()

        def prepare_recovery():
            slow_transport()
            require(flash.spi([0x4B, 0, 0, 0, 0], 16).hex() == result["flash_uid"], "Recovery target changed")

        def recovery():
            backend = ConservativeFlash(reader, port, device, allow_writes=True)
            backend.set_flash_size(flash_size)
            backend.unlocked = True
            return backend

        flash.prepare_recovery, flash.recovery = prepare_recovery, recovery
        try:
            reader.activate(port, 3000)
            require(reader.set_sws_auto_speed(port) and reader.set_sws_speed(port, 24000000), "SWS calibration failed")
            halted()
            require(reader.sws_read_data(port, 0x7D, 3) == [2, 0x62, 0x55], "Unsupported MCU")
            _j = flash.spi([0x9F], 3).hex()
            require(_j in JEDEC_PROFILES, "Unsupported SPI flash JEDEC ID for 350EQ-HN: " + _j)
            profile = JEDEC_PROFILES[_j]
            flash_size = profile["flash_size"]
            flash.set_flash_size(flash_size)

            uid = flash.spi([0x4B, 0, 0, 0, 0], 16)
            require(uid not in (bytes(16), b"\xff" * 16) and uid == flash.spi([0x4B, 0, 0, 0, 0], 16), "Flash UID does not repeat")

            sr1 = flash.spi([0x05], 1)[0]
            if sr1 & 0x02 and not sr1 & 0x01:
                flash.spi([0x04])
                log("stale_write_enable_cleared", status_before=hex(sr1), status_after=hex(flash.spi([0x05], 1)[0]))

            protection = flash.status()
            sr1_now = flash.spi([0x05], 1)[0]
            sr2_now = flash.spi([0x35], 1)[0]
            if protection not in (0x2C, 0x382C, 0x00, 0x3800):
                log("unexpected_flash_protection", status=hex(protection), sr1=hex(sr1_now), sr2=hex(sr2_now))

            result.update(
                model="350EQ-HN",
                flash_bytes=flash_size,
                chip_id="026255",
                jedec=_j,
                flash_uid=uid.hex(),
                protection_original=hex(protection),
            )
            log("device_verified", **result)
            before = snapshot(flash, output, "before-1.bin", log, flash_size)
            second = snapshot(flash, output, "before-2.bin", log, flash_size)
            require(before == second, "The two full backups differ; writes refused")
            result["image_verified"] = True

            if firmware is not None:
                wipe_nv = not args.no_wipe_nv
                padded, expected, order = plan(before, firmware, profile, wipe_nv=wipe_nv)
                durable(output / "recovery-application.bin", before[:len(padded)])
                durable(output / "application-padded.bin", padded)
                result.update(
                    backup_sha256=sha(before),
                    firmware_sha256=sha(firmware),
                    firmware_bytes=len(firmware),
                    write_bytes=len(padded),
                    preserve_start=hex(len(padded)),
                    wipe_nv=wipe_nv,
                    factory_tail_sha256=sha(before[profile["factory_start"]:]),
                    planned_sectors=[hex(x) for x in order],
                )
                json_file(output / "identity.json", result)
                log("plan_verified", sectors=len(order), apply=args.apply, wipe_nv=wipe_nv, preserve_start=hex(len(padded)))
            else:
                result.update(backup_sha256=sha(before), factory_tail_sha256=sha(before[profile["factory_start"]:]))
                json_file(output / "identity.json", result)

            if args.apply:
                require(firmware is not None, "--apply requires --custom-firmware")
                uart.check()
                require(flash.spi([0x4B, 0, 0, 0, 0], 16) == uid, "Identity changed before unlock")
                if args.write_mode == "conservative":
                    slow_transport()
                result.update(
                    write_mode=args.write_mode,
                    write_baud=port.baudrate,
                    program_chunk_bytes=64 if args.write_mode == "conservative" else 256,
                )
                log(
                    "write_transport_selected",
                    mode=result["write_mode"],
                    baud=result["write_baud"],
                    program_chunk_bytes=result["program_chunk_bytes"],
                )
                result["image_verified"] = False
                result.update(
                    install(
                        flash,
                        before,
                        expected,
                        order,
                        output,
                        log,
                        halted,
                        conservative=args.write_mode == "conservative",
                        flash_size=flash_size,
                    )
                )
            else:
                result["ok"] = True
                log("backup_only_no_flash_writes")
        except BaseException as error:
            result.update(ok=False, error=f"{type(error).__name__}: {error}")
            log("flash_session_failed", error=result["error"])
        finally:
            if flash.protection is not None:
                result["protection_verified"] = False
                try:
                    flash.restore_protection()
                    require(flash.status() == flash.protection, "Restored protection did not repeat")
                    result.update(protection_verified=True, protection_final=hex(flash.status()))
                    log("protection_restored", status=result["protection_final"])
                except BaseException as error:
                    result.update(ok=False, cleanup_error=str(error))
                    log("protection_restore_failed", error=str(error))
            try:
                device.ctrl_transfer(0x40, 0x12, 0, 0, b"", timeout=2000)
                time.sleep(0.06)
                port.reset_input_buffer()
                require(reader.rd_wr_usbcom_blk(port, reader.sws_code_end()), "Stop echo failed")
                flash.checked(0x0D, [1])
                flash.checked(0xB3, [0])
                if result["image_verified"] and result["protection_verified"]:
                    uart.check()
                    log("cpu_reset_requested_uart_running")
                    flash.checked(0x6F, [0x20])
                    port.flush()
                    result["cpu_reset_verified"] = True
                    log("cpu_reset_verified")
                else:
                    log("cpu_kept_halted_for_recovery")
            except BaseException as error:
                result.update(ok=False, cleanup_error=str(error))
                log("cleanup_failed", error=str(error))
    return result


def share_bundle(output):
    names = ["report.json", "events.jsonl", "uart.bin", "uart.txt", "uart-timed.jsonl", "failed-sector.json"]
    path = output / "debug-share.zip"
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            if (output / name).exists():
                archive.write(output / name, name)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Install ZBee350 firmware; otherwise back up only")
    parser.add_argument("--monitor-only", action="store_true", help="Capture UART without SWire/reset/flash operations")
    parser.add_argument("--list-ports", action="store_true")
    parser.add_argument("--custom-firmware", type=Path)
    parser.add_argument("--no-wipe-nv", action="store_true", help="Do not clear 0x2E000..0x41FFF and 0x6E000..0x77FFF")
    parser.add_argument("--allow-non-zbee", action="store_true", help="Allow flashing custom binaries without 'ZBee350' signature")
    parser.add_argument("--flash-port")
    parser.add_argument("--uart-port")
    parser.add_argument("--bridge-serial")
    parser.add_argument("--baud", type=int, choices=(921600, 1500000, 2000000), default=2000000)
    parser.add_argument("--write-mode", choices=("conservative", "fast"), default="conservative")
    parser.add_argument("--uart-baud", type=int, default=115200)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--programmer-dir", type=Path, help="Local hanshow-rp2040-programmer directory")
    parser.add_argument("--cache", type=Path, default=Path("nebular-debug-cache"))
    args = parser.parse_args()

    try:
        import serial
        from serial.tools import list_ports
    except ImportError:
        raise SystemExit("Install dependencies: python -m pip install pyserial pyusb libusb-package")
    ports = list(list_ports.comports())
    if args.list_ports:
        print(json.dumps(port_rows(ports), indent=2))
        return 0
    output = args.output or Path("zbee350-debug-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    output.mkdir(parents=True, exist_ok=False)
    lock = threading.Lock()

    def log(event, **details):
        row = dict(utc=utc(), event=event, **details)
        with lock:
            with (output / "events.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            print(json.dumps(row), flush=True)

    result = dict(
        script_version=1,
        started_utc=utc(),
        os=platform.platform(),
        python=sys.version,
        apply=args.apply,
        monitor_only=args.monitor_only,
        model="350EQ-HN",
        ok=False,
    )
    uart, device = None, None
    exit_code = 1
    try:
        if args.monitor_only:
            require(args.uart_port, "--monitor-only needs --uart-port")
            firmware = None
        else:
            board, args.flash_port, args.uart_port = select_ports(ports, args)
            result.update(bridge_serial=board, flash_port=args.flash_port, uart_port=args.uart_port)
            import usb.core
            import usb.backend.libusb1
            try:
                import libusb_package
                backend = usb.backend.libusb1.get_backend(find_library=libusb_package.find_library)
            except ImportError:
                backend = usb.backend.libusb1.get_backend()
            require(backend is not None, "No libusb backend")
            devices = [
                d
                for d in usb.core.find(find_all=True, idVendor=0xCAFE, idProduct=0x4012, backend=backend)
                if d.serial_number == board
            ]
            require(len(devices) == 1, "USB device does not match selected serial ports")
            device = devices[0]
            result["bridge_before"] = usb_status(device)
            tools = load_tools(args.cache, args.programmer_dir)
            require(not args.apply or args.custom_firmware, "--apply requires --custom-firmware")
            firmware = get_firmware(args.custom_firmware, allow_non_zbee=args.allow_non_zbee) if args.custom_firmware else None
        uart = Uart(serial, args.uart_port, args.uart_baud, output, log)
        uart.start()
        if not args.monitor_only:
            result["flash"] = run_flash(args, output, device, tools, firmware, log, uart)
            require(result["flash"]["ok"] and result["flash"]["cpu_reset_verified"], "Flash session failed; see report")
        log("monitor_started", seconds=args.seconds)
        deadline = time.monotonic() + args.seconds
        while time.monotonic() < deadline:
            uart.check()
            time.sleep(min(0.25, max(0, deadline - time.monotonic())))
        result["ok"] = True
        exit_code = 0
    except BaseException as error:
        result["error"] = f"{type(error).__name__}: {error}"
        result["traceback"] = traceback.format_exc()
        log("run_failed", error=result["error"])
    finally:
        if uart:
            uart.close()
        if device:
            try:
                result["bridge_after"] = usb_status(device)
            except BaseException as error:
                result.update(ok=False, bridge_status_error=str(error))
                exit_code = 1
        result["finished_utc"] = utc()
        json_file(output / "report.json", result)
        bundle = share_bundle(output)
        print("Send back: " + str(bundle.resolve()), flush=True)
        print("Keep the full backup directory: " + str(output.resolve()), flush=True)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
