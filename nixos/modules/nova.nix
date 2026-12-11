# Nova: the Gemini voice assistant from github.com/demon-of-fire/nova-voice-assistant,
# moved from Windows to Nova OS (apps/nova). Windows parts swapped for Linux ones:
# speech-dispatcher for NVDA, mpv and spd-say for SAPI, wpctl, playerctl, wmctrl and xdotool
# for pycaw and Win32, MATE shortcuts plus a Unix socket for RegisterHotKey.
# Used as an app in apps-catalogue.nix: { pkgs, lib }: NixOS settings.
{ pkgs, lib }:
let
  python = pkgs.python3.withPackages (ps: with ps; [
    speechrecognition pyaudio google-genai psutil requests wikipedia
    pywebview pillow pystray edge-tts pygobject3
  ]);

  nova = pkgs.stdenvNoCC.mkDerivation {
    pname = "nova";
    version = "1.0";
    src = ../apps/nova;
    nativeBuildInputs = [ pkgs.wrapGAppsHook3 pkgs.gobject-introspection pkgs.makeWrapper ];
    buildInputs = [ pkgs.gtk3 pkgs.glib pkgs.webkitgtk_4_1 pkgs.glib-networking ];
    dontBuild = true;
    dontWrapGApps = true;
    installPhase = ''
      mkdir -p $out/share/nova $out/bin
      cp -r actions assistant sounds config.py main.py winsound.py $out/share/nova/
      install -Dm644 nova.svg $out/share/icons/hicolor/scalable/apps/nova.svg

      # One Nova per session: a second `nova --talk` hands the word to the running one.
      cat > $out/bin/.nova-launch <<'SH'
      #!/bin/sh
      sock="''${XDG_RUNTIME_DIR:-/tmp}/nova.sock"
      word="" asking=""
      for a in "$@"; do
        if [ -n "$asking" ]; then word="ask $a"; asking=""; continue; fi
        case "$a" in
          --ask) asking=1 ;;
          --talk|--activate) word=talk ;;
          --type|--chat) word=type ;;
          --settings) word=settings ;;
          --mute|--toggle-mute) word=mute ;;
          --show|--open) word=show ;;
          --quit) word=quit ;;
        esac
      done
      # `nova --ask "turn the screen off"`: a request in plain words, from a stream deck key or a
      # swipe. Nova starts hidden first when it is not running yet.
      case "$word" in
        "ask "*)
          if [ ! -S "$sock" ]; then
            setsid @python@ @share@/main.py --background >/dev/null 2>&1 < /dev/null &
            i=0; while [ ! -S "$sock" ] && [ $i -lt 40 ]; do sleep 0.5; i=$((i + 1)); done
          fi ;;
      esac
      if [ -S "$sock" ] && @python@ -c 'import socket,sys; s=socket.socket(socket.AF_UNIX); s.settimeout(2); s.connect(sys.argv[1]); s.sendall(sys.argv[2].encode())' "$sock" "''${word:-show}" 2>/dev/null; then
        exit 0
      fi
      exec @python@ @share@/main.py "$@"
      SH
      substituteInPlace $out/bin/.nova-launch --replace-fail @python@ ${python}/bin/python3 --replace-fail @share@ $out/share/nova
      chmod +x $out/bin/.nova-launch

      install -Dm644 /dev/stdin $out/share/applications/nova.desktop <<'DESKTOP'
      [Desktop Entry]
      Type=Application
      Name=Nova
      GenericName=Voice Assistant
      Comment=Talk to your computer: apps, media, volume, web answers and more
      Exec=nova
      Icon=nova
      Terminal=false
      Categories=Utility;Accessibility;
      Keywords=voice;assistant;siri;gemini;talk;
      StartupWMClass=Nova
      Actions=Talk;Type;Settings;

      [Desktop Action Talk]
      Name=Talk to Nova
      Exec=nova --talk

      [Desktop Action Type]
      Name=Type to Nova
      Exec=nova --type

      [Desktop Action Settings]
      Name=Nova Settings
      Exec=nova --settings
      DESKTOP
    '';
    # Every module must import with the packaged Python: catches a missing library at build time.
    doInstallCheck = true;
    installCheckPhase = ''
      HOME=$TMPDIR ${python}/bin/python3 -c "import sys; sys.path.insert(0, '$out/share/nova'); \
        import actions, assistant.core, assistant.ui, assistant.command_socket; \
        assert len(actions.ACTIONS) == len(actions.TOOL_DECLARATIONS) > 100"
    '';
    postFixup = ''
      makeWrapper $out/bin/.nova-launch $out/bin/nova \
        "''${gappsWrapperArgs[@]}" \
        --set PYSTRAY_BACKEND xorg \
        --prefix PATH : ${lib.makeBinPath (with pkgs; [
          speechd (callPackage ../pkgs/linda-speak.nix { }) mpv wireplumber pulseaudio playerctl brightnessctl wmctrl xdotool maim
          xclip xorg.xrandr xorg.xprop xorg.xset libnotify zenity glib systemd mate.caja xdg-utils coreutils iputils bash
          networkmanager bluez power-profiles-daemon procps pavucontrol blueman
        ])}
    '';
  };

  key = name: action: binding: { inherit name binding; action = "${nova}/bin/nova ${action}"; };

  # The Nova Chrome extension (apps/nova-chrome). Google Chrome only takes extensions from
  # outside its store as "Load unpacked", so this walks the owner through it once, spoken.
  # The folder path stays the same across rebuilds; Chrome picks up a new version when it restarts.
  novaChrome = pkgs.runCommand "nova-chrome" { } ''
    mkdir -p $out/share
    cp -r ${../apps/nova-chrome} $out/share/nova-chrome
  '';
  novaChromeSetupApp = pkgs.makeDesktopItem {
    name = "nova-chrome-setup";
    desktopName = "Add Nova to Chrome";
    comment = "Ask Nova about web pages from Chrome's right-click menu";
    exec = "nova-chrome-setup";
    icon = "nova";
    categories = [ "Settings" ];
  };
  novaChromeSetup = pkgs.writeShellApplication {
    name = "nova-chrome-setup";
    runtimeInputs = [ (pkgs.callPackage ../pkgs/linda-speak.nix { }) pkgs.xclip pkgs.coreutils ];
    text = ''
      dir=/run/current-system/sw/share/nova-chrome
      printf '%s' "$dir" | xclip -selection clipboard
      linda-speak -w "Adding Nova to Chrome. Chrome opens its Extensions page. Turn on Developer mode, \
        then press Load unpacked. In the folder window press Control L, paste with Control V, \
        and press Enter. The folder path is on your clipboard. After that, right click any page \
        or selected text for Nova, or press Control Shift G to talk to Nova."
      exec google-chrome chrome://extensions
    '';
  };
in
{
  environment.systemPackages = [ nova novaChrome novaChromeSetup novaChromeSetupApp ];
  environment.pathsToLink = [ "/share/nova-chrome" ];

  # The shortcuts Nova grabbed on Windows, plus Super+C from Nova OS.
  programs.dconf.profiles.user.databases = [{
    settings = {
      "org/mate/desktop/keybindings/nova-talk" = key "Nova: talk" "--talk" "<Control><Shift>t";
      "org/mate/desktop/keybindings/nova-talk-super" = key "Nova: talk" "--talk" "<Mod4>c";
      "org/mate/desktop/keybindings/nova-type" = key "Nova: type" "--type" "<Control><Shift>y";
      "org/mate/desktop/keybindings/nova-mute" = key "Nova: mute" "--mute" "<Control><Shift>m";
      "org/mate/desktop/keybindings/nova-settings" = key "Nova: settings" "--settings" "<Control><Shift>comma";
    };
  }];

  # Nova starts hidden with the session, so the shortcuts and "Hey Nova" work at once.
  environment.etc."xdg/autostart/nova.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Nova
    Exec=${nova}/bin/nova --background
    Icon=nova
    NoDisplay=true
  '';
}
