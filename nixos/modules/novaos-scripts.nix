{ pkgs, lib, ... }:
let
  # The scripts live in nixos/scripts/<name>.sh.
  # Each script gets exactly the tools listed here on its PATH, plus the other Nova OS scripts.
  scriptDeps = with pkgs; let linda-speak = pkgs.callPackage ../pkgs/linda-speak.nix { }; in {
    volume-up = [ pulseaudio libnotify coreutils ];
    volume-down = [ pulseaudio libnotify coreutils ];
    volume-mute = [ pulseaudio libnotify gnugrep ];
    mic-mute = [ pulseaudio libnotify coreutils gawk ];
    novaos-fkeys = [ dconf xorg.xset linda-speak gnugrep coreutils util-linux ];
    nova-brightness = [ brightnessctl xorg.xrandr python3 libnotify gawk coreutils ];
    brightness-up = [ brightnessctl libnotify ];
    brightness-down = [ brightnessctl libnotify ];
    media-controls = [ playerctl libnotify ];
    play-sound = [ pulseaudio coreutils ];
    novaos-startup-sound = [ pipewire pulseaudio coreutils ];
    novaos-shutdown-sound = [ util-linux shutdownPython ];

    # Port batch 2: everything else marked Port in docs/port-triage.md that needs no app or rewrite.
    about-your-device = [ zenity libnotify gnugrep coreutils gnused gawk pciutils mesa-demos procps nettools networkmanager inetutils ];
    detect-hardware = [ coreutils gnugrep gnused gawk kmod usbutils pulseaudio pciutils mesa-demos procps ];
    battery-manager = [ libnotify coreutils ];
    low-power-mode = [ power-profiles-daemon libnotify ];
    camera-toggle = [ kmod gnugrep libnotify coreutils ];
    kbd-backlight = [ jq gnugrep coreutils libnotify ];
    dim-screen = [ brightnessctl libnotify coreutils ];
    game-mode = [ power-profiles-daemon systemd libnotify coreutils ];
    novaos-power-mode = [ power-profiles-daemon iw procps brightnessctl systemd util-linux gawk gnugrep coreutils glib ];
    novaos-report = [ coreutils gnutar gzip util-linux systemd pciutils usbutils pulseaudio lm_sensors dconf iproute2 iputils libnotify xdg-utils procps inetutils gnugrep gnused ];
    novaos-report-upload = [ git openssh coreutils hostname ];
    nav-map = [ wmctrl xdotool zenity linda-speak gawk gnugrep coreutils ];
    reading-mode = [ xdotool xclip zenity linda-speak curl readingPython gnugrep gnused coreutils ];
    recently-used = [ zenity libnotify xdg-utils gnugrep gnused coreutils ];
    notification-daemon = [ dbus linda-speak libnotify gnugrep gnused coreutils ];
    voice-switcher = [ speechd linda-speak libnotify gnused gnugrep coreutils systemd procps ];
    shortcut-sound = [ pulseaudio coreutils ];
    wellness-check = [ zenity libnotify coreutils ];
    novaos-gestures = [ libinput-gestures xdotool gestureSetupPython libnotify procps coreutils ];

    # Rewrite batch 1: GNOME and Wayland calls replaced by MATE (dconf) and X11 tools.
    right-click = [ xdotool coreutils ];
    do-not-disturb = [ dconf libnotify ];
    touchpad-toggle = [ dconf libnotify ];
    novaos-backup-reader = [ linda-speak procps libnotify coreutils ];
    novaos-crash-watcher = [ systemd libnotify coreutils ];
    clipboard-daemon = [ xclip clipnotify gawk coreutils ];
    clipboard-history = [ xclip zenity libnotify coreutils ];
    screenshot = [ maim xclip libnotify coreutils ];
    pdf-protect = [ qpdf zenity libnotify python3 coreutils ];
    quick-actions = [ libnotify procps linda-speak xdg-utils util-linux playerctl xdotool dconf pipewire systemd coreutils ];
    novaos-winx = [ zenity util-linux xdotool ];
    accessibility-profile = [ dconf zenity libnotify procps ];
    novaos-power-menu = [ xorg.xprop gawk wmctrl util-linux shutdownPython procps linda-speak ];

    # Port batch 3: the last small scripts. Dropped as unused or replaced: novaos-face,
    # novaos-lock-at-start (auto-login), novaos-health-check (NixOS rolls back),
    # visual-look-up (Nova's look_at_screen),
    # remote-assist, focus-mode and its scheduler (do-not-disturb).
    dictation-toggle = [ linda-speak procps util-linux ];
    # Linda reads notifications (replaces notification-daemon's dbus-monitor, which read every field).
    novaos-notify-speak = [ (python3.withPackages (ps: [ ps.pygobject3 ])) linda-speak dconf util-linux ];
    novaos-wine = [ zenity python3 linda-speak coreutils ];
    ocr-snap = [ maim xdotool tesseract xclip linda-speak gnused coreutils ];
    live-text = [ maim xdotool tesseract xclip linda-speak libnotify gnused coreutils ];
    novaos-activity-log = [ systemd gnugrep coreutils inetutils linda-speak libnotify ];
    novaos-diagnose = [ linda-speak procps systemd gnugrep coreutils libnotify ];

    # Audio Centre's helpers: one volume for every output with "Louder", and the soundboard.
    novaos-settings-helper = [ coreutils file shadow systemd gnused getent hostname ];
    # Stream deck and trackpad gestures (root service; runs the user's actions with runuser).
    # Goontionary: one random entry from files/goontionary.txt (copied as is; never read here).
    novaos-goontionary = [ zenity python3 coreutils gnugrep ];
    # Copilot key and Alt taps (root service): double tap Keyboard Shortcuts, triple tap Goontionary, hold Nova.
    novaos-copilot-key = [ python3 util-linux systemd coreutils ];
    novaos-streamdeck = [ python3 util-linux systemd glib linda-speak procps coreutils kmod ];
    novaos-sound = [ pulseaudio pipewire wireplumber python3 procps gnused gnugrep coreutils util-linux ];
    novaos-soundboard = [ pulseaudio pipewire wireplumber python3 gst_all_1.gstreamer linda-speak procps gnused gnugrep coreutils util-linux ];
  };

  readingPython = pkgs.python3.withPackages (ps: [ ps.trafilatura ]);
  gestureSetupPython = pkgs.python3;

  # The shutdown sound listens to logind over D-Bus through PyGObject.
  shutdownPython = pkgs.python3.withPackages (ps: [ ps.pygobject3 ]);
  # GTK3 typelibs too: novaos-power-menu is a small GTK window.
  typelibs = lib.makeSearchPath "lib/girepository-1.0" (with pkgs; [
    glib.out gobject-introspection gtk3 pango.out gdk-pixbuf atk harfbuzz
  ]);

  sounds = ../files/sounds;

  novaos-scripts = pkgs.runCommand "novaos-scripts" { nativeBuildInputs = [ pkgs.makeWrapper ]; } (
    lib.concatStrings (
      lib.mapAttrsToList (name: deps: ''
        install -Dm755 ${../scripts + "/${name}.sh"} $out/bin/${name}
        substituteInPlace $out/bin/${name} --replace-quiet /usr/share/sounds/gooner ${sounds} \
          --replace-quiet /usr/share/novaos/novaos-louder.conf ${../files/novaos-louder.conf} \
          --replace-quiet /usr/share/novaos/goontionary.txt ${../files/goontionary.txt} \
          --replace-quiet /usr/lib/rnnoise-ladspa ${pkgs.rnnoise-plugin}/lib/ladspa \
          --replace-quiet /usr/lib/ladspa ${pkgs.ladspaPlugins}/lib/ladspa
        patchShebangs $out/bin/${name}
        wrapProgram $out/bin/${name} \
          --prefix PATH : $out/bin:${lib.makeBinPath deps} \
          --prefix GI_TYPELIB_PATH : ${typelibs} \
          --set-default LADSPA_PATH ${pkgs.ladspaPlugins}/lib/ladspa
      '') scriptDeps
    )
    + ''
      # Review Focus 3: a ported script must not use /usr/local or /opt, which do not exist on NixOS.
      if grep -l -E '/usr/local/|/opt/' $out/bin/.*-wrapped; then
        echo "a script above still uses /usr/local or /opt" >&2
        exit 1
      fi
    ''
  );
