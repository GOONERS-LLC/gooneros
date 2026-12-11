#!/usr/bin/env bash
# Publishes a Nova OS update. Installed computers only download the nova-release branch, and
# this moves it only after every test passes on this exact commit:
#   setup   Setup installs onto a laptop-like disk
#   spike   the desktop, Linda, Piper and Alan, every command
#   laptop  the installed system: account, Linda reading, renames, Nova OS Update, error reports
# Then it builds the full laptop system, as the computers will. Log: /tmp/nova-release.log
#   release.sh              release the committed work
#   release.sh --new-linda  first fetch the newest Linda; it is kept only if every test passes
set -euo pipefail
cd "$(dirname "$0")"
[ -z "$(git status --porcelain -- .)" ] || { echo "Commit your changes first: only committed work is released."; exit 1; }
F="path:$PWD"
linda_rev() { jq -r .nodes.linda.locked.rev flake.lock; }

new_linda=
if [ "${1:-}" = --new-linda ]; then
  old=$(linda_rev)
  sudo nix flake update linda --flake "$F"
  sudo chown "$(id -u):$(id -g)" flake.lock
  new=$(linda_rev)
  if [ "$new" = "$old" ]; then echo "Linda is already the newest (${old:0:7})."
  else echo "Testing Linda ${new:0:7} (was ${old:0:7})"; new_linda=$new; fi
fi

echo "Testing $(git rev-parse --short HEAD)${new_linda:+ with Linda ${new_linda:0:7}}"
if ! sudo nix build "$F#checks.x86_64-linux.setup" "$F#checks.x86_64-linux.spike" "$F#checks.x86_64-linux.laptop" \
     "$F#nixosConfigurations.nova.config.system.build.toplevel" --no-link -L 2>&1 | tee /tmp/nova-release.log; then
  # A failing Linda goes back to the version that worked; nothing is released.
  [ -n "$new_linda" ] && git checkout -- flake.lock && echo "The new Linda failed the tests. Kept the old Linda."
  echo "Not released: a test failed. See /tmp/nova-release.log"
  exit 1
fi
if [ -n "$new_linda" ]; then
  git -c user.name="Nova OS release" -c user.email=release@nova-os.invalid commit -qm "Linda ${new_linda:0:7}, tested" flake.lock
  git push -q
fi
commit=$(git rev-parse HEAD)
git push -q origin "$commit:refs/heads/nova-release"
echo "Released ${commit:0:7}. Computers install it within a day while on the charger."
