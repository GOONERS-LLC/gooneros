# Nova OS

Nova OS is a desktop operating system built on NixOS with the MATE desktop, made to be used
with a screen reader: Linda reads everything on screen, with Piper voices (Alan by default).
It installs from a USB stick, next to Windows or on its own disk, and updates itself.

- `nixos/` holds the whole system: hosts (laptop, stick, test VM), modules, apps, scripts and tests.
- [BUILDING.md](BUILDING.md) has the exact steps to build the stick and install Nova OS.
- `.github/workflows/nova-stick.yml` builds the stick on GitHub when a `build-stick-*` tag is pushed.

Works on 64-bit Intel and AMD PCs with UEFI, NVMe, SATA or eMMC disks, and any Wi-Fi card the
Linux kernel supports.
