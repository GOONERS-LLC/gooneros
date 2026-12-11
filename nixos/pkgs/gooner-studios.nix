# Nova Studio: github.com/demon-of-fire/accessable-studio (rev 0d5f395) in apps/gooner-studios,
# on nixpkgs' Electron. Trimmed: sharp and fluent-ffmpeg (never required by the code),
# electron-builder and the Windows launcher, Unity page and icon script.
# npm packages come from package-lock.json hashes (importNpmLock), so no npmDepsHash to keep.
{ lib, buildNpmPackage, importNpmLock, electron, ffmpeg, makeWrapper, makeDesktopItem, copyDesktopItems }:
buildNpmPackage {
  pname = "gooner-studios";
  version = "3.5.0";
  src = ../apps/gooner-studios;

  npmDeps = importNpmLock { npmRoot = ../apps/gooner-studios; };
  npmConfigHook = importNpmLock.npmConfigHook;
  dontNpmBuild = true;
  env.ELECTRON_SKIP_BINARY_DOWNLOAD = "1";

  nativeBuildInputs = [ makeWrapper copyDesktopItems ];

  installPhase = ''
    runHook preInstall
    mkdir -p $out/share/gooner-studios
    cp -r main.js preload.js src package.json node_modules $out/share/gooner-studios/
    makeWrapper ${electron}/bin/electron $out/bin/gooner-studios \
      --add-flags $out/share/gooner-studios \
      --add-flags --force-renderer-accessibility \
      --set ELECTRON_ENABLE_ACCESSIBILITY 1 \
      --set ELECTRON_DISABLE_SECURITY_WARNINGS 1 \
      --prefix PATH : ${lib.makeBinPath [ ffmpeg ]}
    install -Dm644 ${../files/icons/gooner-studios.svg} $out/share/icons/hicolor/scalable/apps/gooner-studios.svg
    runHook postInstall
  '';

  desktopItems = [
    (makeDesktopItem {
      name = "gooner-studios";
      desktopName = "Nova Studio";
      genericName = "Video and Photo Editor";
      comment = "Accessible video editor, photo editor and file converter";
      categories = [ "AudioVideo" "Video" "Graphics" ];
      exec = "gooner-studios %F";
      icon = "gooner-studios";
    })
  ];

  meta = { mainProgram = "gooner-studios"; platforms = lib.platforms.linux; };
}
