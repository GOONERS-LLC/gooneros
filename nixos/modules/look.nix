{ config, pkgs, lib, ... }:
let
  wallpaper = ../files/wallpapers/default-wallpaper.png;

  # Nova OS theme: Yaru-dark with black backgrounds, as novaos-user-defaults.sh set on Ubuntu.
  # Built once into the store, so every user gets it with no per-user gtk.css.
  blackCss = ''

    /* Nova OS black theme: backgrounds go to black, text and accents stay as Yaru-dark has them. */
    @define-color window_bg_color #000000;
    @define-color view_bg_color #000000;
    @define-color headerbar_bg_color #000000;
    @define-color headerbar_backdrop_color #000000;
    @define-color sidebar_bg_color #0a0a0a;
    @define-color secondary_sidebar_bg_color #000000;
    @define-color card_bg_color #0d0d0d;
    @define-color dialog_bg_color #000000;
    @define-color popover_bg_color #0d0d0d;
    @define-color theme_bg_color #000000;
    @define-color theme_base_color #000000;
    @define-color bg_color #000000;
    @define-color base_color #000000;
    @define-color content_view_bg #000000;
    headerbar, .titlebar { background-color: #000000; background-image: none; box-shadow: none; }
  '';
  theme = pkgs.runCommand "novaos-theme" { } ''
    yaru=${pkgs.yaru-theme}/share/themes/Yaru-dark
    t=$out/share/themes/NovaOS
    mkdir -p $t
    for d in $yaru/*; do
      [ "$(basename $d)" = gtk-3.0 ] || ln -s $d $t/
    done
    mkdir $t/gtk-3.0
    for f in $yaru/gtk-3.0/*; do
      [ "$(basename $f)" = gtk.css ] || ln -s $f $t/gtk-3.0/
    done
    cat $yaru/gtk-3.0/gtk.css > $t/gtk-3.0/gtk.css
    cat >> $t/gtk-3.0/gtk.css <<'CSS'
    ${blackCss}
    CSS
    sed -i 's/^Name=.*/Name=NovaOS/' $t/index.theme 2>/dev/null || true
  '';

  # The Nova OS boot screen (files/plymouth/nova-os), as a Plymouth theme.
  bootTheme = pkgs.runCommand "nova-os-plymouth" { } ''
    t=$out/share/plymouth/themes/nova-os
    mkdir -p $t
    cp ${../files/plymouth/nova-os}/* $t/
    substituteInPlace $t/nova-os.plymouth --replace-fail @out@ $out
  '';

  # The boot menu (GRUB): files/grub/nova-os, drawn by tools/make-grub-theme.py, plus the
  # two fonts theme.txt names ("DejaVu Sans Bold 130", "DejaVu Sans Regular 30"), limited to
  # Latin, arrows and the dot so they stay small.
  grubTheme = pkgs.runCommand "nova-os-grub-theme" { nativeBuildInputs = [ pkgs.grub2 ]; } ''
    mkdir -p $out
    cp -r ${../files/grub/nova-os}/. $out/
    chmod -R u+w $out
    ranges="-r 0x20-0x7E,0xA0-0xFF,0x2022-0x2022,0x2190-0x2193,0x25B2-0x25B2,0x25BC-0x25BC"
    grub-mkfont -s 130 $ranges -o $out/dejavu-bold-130.pf2 ${pkgs.dejavu_fonts}/share/fonts/truetype/DejaVuSans-Bold.ttf
    grub-mkfont -s 30 $ranges -o $out/dejavu-30.pf2 ${pkgs.dejavu_fonts}/share/fonts/truetype/DejaVuSans.ttf
  '';

  black = { type = "color"; color = "rgb(0,0,0)"; };
  int = lib.gvariant.mkInt32;
  has = id: builtins.elem id (config.nova.apps or [ ]);  # the Setup stick has no app list
  onStick = !(builtins.hasAttr "apps" (config.nova or { }));

  # The panels, as Nova OS had them on Ubuntu: a top bar (menus left, clock and status icons
  # right) and a dock at the bottom that shows open apps. Win+T or Win+B moves to the panels.
  apps = "/run/current-system/sw/share/applications";
  dockApps = lib.filter (a: a != null) [
    (if has "chrome" then "google-chrome.desktop" else null)
    "caja-browser.desktop"
    "mate-terminal.desktop"
    (if has "spotify" then "spotify.desktop" else null)
    (if has "discord" then "discord.desktop" else null)
    (if has "nova" then "nova.desktop" else null)
    (if has "steam" then "steam.desktop" else null)
    (if onStick then null else "nova-settings.desktop")  # Settings is not on the stick
  ];
  launcherId = n: "dock-app-${toString n}";
  launchers = lib.listToAttrs (lib.imap0 (n: desktop: {
    name = "org/mate/panel/objects/${launcherId n}";
    value = {
      object-type = "launcher";
      toplevel-id = "dock";
      position = int (n * 10);
      panel-right-stick = false;
      locked = true;
      launcher-location = "${apps}/${desktop}";
    };
  }) dockApps);
  applet = toplevel: position: right: iid: {
    object-type = "applet";
    toplevel-id = toplevel;
    position = int position;
    panel-right-stick = right;
    locked = true;
    applet-iid = iid;
  };
  panels = {
    "org/mate/panel/general" = {
      toplevel-id-list = [ "top" "dock" ];
      object-id-list = [ "menu-bar" "clock" "notification-area" "show-desktop" "dock-separator" "window-list" ]
        ++ lib.imap0 (n: _: launcherId n) dockApps;
    };
    "org/mate/panel/toplevels/top" = {
      name = "Top bar";
      orientation = "top";
      size = int 28;
      expand = true;
      screen = int 0;
    };
    "org/mate/panel/toplevels/dock" = {
      name = "Dock";
      orientation = "bottom";
      size = int 52;
      expand = false;
      x-centered = true;
      # A panel that does not fill the width floats at y = 0 (the top edge) unless it is pinned to
      # the bottom: the dock sat on top of the top bar.
      y = int 0;
      y-bottom = int 0;
      # Always on screen: hidden behind a 1-pixel edge it looked missing.
      auto-hide = false;
      screen = int 0;
    };
    "org/mate/panel/objects/menu-bar" = {
      object-type = "menu-bar";
      toplevel-id = "top";
      position = int 0;
      panel-right-stick = false;
      locked = true;
    };
    "org/mate/panel/objects/clock" = applet "top" 0 true "ClockAppletFactory::ClockApplet";
    "org/mate/panel/objects/notification-area" = applet "top" 10 true "NotificationAreaAppletFactory::NotificationArea";
    "org/mate/panel/objects/show-desktop" = applet "top" 20 true "WnckletFactory::ShowDesktopApplet";
    "org/mate/panel/objects/dock-separator" = {
      object-type = "separator";
      toplevel-id = "dock";
      position = int 900;
      panel-right-stick = false;
      locked = true;
    };
    "org/mate/panel/objects/window-list" = applet "dock" 910 false "WnckletFactory::WindowListApplet";
    # The clock as GNOME's top bar shows it: weekday, date and time.
    "org/mate/panel/objects/clock/prefs" = {
      format = "24-hour";
      show-date = true;
      show-weather = false;
      show-temperature = false;
    };
  };
in
{
  # The name in the boot menu, /etc/os-release and About this device.
  system.nixos.distroName = "Nova OS";

  # The boot menu: the Nova OS theme in 4K (the panel's own mode when it has no 4K), and a rising
  # three-note tune when it appears, so a blind user knows it is waiting.
  # After NixOS writes grub.cfg, files/grub/tidy-grub-cfg.py puts the entries in order (Nova OS,
  # Windows, Older versions, Firmware) and gives them short names.
  boot.loader.grub = {
    theme = grubTheme;
    gfxmodeEfi = "1920x1200,1920x1080,auto";  # the laptop panel; GRUB cannot go higher than it
    splashImage = null;
    extraConfig = ''
      play 600 523 1 659 1 784 2
    '';
    extraEntries = ''
      menuentry "Firmware" --class efi {
        fwsetup
      }
    '';
    extraInstallCommands = ''
      if [ -f /boot/grub/grub.cfg ]; then
        ${pkgs.python3}/bin/python3 ${../files/grub/tidy-grub-cfg.py} /boot/grub/grub.cfg
      fi
    '';
  };

  # A quiet boot: the Nova OS boot screen in place of kernel messages.
  boot.plymouth = {
    enable = true;
    themePackages = [ bootTheme ];
    theme = "nova-os";
  };
  # The graphics driver starts in the initrd, before the boot screen. Without it the boot screen
  # began on the firmware's plain framebuffer and froze on one frame when the real driver took
  # over. A driver for a GPU the computer lacks loads and does nothing. Nvidia stays on the plain one.
  boot.initrd.kernelModules = [ "i915" "amdgpu" ];
  boot.consoleLogLevel = lib.mkDefault 3;
  boot.kernelParams = [ "quiet" "splash" "rd.udev.log_level=3" ];

  # gnome-themes-extra has HighContrast, for the colour filters and the high contrast profile.
  environment.systemPackages = [ theme pkgs.yaru-theme pkgs.gnome-themes-extra pkgs.xdotool pkgs.xclip ];
  # Fonts: English only. The default set adds Chinese, Japanese and Korean (Noto CJK, about
  # 280 MB) and Unifont; Nova OS keeps DejaVu, Liberation (Word-compatible) and emoji.
  fonts.enableDefaultPackages = false;
  fonts.packages = [ pkgs.ubuntu-classic pkgs.dejavu_fonts pkgs.liberation_ttf pkgs.noto-fonts-color-emoji ];
  # Wi-Fi in the top bar's status icons.
  # As a classic status icon: MATE's notification area may not show nm-applet's "indicator" mode
  # (the NixOS default), which left no Wi-Fi icon at all.
  programs.nm-applet = { enable = true; indicator = false; };

  programs.dconf.profiles.user.databases = [
    {
      settings = {
        "org/mate/desktop/interface" = {
          gtk-theme = "NovaOS";
          icon-theme = "Yaru";
          font-name = "Ubuntu 11";
        };
        "org/mate/marco/general".theme = "Yaru-dark";
        "org/mate/desktop/background" = {
          picture-filename = "${wallpaper}";
          picture-options = "zoom";
        };
        # Large cursor, as on Ubuntu (XCURSOR_SIZE=100).
        "org/mate/peripherals-mouse" = {
          cursor-theme = "Yaru";
          cursor-size = lib.gvariant.mkInt32 100;
        };
        # Both MATE panels black. The panels otherwise take the theme's grey.
        "org/mate/panel/toplevels/top/background" = black;
        "org/mate/panel/toplevels/dock/background" = black;
        # Windows' title bar buttons on the right, and a font size that reads well.
        # Mate Power Manager never lowers the screen on battery by itself (it capped brightness).
        "org/mate/power-manager" = {
          backlight-battery-reduce = false;
          idle-dim-battery = false;
          brightness-ac = 100.0;
        };
        "org/mate/marco/general".button-layout = "menu:minimize,maximize,close";
      } // panels // launchers;
    }
  ];

  environment.sessionVariables = {
    XCURSOR_THEME = "Yaru";
    XCURSOR_SIZE = "100";
  };
}
