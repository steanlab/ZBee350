#!/usr/bin/env python3
"""Copy a verified 12 KiB waveform block (0x0F8000..0x0FAFFF) from a 1 MiB donor backup to an unprovisioned 350EQ-HN tag."""
import argparse
import importlib.util
import struct
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
import serial
from serial.tools import list_ports
import usb.core
import usb.backend.libusb1
import nebular_debug_350 as nd

WF_START = 0x0F8000
WF_SIZE = 0x3000
WF_END = WF_START + WF_SIZE
TAIL_END = 0x100000
SECTOR = 4096


def crc16_wf(wf_bytes):
    crc = 0x1D0F
    for b in wf_bytes[2:]:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if (crc & 0x8000) else (crc << 1) & 0xFFFF
    return crc


def find_prog_root(cache):
    for cand in (
        Path.cwd(),
        Path(__file__).resolve().parent,
        Path.home() / "hanshow-rp2040-programmer",
        cache / "hanshow-rp2040-programmer",
        cache / "raw",
    ):
        if nd._is_valid_prog_dir(cand):
            return cand
    raise RuntimeError("Could not find hanshow-rp2040-programmer cache/dir")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--donor", type=Path, required=True, help="1 MiB before-1.bin containing valid 0x0F8000 waveform")
    ap.add_argument("--apply", action="store_true", help="Write 0x0F8000..0x0FAFFF; without this flag, check only")
    ap.add_argument("--force", action="store_true", help="Allow overwriting non-0xFF bytes in 0x0F8000..0x0FAFFF")
    ap.add_argument("--cache", type=Path, default=Path("nebular-debug-cache"))
    args = ap.parse_args()

    donor = args.donor.read_bytes()
    nd.require(len(donor) == TAIL_END, "Donor backup must be 1 MiB (1048576 bytes)")
    nd.require(donor[0xFE012:0xFE018] == bytes.fromhex("e800e0015e01") and donor[0xFE02F] == 0x2B, "Donor is not 350EQ-HN")
    donor_wf = donor[WF_START:WF_END]
    stored = struct.unpack_from("<H", donor_wf, 0)[0]
    calc = crc16_wf(donor_wf)
    nd.require(stored not in (0, 0xFFFF) and stored == calc, f"Donor waveform CRC invalid: stored={stored:#06x} calc={calc:#06x}")
    print(f"Donor waveform OK: CRC=0x{stored:04X}, size={len(donor_wf)} B")

    prog_root = find_prog_root(args.cache)
    sys.path.insert(0, str(prog_root.resolve()))
    sys.path.insert(0, str((prog_root / "tools/speed").resolve()))
    reader_path = nd._find_reader_file(prog_root)

    import benchmark_readback as bench
    import flash_backend as fb
    import write_validation as wv

    fb.APPLICATION_LIMIT = WF_END
    if hasattr(wv, "APPLICATION_LIMIT"):
        wv.APPLICATION_LIMIT = WF_END
    orig_spi = fb.Flash.spi

    def wf_only_spi(self, command, count=0):
        cmd = bytes(command)
        if cmd:
            if cmd[0] in (0x42, 0x44, 0x60, 0xC7):
                raise PermissionError("Chip erase / security write forbidden")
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
                if addr < WF_START or end > WF_END:
                    raise PermissionError(f"REFUSED write/erase outside 0x0F8000..0x0FAFFF: 0x{addr:06X}..0x{end:06X}")
        return orig_spi(self, cmd, count)

    fb.Flash.spi = wf_only_spi

    spec = importlib.util.spec_from_file_location("nebular_sws_reader", reader_path)
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)

    sel_args = argparse.Namespace(bridge_serial=None, flash_port=None, uart_port=None)
    board, sws_port, _ = nd.select_ports(list(list_ports.comports()), sel_args)
    try:
        import libusb_package
        be = usb.backend.libusb1.get_backend(find_library=libusb_package.find_library)
    except ImportError:
        be = usb.backend.libusb1.get_backend()
    dev = [d for d in usb.core.find(find_all=True, idVendor=0xCAFE, idProduct=0x4012, backend=be) if d.serial_number == board][0]
    bench.select_825x_width(dev)

    Flash350 = nd.flash_350_class(wv.ConservativeFlash)
    conn = serial.Serial(port=None, baudrate=2000000, timeout=0.1, write_timeout=3)
    conn.dtr, conn.rts = False, False
    conn.port = sws_port

    with conn as port:
        flash = Flash350(reader, port, dev, allow_writes=args.apply)
        flash.set_flash_size(TAIL_END)
        ok_done = False

        def halted():
            nd.require(bench.block_read(reader, port, dev, 0x602, 1) == b"\x05", "CPU halt failed")

        def slow_transport():
            dev.ctrl_transfer(0x40, 0x12, 0, 0, b"", timeout=2000)
            time.sleep(0.06)
            port.reset_input_buffer()
            nd.require(reader.rd_wr_usbcom_blk(port, reader.sws_code_end()), "Stop echo failed")
            port.baudrate = 921600
            nd.require(reader.set_sws_speed(port, 24000000), "Slow SWS calibration failed")
            halted()

        try:
            reader.activate(port, 3000)
            nd.require(reader.set_sws_auto_speed(port) and reader.set_sws_speed(port, 24000000), "SWS failed")
            halted()
            nd.require(reader.sws_read_data(port, 0x7D, 3) == [2, 0x62, 0x55], "Unsupported MCU")
            jedec = flash.spi([0x9F], 3).hex()
            nd.require(jedec in nd.JEDEC_PROFILES and nd.JEDEC_PROFILES[jedec]["flash_size"] == TAIL_END, f"Unexpected JEDEC {jedec}")
            uid = flash.spi([0x4B, 0, 0, 0, 0], 16)
            nd.require(uid == flash.spi([0x4B, 0, 0, 0, 0], 16), "UID mismatch")
            print(f"Target connected: JEDEC={jedec}, UID={uid.hex()}, SR={hex(flash.status())}")

            upper_before = bytearray()
            for off in range(WF_START, TAIL_END, SECTOR):
                upper_before.extend(flash.read_sector(off))
            upper_before = bytes(upper_before)

            rec = upper_before[0x0FE000 - WF_START:0x0FE000 - WF_START + 92]
            nd.require(rec[0x12:0x18] == bytes.fromhex("e800e0015e01") and rec[0x2F] == 0x2B, "Target 0x0FE000 is not 350EQ-HN")

            ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            bkp = Path(f"wf-area-before-{ts}.bin")
            bkp.write_bytes(upper_before)
            print("Saved upper-32K backup:", bkp)

            cur_wf = upper_before[:WF_SIZE]
            cur_tail = upper_before[WF_SIZE:]
            if not args.force:
                nd.require(cur_wf == b"\xff" * WF_SIZE, "Target 0x0F8000..0x0FAFFF is not blank (use --force to overwrite)")

            if args.apply:
                slow_transport()
                flash.unlock()
                for idx, off in enumerate(range(WF_START, WF_END, SECTOR)):
                    halted()
                    flash.begin_measurement()
                    chunk = donor_wf[idx * SECTOR:(idx + 1) * SECTOR]
                    old = cur_wf[idx * SECTOR:(idx + 1) * SECTOR]
                    flash.rewrite_sector(off, chunk, expected_before=old)
                    print(f"Verified sector 0x{off:06X}")

                upper_after = bytearray()
                for off in range(WF_START, TAIL_END, SECTOR):
                    upper_after.extend(flash.read_sector(off))
                upper_after = bytes(upper_after)
                nd.require(upper_after[:WF_SIZE] == donor_wf, "Waveform verification mismatch")
                nd.require(upper_after[WF_SIZE:] == cur_tail, "Factory tail 0x0FB000..0x0FFFFF changed!")
                print("SUCCESS: waveform written and verified, factory tail untouched.")
            else:
                print("Dry-run OK (target 0x0F8000..0x0FAFFF is blank). Re-run with --apply to write.")
            ok_done = True
        finally:
            if flash.protection is not None:
                flash.restore_protection()
                print("Protection restored:", hex(flash.status()))
            try:
                dev.ctrl_transfer(0x40, 0x12, 0, 0, b"", timeout=2000)
                time.sleep(0.06)
                port.reset_input_buffer()
                reader.rd_wr_usbcom_blk(port, reader.sws_code_end())
                flash.checked(0x0D, [1])
                flash.checked(0xB3, [0])
                if ok_done:
                    flash.checked(0x6F, [0x20])
                    port.flush()
                    print("CPU reset OK.")
            except Exception as exc:
                print("Cleanup warning:", exc)


if __name__ == "__main__":
    main()