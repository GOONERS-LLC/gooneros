#!/usr/bin/env bash
# Makes the owner's account on an installed Nova OS. Run as root inside it (Setup runs it through
# nixos-enter; the laptop test runs it directly). stdin: user name, full name, password,
# computer name, one per line. Values are only ever read, never run.
set -euo pipefail
IFS= read -r u
IFS= read -r f
IFS= read -r p
IFS= read -r h
# uid 1000 and the users group (gid 100) match the Shared partition's mount options.
useradd -m -u 1000 -g users -G wheel,networkmanager,audio,video,input -c "$f" \
  -s /run/current-system/sw/bin/bash "$u"
printf '%s:%s\n' "$u" "$p" | chpasswd
# The computer name: Nova OS leaves /etc/hostname to the owner (networking.hostName = "").
printf '%s\n' "$h" > /etc/hostname
# Automatic sign-in (LightDM reads lightdm.conf.d; Settings rewrites it on a user name change).
mkdir -p /etc/lightdm/lightdm.conf.d
printf '[Seat:*]\nautologin-user=%s\nautologin-user-timeout=0\nautologin-session=mate\n' "$u" \
  > /etc/lightdm/lightdm.conf.d/50-nova-autologin.conf
