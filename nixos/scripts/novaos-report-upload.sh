#!/usr/bin/env bash
# Uploads a Nova OS report to the private GOONERS-LLC/nova-os-reports repository, where it can be
# read without a USB stick, and the owner gets an email about it (the repository's hourly
# "Report emails" workflow opens an issue that mentions the owner).
#   novaos-report-upload <file> [name]
# Each report goes to its own branch (report-<name>-<time>); nothing else is touched.
f="$1"; name="${2:-report}"
[ -f "$f" ] || exit 1
KEY=${NOVA_REPORT_KEY:-/etc/nova-os-keys/report_key}
REMOTE=${NOVA_REPORT_REMOTE:-git@github.com:GOONERS-LLC/nova-os-reports.git}  # both for the laptop test
[ -r "$KEY" ] || { echo "no upload key at $KEY" >&2; exit 1; }
name=$(printf '%s' "$name" | tr -c 'A-Za-z0-9-' '-' | cut -c1-40)
tmp=$(mktemp -d) || exit 1
trap 'rm -rf "$tmp"' EXIT
install -m 0600 "$KEY" "$tmp/key"
export GIT_SSH_COMMAND="ssh -i $tmp/key -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=20"
cd "$tmp" && git init -q r && cd r || exit 1
case "$f" in *.tar.gz) dest="$name.tar.gz" ;; *) dest="$name.txt" ;; esac
cp "$f" "$dest"
git -c user.name="Nova OS" -c user.email=reports@nova-os.invalid add "$dest" &&
git -c user.name="Nova OS" -c user.email=reports@nova-os.invalid commit -q -m "$name from $(hostname) $(date '+%F %T')" &&
git push -q "$REMOTE" "HEAD:refs/heads/report-$name-$(date +%Y%m%d-%H%M%S)"
