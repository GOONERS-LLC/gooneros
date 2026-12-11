#!/usr/bin/env bash
# Opens Windows programs (.exe and .msi). Wine is an app in Nova OS's list: the first time a Windows
# program is opened without it, this adds Wine (it asks for the password) and waits for it.
#   novaos-wine [program.exe|installer.msi]
set -u
FILE="${1:-}"
case "$FILE" in file://*) FILE=$(python3 -c 'import sys,urllib.parse;print(urllib.parse.unquote(sys.argv[1][7:]))' "$FILE") ;; esac
if [ -z "$FILE" ]; then
  FILE=$(zenity --file-selection --title="Choose a Windows program to run" \
    --file-filter="Windows programs | *.exe *.EXE *.msi *.MSI" 2>/dev/null) || exit 0
fi

if ! command -v wine >/dev/null 2>&1; then
  linda-speak "Adding Windows program support. This takes a few minutes."
  nova-os-apps-change add wine || { linda-speak "Wine was not added"; exit 1; }
  for _ in $(seq 360); do command -v wine >/dev/null 2>&1 && break; sleep 5; done
  if ! command -v wine >/dev/null 2>&1; then
    linda-speak "Wine is still downloading. Open the program again later."
    exit 1
  fi
  linda-speak "Wine is ready"
fi

case "${FILE,,}" in
  *.msi) exec wine msiexec /i "$FILE" ;;
  *)     exec wine start /unix "$FILE" ;;
esac
