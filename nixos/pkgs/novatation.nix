# Nova Dictation: offline dictation. Hold the hotkey, speak, release, and Whisper's text is typed into
# the app in front. Qt 6 and X11 (XTest), so it works on MATE as it is.
{ lib, stdenv, cmake, pkg-config, qt6, xorg, fetchFromGitHub }:
let
  # CMakeLists.txt fetches whisper.cpp v1.9.2 at configure time; Nix builds offline, so it is
  # fetched here and handed to CMake.
  whisper-src = fetchFromGitHub {
    owner = "ggml-org";
    repo = "whisper.cpp";
    rev = "v1.9.2";
    hash = "sha256-tW3UkERd/4PLpjSObBkZVqJPzue70oGeLDNiQDTDwSU=";
  };
in
stdenv.mkDerivation {
  pname = "novatation";
  version = "1.0.0";
  src = ../apps/novatation;

  nativeBuildInputs = [ cmake pkg-config qt6.wrapQtAppsHook ];
  buildInputs = [ qt6.qtbase qt6.qtmultimedia xorg.libX11 xorg.libXtst ];

  cmakeFlags = [
    "-DFETCHCONTENT_SOURCE_DIR_WHISPERCPP=${whisper-src}"
    "-DFETCHCONTENT_FULLY_DISCONNECTED=ON"
    "-DGGML_NATIVE=OFF"  # runs on any x86-64 CPU, not only the build machine's
  ];

  installPhase = ''
    runHook preInstall
    install -Dm755 novatation $out/bin/novatation
    for icon in $src/resources/*.png $src/resources/*.svg; do
      [ -e "$icon" ] && install -Dm644 "$icon" $out/share/icons/hicolor/256x256/apps/novatation.''${icon##*.}
    done
    install -Dm644 ${./novatation.desktop} $out/share/applications/novatation.desktop
    runHook postInstall
  '';

  meta = {
    description = "Offline dictation with Whisper";
    platforms = [ "x86_64-linux" ];
    mainProgram = "novatation";
  };
}
