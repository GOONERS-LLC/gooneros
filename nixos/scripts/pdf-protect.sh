#!/usr/bin/env bash
# PDF password protect through qpdf: pdf-protect file1.pdf [file2.pdf ...]
# Caja passes paths or file:// URIs.
for pdf in "$@"; do
  case "$pdf" in
    file://*) pdf=$(python3 -c 'import sys, urllib.parse; print(urllib.parse.unquote(sys.argv[1][7:]))' "$pdf") ;;
  esac
  if [ ! -f "$pdf" ]; then notify-send "Error" "File not found: $pdf"; continue; fi
  case "${pdf,,}" in *.pdf) ;; *) notify-send "Error" "Not a PDF: $pdf"; continue ;; esac

  password=$(zenity --entry --title="Protect PDF" --text="Enter password for:\n$(basename "$pdf")" --hide-text) || continue
  [ -n "$password" ] || continue
  output="$(dirname "$pdf")/$(basename "$pdf" .pdf)_protected.pdf"
  if qpdf --encrypt "$password" "$password" 256 -- "$pdf" "$output" 2>/dev/null; then
    notify-send "PDF Protected" "Created: $(basename "$output")"
  else
    notify-send "Error" "Failed to protect: $(basename "$pdf")"
  fi
done
