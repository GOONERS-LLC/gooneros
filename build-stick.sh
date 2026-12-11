#!/usr/bin/env bash
# Builds the newest Nova OS stick in one go: ./build-stick.sh
# Gets the newest main from GitHub, builds the image, and copies it to ~/nova-stick.iso with its
# SHA-256 next to it. First time: install Nix and turn on flakes (BUILDING.md, step 1).
set -euo pipefail
cd "$(dirname "$0")"

command -v nix >/dev/null || { echo "Nix is not installed. See BUILDING.md, step 1."; exit 1; }

echo "== Getting the newest Nova OS"
git pull --ff-only origin main

if [ -s nixos/secrets/update_key ] && [ -s nixos/secrets/report_key ]; then
  echo "== Keys found: this stick installs Nova OS with updates and error reports"
else
  echo "== No keys in nixos/secrets: this stick installs Nova OS without updates and error reports"
fi

echo "== Building (about 20 to 40 minutes the first time, a few minutes after that)"
start=$(date +%s)
nix build "path:$PWD/nixos#nixosConfigurations.installer.config.system.build.isoImage" -L --out-link result-stick

iso=$(ls result-stick/iso/*.iso | head -1)
cp -f "$iso" ~/nova-stick.iso
chmod 644 ~/nova-stick.iso
(cd ~ && sha256sum nova-stick.iso > nova-stick.iso.sha256)

echo
echo "== Done in $(( ($(date +%s) - start) / 60 )) minutes, from commit $(git rev-parse --short HEAD)"
echo "   Image: ~/nova-stick.iso ($(du -h ~/nova-stick.iso | cut -f1))"
echo "   SHA-256: $(cut -d' ' -f1 ~/nova-stick.iso.sha256)"
echo "   Write it to a USB stick in DD mode (Rufus 'DD Image mode', balenaEtcher, or dd)."
