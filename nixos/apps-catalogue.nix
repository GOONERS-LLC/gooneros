# Nova OS's apps. core = true: Nova's own apps, always installed with Nova OS. The others are
# offered at the first sign-in (Choose your apps) and in Settings, Apps; ticked ones download then.
# Each app: id, name, description, checked (ticked by default), unfree (needs the unfree licence)
# and config (the NixOS settings that install it).
{ pkgs, lib }:
let
  electronApp = pkgs.callPackage ./pkgs/electron-app.nix { };
in
[
  {
    id = "chrome"; name = "Google Chrome"; checked = true; unfree = [ "google-chrome" ];
    description = "Web browser, your default for links and Nova Search";
    config = import ./modules/browser.nix { inherit pkgs lib; };
  }
  {
    id = "claude"; name = "Claude"; checked = true; unfree = [ "claude-desktop" "claude-code" ];
    description = "Claude Desktop and Claude Code, Anthropic's AI assistant";
    config = { environment.systemPackages = [ (pkgs.callPackage ./pkgs/claude-desktop.nix { }) pkgs.claude-code ]; };
  }
  {
    id = "goontation"; core = true; name = "Nova Dictation"; checked = true; unfree = [ ];
    description = "Offline dictation: hold the hotkey, speak, and it types for you";
    config = { environment.systemPackages = [ (pkgs.callPackage ./pkgs/goontation.nix { }) ]; };
  }
  {
    id = "clipboard"; core = true; name = "Clipboard History"; checked = true; unfree = [ ];
    description = "Every copied text and picture, searchable, with pinning";
    config = { environment.systemPackages = [ (pkgs.callPackage ./pkgs/clipboard-history.nix { }) ]; };
  }
  {
    id = "goonculator"; core = true; name = "Nova Calculator"; checked = true; unfree = [ ];
    description = "Accessible calculator";
    config = { environment.systemPackages = [ (electronApp {
      pname = "goonculator"; displayName = "Nova Calculator"; repo = "accessable-calculator";
      rev = "09f5cc4bdcbef6b1d5e3a962a405e8c3a019467e"; hash = "sha256-5uNdjiGyNzwPX8HZEipkZI3Kfwp43coSeSI5XyF44og=";
      comment = "Accessible calculator"; categories = [ "Utility" "Calculator" ]; icon = ./files/icons/goonculator.svg;
    }) ]; };
  }
  {
    id = "goonerplayer"; core = true; name = "Nova Player"; checked = true; unfree = [ ];
    description = "Accessible music and video player";
    config = { environment.systemPackages = [ (electronApp {
      pname = "goonerplayer"; displayName = "Nova Player"; repo = "accessible-media-player";
      rev = "eba52a816caca9acec960fd8ca7b6bea0827269d"; hash = "sha256-RlaV8LOY/IH65xnCys0Tktd0PJHKdKwF7t0RONHnM48=";
      comment = "Accessible audio and video player"; categories = [ "AudioVideo" "Player" ]; icon = ./files/icons/goonerplayer.svg;
      mimeTypes = [ "audio/mpeg" "audio/mp4" "audio/x-m4a" "audio/aac" "audio/ogg" "audio/opus" "audio/flac" "audio/wav"
                    "audio/webm" "video/mp4" "video/mpeg" "video/webm" "video/x-matroska" "video/quicktime" "video/x-msvideo" "video/ogg" ];
    }) ]; };
  }
  {
    id = "gooncorder"; core = true; name = "Nova Recorder"; checked = true; unfree = [ ];
    description = "Audio recorder with beats and offline transcription";
    config = { environment.systemPackages = [ (pkgs.callPackage ./pkgs/gooncorder.nix { inherit electronApp; }) ]; };
  }
  {
    id = "goonerstudios"; core = true; name = "Nova Studio"; checked = true; unfree = [ ];
    description = "Video editor, photo editor and file converter";
    config = { environment.systemPackages = [ (pkgs.callPackage ./pkgs/gooner-studios.nix { }) ]; };
  }
  {
    id = "goondrop"; core = true; name = "Nova Drop"; checked = true; unfree = [ ];
    description = "Files, clipboard, links and mouse between your iPhone and the computer";
    config = import ./modules/goon-drop.nix { inherit pkgs lib; };
  }
  {
    id = "nova"; core = true; name = "Nova"; checked = true; unfree = [ ];
    description = "Voice assistant: say \"Hey Nova\" or press Ctrl+Shift+T (needs a free Gemini key)";
    config = import ./modules/nova.nix { inherit pkgs lib; };
  }
  {
    id = "goonoverlay"; core = true; name = "Nova Overlay"; checked = true; unfree = [ ];
    description = "Ctrl+Alt+A: a clean, readable version of the app, website or game on screen";
    config = import ./modules/goon-overlay.nix { inherit pkgs lib; };
  }
  {
    id = "steam"; name = "Steam"; checked = true; unfree = [ "steam" "steam-unwrapped" ];
    description = "Game launcher";
    config = { programs.steam.enable = true; };
  }
  {
    id = "spotify"; name = "Spotify"; checked = true; unfree = [ "spotify" ];
    description = "Music streaming";
    config = { environment.systemPackages = [ pkgs.spotify ]; };
  }
  {
    id = "discord"; name = "Discord"; checked = true; unfree = [ "discord" ];
    description = "Voice and text chat";
    config = { environment.systemPackages = [ pkgs.discord ]; };
  }
  {
    id = "wine"; name = "Wine"; checked = true; unfree = [ ];
    description = "Runs Windows programs";
    config = { environment.systemPackages = [ pkgs.wineWowPackages.stable pkgs.winetricks ]; };
  }
  {
    id = "libreoffice"; name = "LibreOffice"; checked = true; unfree = [ ];
    description = "Documents, spreadsheets and slides";
    config = { environment.systemPackages = [ pkgs.libreoffice ]; };
  }
  {
    id = "obs"; name = "OBS Studio"; checked = false; unfree = [ ];
    description = "Screen recording and streaming";
    config = { environment.systemPackages = [ pkgs.obs-studio ]; };
  }
  {
    id = "keepassxc"; name = "KeePassXC"; checked = false; unfree = [ ];
    description = "Password manager";
    config = { environment.systemPackages = [ pkgs.keepassxc ]; };
  }
  {
    id = "kdeconnect"; name = "KDE Connect"; checked = false; unfree = [ ];
    description = "Links your phone to the computer";
    config = { programs.kdeconnect.enable = true; };
  }
  {
    id = "vlc"; name = "VLC"; checked = false; unfree = [ ];
    description = "Plays any video or music file";
    config = { environment.systemPackages = [ pkgs.vlc ]; };
  }
  {
    id = "okular"; name = "Okular and Xournal++"; checked = false; unfree = [ ];
    description = "Reads and writes on PDFs";
    config = { environment.systemPackages = [ pkgs.kdePackages.okular pkgs.xournalpp ]; };
  }
]