in
{
  environment.systemPackages = [
    novaos-scripts
    (pkgs.makeDesktopItem {
      name = "nova-os-problem-report";
      desktopName = "Problem Report";
      comment = "Save what is going on to a report on the Desktop and a USB stick";
      exec = "${novaos-scripts}/bin/novaos-diagnose";
      icon = "dialog-information";
      categories = [ "System" ];
    })
    (pkgs.makeDesktopItem {
      name = "nova-os-windows-programs";
      desktopName = "Windows Programs";
      comment = "Open Windows programs (.exe and .msi) with Wine";
      exec = "${novaos-scripts}/bin/novaos-wine %f";
      icon = "wine";
      categories = [ "System" ];
      mimeTypes = [ "application/x-ms-dos-executable" "application/x-msi" "application/x-msdownload" "application/vnd.microsoft.portable-executable" ];
    })
    (pkgs.makeDesktopItem {
      name = "nova-os-goontionary";
      desktopName = "Goontionary";
      comment = "One random Goontionary entry (triple-tap Alt or the Copilot key)";
      exec = "${novaos-scripts}/bin/novaos-goontionary --menu";
      icon = "accessories-dictionary";
      categories = [ "Utility" ];
    })
  ];

  # brightnessctl's udev rule lets the video group change the backlight.
  services.udev.packages = [ pkgs.brightnessctl ];

  # Start-up sound once per boot as the desktop starts (auto-login, so no greeter plays it).
  environment.etc."xdg/autostart/novaos-startup-sound.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Nova OS start-up sound
    Exec=${novaos-scripts}/bin/novaos-startup-sound
    NoDisplay=true
  '';

  # Shutdown sound: a session helper delays shutdown through logind, at most 10 seconds.
  environment.etc."xdg/autostart/novaos-shutdown-sound.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Nova OS shutdown sound
    Exec=${novaos-scripts}/bin/novaos-shutdown-sound
    NoDisplay=true
  '';
  services.logind.settings.Login.InhibitDelayMaxSec = 10;

  # low-power-mode, game-mode and novaos-power-mode switch profiles through this daemon.
  services.power-profiles-daemon.enable = true;

  # Power that follows the work: frugal on battery, quiet fans for light work on the charger too,
  # full speed only under real load (novaos-power-mode watch). Settings can switch it off.
  systemd.services.novaos-power-mode = {
    description = "Nova OS power mode and load-following power profile";
    wantedBy = [ "multi-user.target" ];
    after = [ "power-profiles-daemon.service" ];
    wants = [ "power-profiles-daemon.service" ];
    serviceConfig = {
      ExecStart = "${novaos-scripts}/bin/novaos-power-mode watch";
      Restart = "always";
      RestartSec = 5;
    };
  };
  # Intel's thermal daemon keeps the CPU out of its fan-loud hot spots before the fans have to.
  services.thermald.enable = true;
  # The NMI watchdog wakes every CPU regularly for nothing a desktop needs.
  boot.kernel.sysctl."kernel.nmi_watchdog" = 0;

  # The battery charge limit chosen in Settings, put back at every start.
  systemd.services.novaos-charge-limit = {
    description = "Nova OS battery charge limit";
    wantedBy = [ "multi-user.target" ];
    serviceConfig = { Type = "oneshot"; ExecStart = "${novaos-scripts}/bin/novaos-settings-helper charge-limit apply"; };
  };

  # A user name change chosen in Settings, done at the next start before anyone signs in.
  systemd.services.nova-rename-user = {
    description = "Nova OS: rename the owner's account";
    wantedBy = [ "multi-user.target" ];
    before = [ "display-manager.service" "systemd-user-sessions.service" ];
    after = [ "local-fs.target" ];
    unitConfig.ConditionPathExists = "/etc/novaos/rename-user";
    serviceConfig = { Type = "oneshot"; ExecStart = "${novaos-scripts}/bin/novaos-settings-helper user-name apply"; };
  };

  # Stream deck: with an external keyboard or mouse in, the laptop keys and trackpad run actions.
  # Settings (Nova Settings, Stream deck & touchpad) turn it off; the service then does nothing.
  boot.kernelModules = [ "uinput" ];
  systemd.services.novaos-streamdeck = {
    description = "Nova OS stream deck and trackpad gestures";
    wantedBy = [ "multi-user.target" ];
    after = [ "systemd-logind.service" "systemd-udevd.service" ];
    serviceConfig = {
      ExecStart = "${novaos-scripts}/bin/novaos-streamdeck run";
      Restart = "always";
      RestartSec = 2;
      Nice = -5;
    };
  };

  # Triple-tap Alt or the Copilot key: a Goontionary entry. Double tap: Keyboard Shortcuts. Hold: Nova.
  systemd.services.novaos-copilot-key = {
    description = "Nova OS Copilot key and Alt triple tap";
    wantedBy = [ "multi-user.target" ];
    after = [ "systemd-logind.service" ];
    serviceConfig = {
      ExecStart = "${novaos-scripts}/bin/novaos-copilot-key";
      Restart = "always";
      RestartSec = 2;
      Nice = 5;
    };
  };

  # The Goontionary entry of the day, at the first sign-in each day (off in Nova Settings).
  environment.etc."xdg/autostart/novaos-goontionary.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Goontionary of the day
    Exec=${novaos-scripts}/bin/novaos-goontionary --daily
    NoDisplay=true
  '';

  # F1 to F12 shortcuts, chosen in Nova Settings, Bluetooth & devices, Function keys.
  environment.etc."xdg/autostart/novaos-fkeys.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Function keys
    Exec=${novaos-scripts}/bin/novaos-fkeys apply
    NoDisplay=true
  '';

  # Linda reads each notification: "app: title. text".
  environment.etc."xdg/autostart/novaos-notify-speak.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Read notifications aloud
    Exec=${novaos-scripts}/bin/novaos-notify-speak
    NoDisplay=true
  '';

  # Three-finger swipes (libinput-gestures), set in Nova Settings, Stream deck & touchpad.
  environment.etc."xdg/autostart/novaos-gestures.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Nova OS Gestures
    Exec=${novaos-scripts}/bin/novaos-gestures start
    NoDisplay=true
  '';

  # Soundboard: clips into the microphone too, all session (novaos-soundboard watch).
  environment.etc."xdg/autostart/novaos-soundboard.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Nova OS soundboard
    Exec=${novaos-scripts}/bin/novaos-soundboard watch
    NoDisplay=true
  '';

  # Activity log: records again after sign-in if it was left on.
  environment.etc."xdg/autostart/novaos-activity-log.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Nova OS activity log
    Exec=${novaos-scripts}/bin/novaos-activity-log resume
    NoDisplay=true
  '';

  # Clipboard history keeper (Super+V shows it).
  environment.etc."xdg/autostart/novaos-clipboard.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Nova OS clipboard history
    Exec=${novaos-scripts}/bin/clipboard-daemon
    NoDisplay=true
  '';

  # Crash watcher: every 30 minutes, a notification if programs crashed (systemd-coredump).
  systemd.user.services.novaos-crash-watcher = {
    description = "Nova OS crash watcher";
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${novaos-scripts}/bin/novaos-crash-watcher";
    };
  };
  systemd.user.timers.novaos-crash-watcher = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnBootSec = "5min";
      OnUnitActiveSec = "30min";
    };
  };

  # Daily wellness check (wellness-check.service and .timer).
  systemd.user.services.wellness-check = {
    description = "Nova OS daily wellness check";
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${novaos-scripts}/bin/wellness-check";
    };
  };
  systemd.user.timers.wellness-check = {
    description = "Daily wellness check timer for Nova OS";
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "daily";
      Persistent = true;
    };
  };

  # 99-gooner-camera.rules and 99-gooner-game-mode.rules, with wheel for Ubuntu's sudo group.
  security.polkit.extraConfig = ''
    // novaos-settings-helper: wheel may change its few root settings without a password.
    polkit.addRule(function(action, subject) {
      if (action.id == "org.freedesktop.policykit.exec" &&
          (action.lookup("program") == "${novaos-scripts}/bin/novaos-settings-helper" ||
           action.lookup("program") == "/run/current-system/sw/bin/novaos-settings-helper") &&
          subject.isInGroup("wheel") && subject.local && subject.active) {
        return polkit.Result.YES;
      }
    });
    // camera-toggle: wheel may load and unload the webcam driver without a password.
    polkit.addRule(function(action, subject) {
      if (action.id == "org.freedesktop.policykit.exec" &&
          action.lookup("program") == "${pkgs.kmod}/bin/modprobe" &&
          action.lookup("command_line").indexOf("uvcvideo") !== -1 &&
          subject.isInGroup("wheel")) {
        return polkit.Result.YES;
      }
    });
    // game-mode: wheel may stop and start these services without a password.
    polkit.addRule(function(action, subject) {
      var allowed = ["bluetooth", "cups", "avahi-daemon"];
      var unit = action.lookup("unit") || "";
      var verb = action.lookup("verb") || "";
      if (action.id == "org.freedesktop.systemd1.manage-units" &&
          subject.isInGroup("wheel") && (verb == "stop" || verb == "start")) {
        for (var i = 0; i < allowed.length; i++) {
          if (unit.indexOf(allowed[i]) === 0) { return polkit.Result.YES; }
        }
      }
    });
  '';
}
