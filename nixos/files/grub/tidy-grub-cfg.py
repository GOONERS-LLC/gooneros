#!/usr/bin/env python3
"""Renames and reorders the boot menu after NixOS writes grub.cfg (boot.loader.grub.extraInstallCommands).

Order: Nova OS, Windows, Older versions, then anything else (Firmware).
Names: "Nova OS - All configurations" becomes "Older versions";
"Nova OS - Configuration 41 (2026-12-08 - ...)" becomes "Old version 41" with the amber
clock icon; "Windows Boot Manager (on /dev/...)" becomes "Windows".
Usage: tidy-grub-cfg.py /boot/grub/grub.cfg
"""
import re
import sys


def rename(line):
    line = re.sub(r'^(\s*)submenu "[^"]*All configurations"', r'\1submenu "Older versions"', line)

    def old(m):
        return 'menuentry "Old version %s" --class oldversion' % m.group(1)
    line = re.sub(r'menuentry "[^"]* - Configuration (\d+) \((\d{4})-(\d{2})-(\d{2})[^"]*\)"', old, line)
    line = re.sub(r"menuentry 'Windows Boot Manager[^']*'", "menuentry 'Windows'", line)
    return line


def tidy(text):
    lines = [rename(l) for l in text.split("\n")]
    items, block, depth = [], None, 0      # items: ("line", text) or ("block", [lines])
    for line in lines:
        s = line.strip()
        if block is None and depth == 0 and (s.startswith("menuentry ") or s.startswith("submenu ")):
            block = []
        if block is not None:
            block.append(line)
            if s.endswith("{"):
                depth += 1
            elif s == "}":
                depth -= 1
            if depth == 0:
                items.append(("block", block))
                block = None
        else:
            items.append(("line", line))
    if block is not None:                    # unbalanced: leave the file as it was
        return text

    def rank(b):
        head = b[0]
        if head.lstrip().startswith('menuentry "Nova OS"'):
            return 0
        if "--class windows" in head:
            return 1
        if head.lstrip().startswith('submenu "Older versions"'):
            return 2
        return 3
    blocks = sorted((b for kind, b in items if kind == "block"), key=rank)   # stable: keeps the rest in order
    out, k = [], 0
    for kind, v in items:
        if kind == "line":
            out.append(v)
        else:
            out.extend(blocks[k])
            k += 1
    return "\n".join(out)


if __name__ == "__main__":
    path = sys.argv[1]
    with open(path) as f:
        text = f.read()
    new = tidy(text)
    if new != text:
        with open(path + ".tmp", "w") as f:
            f.write(new)
        import os
        os.replace(path + ".tmp", path)
