# Nova Overlay: a readable, searchable view of the focused app (AT-SPI), a website (WebKitGTK)
# or a game (tesseract OCR), spoken through Linda. Ctrl+Alt+A shows it.
# Python package from apps/nova-overlay; speech moved to linda-speak, screenshots to maim.
# Used as an app in apps-catalogue.nix: { pkgs, lib }: NixOS settings.
{ pkgs, lib }:
let
  linda-speak = pkgs.callPackage ../pkgs/linda-speak.nix { };

  nova-overlay = pkgs.python3Packages.buildPythonApplication {
    pname = "nova-overlay";
    version = "0.1.0";
    pyproject = true;
    src = ../apps/nova-overlay;
    build-system = [ pkgs.python3Packages.setuptools ];
    nativeBuildInputs = [ pkgs.wrapGAppsHook3 pkgs.gobject-introspection ];
    buildInputs = [ pkgs.gtk3 pkgs.glib pkgs.at-spi2-core pkgs.webkitgtk_4_1 ];
    dependencies = with pkgs.python3Packages; [ pygobject3 pyatspi ];
    # pyproject pins pygobject below 3.52; any 3.x works.
    pythonRelaxDeps = [ "pygobject" ];
    nativeCheckInputs = [ pkgs.python3Packages.pytestCheckHook ];
    preCheck = "export HOME=$TMPDIR";
    # These need a desktop session.
    disabledTestPaths = [ "tests/test_atspi_states.py" ];
    dontWrapGApps = true;
    preFixup = ''
      makeWrapperArgs+=("''${gappsWrapperArgs[@]}" --prefix PATH : ${lib.makeBinPath (with pkgs; [
        linda-speak speechd espeak-ng tesseract maim xdotool pulseaudio procps
      ])})
    '';
    pythonImportsCheck = [ "nova_overlay" "nova_overlay.normalize" ];
  };

  # Shows the overlay for the focused app, or starts the host when it is not running.
  hotkey = pkgs.writeShellApplication {
    name = "nova-overlay-hotkey";
    runtimeInputs = [ pkgs.coreutils pkgs.procps ];
    text = ''
      fifo="''${XDG_RUNTIME_DIR:-/tmp}/nova-overlay-fifo"
      if [ -p "$fifo" ] && pgrep -u "$(id -u)" -f 'bin/\.?nova-overlay' >/dev/null; then
        timeout 2 sh -c 'printf capture > "$1"' sh "$fifo" || true
        exit 0
      fi
      setsid ${nova-overlay}/bin/nova-overlay --startup >/dev/null 2>&1 &
    '';
  };
in
{
  environment.systemPackages = [ nova-overlay hotkey ];

  # Linda and the overlay read apps through the accessibility bus.
  services.gnome.at-spi2-core.enable = true;

  programs.dconf.profiles.user.databases = [{
    settings."org/mate/desktop/keybindings/nova-overlay" = {
      name = "Nova Overlay: read this app";
      action = "${hotkey}/bin/nova-overlay-hotkey";
      binding = "<Control><Alt>a";
    };
  }];

  # No autostart: Ctrl+Alt+A starts it. Nova Settings, Nova apps, can start it at sign-in.
}
