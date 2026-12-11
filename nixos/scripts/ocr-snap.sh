#!/usr/bin/env bash
# Super+O: reads the text in the window in front aloud (tesseract OCR) and copies it to the
# clipboard. For pictures of text, scanned PDFs and apps Linda cannot read.
#   ocr-snap            the focused window
#   ocr-snap screen     the whole screen
#   ocr-snap <image>    an image file
set -u
shot=$(mktemp --suffix=.png)
trap 'rm -f "$shot"' EXIT
case "${1:-window}" in
  window) maim -i "$(xdotool getactivewindow)" "$shot" 2>/dev/null || maim "$shot" ;;
  screen) maim "$shot" ;;
  *) [ -f "$1" ] || { linda-speak "No such image"; exit 1; }; cp "$1" "$shot" ;;
esac
linda-speak "Reading text"
text=$(tesseract "$shot" stdout -l eng 2>/dev/null | sed '/^[[:space:]]*$/d')
if [ -z "$text" ]; then
  linda-speak "No text found"
  exit 0
fi
printf '%s\n' "$text" | xclip -selection clipboard >/dev/null 2>&1
linda-speak "$(printf '%s\n' "$text" | wc -w) words, copied. $text"
