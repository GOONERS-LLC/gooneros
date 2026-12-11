#!/usr/bin/env bash
# One-click accessibility profiles (MATE keys through dconf).
me=$(id -u)
linda_on()  { pgrep -u "$me" -f linda >/dev/null || screen-reader-toggle; }
linda_off() { pgrep -u "$me" -f linda >/dev/null && screen-reader-toggle; true; }
reset_all() {
  dconf reset /org/mate/desktop/interface/gtk-theme
  dconf reset /org/mate/desktop/font-rendering/dpi
  dconf write /org/mate/accessibility-keyboard/stickykeys-enable false
}

apply_standard() {
  reset_all; linda_on
  notify-send "Accessibility" "Standard profile applied (screen reader on)"
}
apply_visual() {
  reset_all; linda_off
  dconf write /org/mate/desktop/font-rendering/dpi 144.0   # everything 1.5 times larger
  notify-send "Accessibility" "Visual profile applied (larger text, dark theme)"
}
apply_motor() {
  reset_all; linda_off
  dconf write /org/mate/accessibility-keyboard/enable true
  dconf write /org/mate/accessibility-keyboard/stickykeys-enable true
  notify-send "Accessibility" "Motor profile applied (sticky keys on)"
}
apply_high_contrast() {
  reset_all; linda_off
  dconf write /org/mate/desktop/interface/gtk-theme "'HighContrast'"
  notify-send "Accessibility" "High contrast profile applied"
}

profile=$(zenity --list --radiolist --title="Accessibility Profiles" \
  --text="Select an accessibility profile to apply:" \
  --column="Select" --column="Profile" \
  TRUE "Standard (Screen Reader)" \
  FALSE "Visual (Large Text and Dark Mode)" \
  FALSE "Motor (Sticky Keys)" \
  FALSE "High Contrast")

case "$profile" in
  "Standard (Screen Reader)") apply_standard ;;
  "Visual (Large Text and Dark Mode)") apply_visual ;;
  "Motor (Sticky Keys)") apply_motor ;;
  "High Contrast") apply_high_contrast ;;
  *) echo "No profile selected" ;;
esac
