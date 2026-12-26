# Security Policy

## Reporting a Vulnerability

Please report security issues privately using **GitHub Private Vulnerability Reporting** (`Security` → `Advisories` → `Report a vulnerability`) or by opening a minimal issue asking for a private contact channel. Do not publish exploit details or network keys publicly before a fix is released.

## Scope & Hardware Model

This firmware runs on Telink TLSR825x / TLSR8359 ESL hardware without hardware secure boot or flash encryption:
- Anyone with physical access to the internal PCB pads (`SWS` / `NRST`) can read or reflash the tag.
- Over-the-air Zigbee security relies on standard Zigbee 3.0 network encryption and `pvvx/ZigbeeTLc` ZCL OTA checks (`manufacturerCode`, board-specific `IMAGE_TYPE`, and monotonic `fileVersion`).
