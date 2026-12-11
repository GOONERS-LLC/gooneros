# Clipboard History: the native clipboard manager (Rust, egui), from "clipboard development".
# Gives the clipboard-history window and the ch command.
{ lib, rustPlatform, pkg-config, gtk3, xdotool, libayatana-appindicator, dbus, openssl
, libxkbcommon, libGL, wayland, xorg, makeWrapper }:
rustPlatform.buildRustPackage {
  pname = "clipboard-history";
  version = "0.1.0";
  src = ../apps/clipboard-history;
  cargoLock.lockFile = ../apps/clipboard-history/Cargo.lock;

  nativeBuildInputs = [ pkg-config makeWrapper ];
  buildInputs = [ gtk3 xdotool libayatana-appindicator dbus openssl libxkbcommon xorg.libX11 xorg.libXtst ];

  # egui opens its window through these at run time.
  postFixup = ''
    for bin in $out/bin/*; do
      wrapProgram $bin --prefix LD_LIBRARY_PATH : ${lib.makeLibraryPath [
        libGL libxkbcommon wayland libayatana-appindicator
        xorg.libX11 xorg.libXcursor xorg.libXi xorg.libXrandr
      ]}
    done
    install -Dm644 ${../apps/clipboard-history/clipboard-history.svg} $out/share/icons/hicolor/scalable/apps/clipboard-history.svg
    install -Dm644 ${./clipboard-history.desktop} $out/share/applications/clipboard-history.desktop
  '';

  meta = {
    description = "Clipboard history with search, pinning and encryption";
    platforms = [ "x86_64-linux" ];
    mainProgram = "clipboard-history";
  };
}
