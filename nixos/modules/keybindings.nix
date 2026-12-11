{ lib, pkgs, ... }:
let
  # MATE custom shortcuts (mate-settings-daemon keybindings plugin), from register-gnome-shortcuts.sh.
  # Only commands that exist on NixOS today; apps and rewritten scripts are added as they are ported.
  custom = [
    # Nova Search: Super+S, and Ctrl+Alt+Space, which xcape sends when Super is tapped alone.
    { name = "Search"; action = "gooner-search"; binding = "<Mod4>s"; }
    { name = "Search (Super tap)"; action = "gooner-search"; binding = "<Control><Alt>space"; }
    { name = "Files"; action = "caja"; binding = "<Mod4>e"; }
    { name = "Dictation on or off"; action = "dictation-toggle"; binding = "<Mod4>h"; }
    { name = "Read the text in the window (OCR)"; action = "ocr-snap"; binding = "<Mod4>o"; }
    { name = "Activity log on or off"; action = "novaos-activity-log toggle"; binding = "<Control><Shift><Alt><Mod4>d"; }
    { name = "Task Manager"; action = "mate-system-monitor"; binding = "<Control><Shift>Escape"; }
    { name = "Accessibility Settings"; action = "mate-at-properties"; binding = "<Mod4>u"; }
    { name = "Settings"; action = "nova-settings"; binding = "<Mod4>i"; }
    { name = "Go to the dock and top bar"; action = "xdotool key --clearmodifiers ctrl+alt+Tab"; binding = "<Mod4>b"; }
    { name = "Go to the top bar"; action = "xdotool key --clearmodifiers ctrl+alt+Tab"; binding = "<Mod4>t"; }
    { name = "Brightness up"; action = "nova-brightness up"; binding = "XF86MonBrightnessUp"; }
    { name = "Brightness down"; action = "nova-brightness down"; binding = "XF86MonBrightnessDown"; }
    { name = "Next voice effect"; action = "novaos-soundboard voice next"; binding = "<Control><Alt>v"; }
    { name = "Game Mode"; action = "game-mode"; binding = "<Mod4>g"; }
    { name = "Toggle Screen Reader"; action = "screen-reader-toggle"; binding = "<Control><Mod4>Return"; }
    { name = "Start Screen Reader"; action = "screen-reader-toggle"; binding = "<Control><Alt>n"; }
    { name = "Generate Error Report"; action = "novaos-report"; binding = "<Mod4><Shift>r"; }
    { name = "About This Device"; action = "about-your-device"; binding = "<Mod4>Pause"; }
    { name = "Play or pause"; action = "media-controls play-pause"; binding = "<Alt>p"; }
    { name = "Next track"; action = "media-controls next"; binding = "<Alt>n"; }
    { name = "Previous track"; action = "media-controls previous"; binding = "<Alt>r"; }
    { name = "Microphone mute"; action = "mic-mute"; binding = "<Alt>m"; }
    { name = "Microphone mute (Win+Alt+K)"; action = "mic-mute"; binding = "<Mod4><Alt>k"; }
    # The laptop's own microphone key: every microphone, not only the default one.
    { name = "Microphone mute (microphone key)"; action = "mic-mute"; binding = "XF86AudioMicMute"; }
    { name = "Screenshot of an area"; action = "mate-screenshot -a"; binding = "<Mod4><Shift>s"; }
    { name = "Text Editor"; action = "pluma"; binding = "<Control><Alt>o"; }
    # Rewrite batch 1 (register-gnome-shortcuts.sh).
    { name = "Clipboard History"; action = "clipboard-history"; binding = "<Mod4>v"; }
    { name = "Quick Link Menu"; action = "novaos-winx"; binding = "<Mod4>x"; }
    { name = "Right-click menu"; action = "right-click"; binding = "<Alt>c"; }
    { name = "Screenshot to clipboard"; action = "screenshot"; binding = "<Control><Mod4>f"; }
    { name = "Restart Linda"; action = "novaos-backup-reader"; binding = "<Control><Mod4><Alt>s"; }
    { name = "Close window, or the shut down menu on the desktop"; action = "novaos-power-menu alt-f4"; binding = "<Alt>F4"; }
    { name = "Soundboard clip"; action = "quick-actions soundboard"; binding = "<Alt>4"; }
    { name = "Soundboard popup"; action = "goon-soundpad"; binding = "<Control><Mod4>s"; }
    { name = "Spotify track 1"; action = "quick-actions track 2LxAeJ9KUj1GRS9oeHgQ3i"; binding = "<Alt>1"; }
    { name = "Spotify track 2"; action = "quick-actions track 7556LMF1GR5QawF5PHLjI7"; binding = "<Alt>2"; }
    { name = "Spotify track 3"; action = "quick-actions track 1RzoeeRcPa63IPbe0m3fH9"; binding = "<Alt>3"; }
    { name = "Spotify track 5"; action = "quick-actions track 2oBd6KgXMeh0alqHHli0J4"; binding = "<Alt>5"; }
    { name = "Spotify track 6"; action = "quick-actions track 4WJr8tNR67GVpKKzJjF6bx"; binding = "<Alt>6"; }
    { name = "Spotify track 7"; action = "quick-actions track 3Q3YJGjUX0TPplc1ycHNqA"; binding = "<Alt>7"; }
  ];

  customSettings = lib.listToAttrs (
    lib.imap0 (i: c: lib.nameValuePair "org/mate/desktop/keybindings/custom${toString i}" c) custom
  );
in
{
  # Windows-style keys as MATE defaults for every user. Users can still change them in MATE's
  # Keyboard Shortcuts; these are defaults, not locks.
  programs.dconf.profiles.user.databases = [
    {
      settings = customSettings // {
        # Window keys as on Windows. The classic menu stays on Alt+F1. Super tapped alone opens
        # Nova Search through xcape (below). Binding Super_L here made Marco grab Super on press,
        # so Super+G and the other Super shortcuts never fired.
        "org/mate/marco/global-keybindings" = {
          panel-main-menu = "<Alt>F1";
          show-desktop = "<Mod4>d";
          panel-run-dialog = "<Mod4>r";
          switch-to-workspace-left = "<Mod4>Page_Up";
          switch-to-workspace-right = "<Mod4>Page_Down";
        };
        "org/mate/marco/window-keybindings" = {
          # Alt+F4 goes to novaos-power-menu, which closes the window or, on the desktop, opens the menu.
          close = "disabled";
          maximize = "<Mod4>Up";
          unmaximize = "<Mod4>Down";
          tile-to-side-w = "<Mod4>Left";
          tile-to-side-e = "<Mod4>Right";
        };
        "org/mate/settings-daemon/plugins/media-keys" = {
          screensaver = "<Mod4>l";
          logout = "<Control><Alt>Delete";
          # Freed for mic-mute (above), which mutes every microphone.
          mic-mute = "";
        };
      };
    }
  ];

  # Super tapped alone: Ctrl+Alt+Space, Nova Search. Super held with another key stays Super.
  # A microphone plugged in while muted is muted too (mic-mute keep).
  environment.etc."xdg/autostart/nova-mic-mute-keep.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Keep new microphones muted
    NoDisplay=true
    Exec=mic-mute keep
  '';
  environment.etc."xdg/autostart/novaos-super-menu.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Super key opens search
    Exec=${pkgs.xcape}/bin/xcape -e "Super_L=Control_L|Alt_L|space"
    NoDisplay=true
  '';
}
