#!/usr/bin/env bash
# Builds the Nova stick ISO only (tests run before updates go out: see release.sh).
# Log: /tmp/novaos.log
set -o pipefail
: > /tmp/novaos.log
F="path:$(cd "$(dirname "$0")" && pwd)"  # this folder, under any user's home
# Every app in Setup's list must exist in the package set, or a laptop's install would fail on
# it: evaluating them all takes under a minute and builds nothing.
sudo nix eval --raw "$F#all-apps.drvPath" >/dev/null 2>>/tmp/novaos.log ||
  { echo "An app in apps-catalogue.nix does not exist; see /tmp/novaos.log"; exit 1; }
sudo nix build "$F#nixosConfigurations.installer.config.system.build.isoImage" -o /tmp/nova-stick -L 2>&1 | tee -a /tmp/novaos.log &&
echo ALL-BUILT | tee -a /tmp/novaos.log
