#!/usr/bin/env python3
import argparse
import sys
import time
from pathlib import Path
import serial
from serial.tools import list_ports
import usb.core
import usb.backend.libusb1

try:
    import nebular_debug_350 as nd
except ImportError as exc:
    raise SystemExit(
        "nebular_debug_350.py not found in PYTHONPATH. Run this script from ZBee350/tools/."
    ) from exc


def main():
    parser = argparse.ArgumentParser(
        description="Non-destructive SWire GPIO short check and mode-1 SPI probe for 350EQ-HN"
    )
    parser.add_argument("--bridge-serial", default=None, help="RP2040-Zero bridge serial number")
    parser.add_argument("--flash-port", default=None, help="Explicit SWS CDC serial port")
    parser.add_argument("--uart-port", default=None, help="Optional UART port")
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path("nebular-debug-cache"),
        help="Cache directory for hanshow-rp2040-programmer tools",
    )
    args = parser.parse_args()

    board, sws_port, _ = nd.select_ports(list(list_ports.comports()), args)
    try:
        import libusb_package
        be = usb.backend.libusb1.get_backend(find_library=libusb_package.find_library)
    except ImportError:
        be = usb.backend.libusb1.get_backend()

    devs = [
        d for d in usb.core.find(find_all=True, idVendor=0xCAFE, idProduct=0x4012, backend=be)
        if d.serial_number == board
    ]
    if not devs:
        raise SystemExit(f"RP2040 bridge USB device not found for serial {board}")
    dev = devs[0]

    bench, _, _, reader = nd.load_tools(args.cache_dir)
    bench.select_825x_width(dev)

    def r8(p, a):
        return bench.block_read(reader, p, dev, a, 1)[0]

    def w8(p, a, v):
        bench.checked_write(reader, p, a, [v & 0xFF])

    def ana_r(p, addr):
        w8(p, 0xB8, addr)
        w8(p, 0xBA, 0x40)
        for _ in range(50):
            if not (r8(p, 0xBA) & 0x80):
                break
            time.sleep(0.001)
        v = r8(p, 0xB9)
        w8(p, 0xBA, 0x00)
        return v

    def ana_w(p, addr, val):
        w8(p, 0xB8, addr)
        w8(p, 0xB9, val)
        w8(p, 0xBA, 0x60)
        for _ in range(50):
            if not (r8(p, 0xBA) & 0x80):
                break
            time.sleep(0.001)
        w8(p, 0xBA, 0x00)

    p = serial.Serial(port=None, baudrate=2000000, timeout=0.1, write_timeout=3)
    p.dtr = False
    p.rts = False
    p.port = sws_port

    with p:
        reader.activate(p, 3000)
        if not (reader.set_sws_auto_speed(p) and reader.set_sws_speed(p, 24000000)):
            raise SystemExit("Failed to synchronize 24 MHz SWire clock")
        if r8(p, 0x602) != 5:
            raise SystemExit("CPU not halted (0x602 != 0x05)")

        bd0 = ana_r(p, 0xBD)
        pa_ie0 = r8(p, 0x581)
        pa_oen0 = r8(p, 0x582)
        pb_out0 = r8(p, 0x58B)
        pb_oen0 = r8(p, 0x58A)
        pd_ie0 = r8(p, 0x599)
        pd_out0 = r8(p, 0x59B)
        pd_oen0 = r8(p, 0x59A)

        try:
            # Enable input buffers on PA1, PB, and PD to sample real pin voltages
            ana_w(p, 0xBD, 0xFF)
            w8(p, 0x599, 0xFF)
            w8(p, 0x581, pa_ie0 | 0x02)
            w8(p, 0x582, pa_oen0 | 0x02)

            # Write OUT before clearing active-low OEN: PB5=0 (ON), PB6=1, PB7=1, PD2=1, PD4=1, PD7=1
            pb_v = (pb_out0 & ~0x20) | 0xC0
            pb_oen = pb_oen0 & ~0xE0
            pd_v = pd_out0 | 0x94
            pd_oen = pd_oen0 & ~0x94
            w8(p, 0x58B, pb_v)
            w8(p, 0x58A, pb_oen)
            w8(p, 0x59B, pd_v)
            w8(p, 0x59A, pd_oen)
            time.sleep(0.05)

            pa_in = r8(p, 0x580)
            pb_in = r8(p, 0x588)
            pd_in = r8(p, 0x598)
            print(f"drive_hi PA=0x{pa_in:02x} PB=0x{pb_in:02x} PD=0x{pd_in:02x}")

            clamped = []
            if not (pb_in & 0x40):
                clamped.append("PB6(MOSI)")
            if not (pb_in & 0x80):
                clamped.append("PB7(DC)")
            if not (pd_in & 0x04):
                clamped.append("PD2(CS)")
            if not (pd_in & 0x10):
                clamped.append("PD4(RST)")
            if not (pd_in & 0x80):
                clamped.append("PD7(CLK)")
            if not (pa_in & 0x02):
                clamped.append("PA1(BUSY)")
            if clamped:
                print("WARN: lines held LOW (possible COG glass short):", ", ".join(clamped))
            else:
                print("GPIO drive_hi OK: all mode-1 lines high and PA1 idle")

            st = {"pb_v": pb_v, "pb_oen": pb_oen, "pd_v": pd_v}

            def reset_panel():
                for lv, ms in ((1, 20), (0, 20), (1, 200), (0, 20), (1, 20)):
                    st["pd_v"] = (st["pd_v"] | 0x10) if lv else (st["pd_v"] & ~0x10)
                    w8(p, 0x59B, st["pd_v"])
                    time.sleep(ms / 1000.0)

            def wr_byte(v):
                for i in range(7, -1, -1):
                    st["pd_v"] &= ~0x80
                    w8(p, 0x59B, st["pd_v"])
                    if (v >> i) & 1:
                        st["pb_v"] |= 0x40
                    else:
                        st["pb_v"] &= ~0x40
                    w8(p, 0x58B, st["pb_v"])
                    st["pd_v"] |= 0x80
                    w8(p, 0x59B, st["pd_v"])
                st["pd_v"] &= ~0x80
                w8(p, 0x59B, st["pd_v"])

            def rd_bytes(n):
                st["pb_oen"] |= 0x40
                w8(p, 0x58A, st["pb_oen"])
                out = []
                for _ in range(n):
                    v = 0
                    for _ in range(8):
                        st["pd_v"] &= ~0x80
                        w8(p, 0x59B, st["pd_v"])
                        st["pd_v"] |= 0x80
                        w8(p, 0x59B, st["pd_v"])
                        v = (v << 1) | ((r8(p, 0x588) >> 6) & 1)
                    out.append(v)
                st["pd_v"] &= ~0x80
                w8(p, 0x59B, st["pd_v"])
                st["pb_v"] &= ~0x40
                w8(p, 0x58B, st["pb_v"])
                st["pb_oen"] &= ~0x40
                w8(p, 0x58A, st["pb_oen"])
                return out

            def cmd(c, data=(), rd=0, wait_ms=0):
                st["pd_v"] &= ~0x04
                w8(p, 0x59B, st["pd_v"])
                st["pb_v"] &= ~0x80
                w8(p, 0x58B, st["pb_v"])
                wr_byte(c)
                st["pb_v"] |= 0x80
                w8(p, 0x58B, st["pb_v"])
                for b in data:
                    wr_byte(b)
                if wait_ms:
                    time.sleep(wait_ms / 1000.0)
                res = rd_bytes(rd) if rd else []
                st["pd_v"] |= 0x04
                w8(p, 0x59B, st["pd_v"])
                return res

            reset_panel()
            print("after_reset PA1:", (r8(p, 0x580) >> 1) & 1)
            print("CMD 0x70 (chip ID):", [hex(x) for x in cmd(0x70, rd=4)])
            print("CMD 0x71 (status) :", [hex(x) for x in cmd(0x71, rd=1)])

            cmd(0x41, [0x00])
            cmd(0x40)
            time.sleep(0.05)
            pa_temp = (r8(p, 0x580) >> 1) & 1
            t_bytes = cmd(0x40, rd=2)
            raw_t = (t_bytes[0] << 8) | t_bytes[1]
            if raw_t >= 0x8000:
                raw_t -= 0x10000
            print(f"CMD 0x40 (temp)   : PA1={pa_temp} raw={[hex(x) for x in t_bytes]} ({raw_t / 256.0:.2f} C)")
        finally:
            try:
                w8(p, 0x58B, pb_out0 | 0x20)
                w8(p, 0x58A, pb_oen0 | 0x20)
                w8(p, 0x59B, pd_out0)
                w8(p, 0x59A, pd_oen0)
                w8(p, 0x581, pa_ie0)
                w8(p, 0x582, pa_oen0)
                ana_w(p, 0xBD, bd0)
                w8(p, 0x599, pd_ie0)
                w8(p, 0x0D, 1)
                w8(p, 0xB3, 0)
                w8(p, 0x6F, 0x20)
            except Exception as exc:
                print(f"WARN: cleanup error: {exc}", file=sys.stderr)


if __name__ == "__main__":
    main()
