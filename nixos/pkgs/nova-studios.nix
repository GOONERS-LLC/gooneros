# Nova Studio: github.com/demon-of-fire/accessable-studio (rev 0d5f395) in apps/nova-studios,
# on nixpkgs' Electron. Trimmed: sharp and fluent-ffmpeg (never required by the code),
# electron-builder and the Windows launcher, Unity page and icon script.
# npm packages come from package-lock.json hashes (importNpmLock), so no npmDepsHash to keep.
{ lib, buildNpmPackage, importNpmLock, electron, ffmpeg, makeWrapper, makeDesktopItem, copyDesktopItems }:
buildNpmPackage {
  pname = "nova-studios";
  version = "3.5.0";
  src = ../apps/nova-studios;

  npmDeps = importNpmLock { npmRoot = ../apps/nova-studios; };
  npmConfigHook = importNpmLock.npmConfigHook;
  dontNpmBuild = true;
  env.ELECTRON_SKIP_BINARY_DOWNLOAD = "1";

  nativeBuildInputs = [ makeWrapper copyDesktopItems ];

  installPhase = ''
    runHook preInstall
    mkdir -p $out/share/nova-studios
    cp -r main.js preload.js src package.json node_modules $out/share/nova-studios/
    makeWrapper ${electron}/bin/electron $out/bin/nova-studios \
      --add-flags $out/share/nova-studios \
      --add-flags --force-renderer-accessibility \
      --set ELECTRON_ENABLE_ACCESSIBILITY 1 \
      --set ELECTRON_DISABLE_SECURITY_WARNINGS 1 \
      --prefix PATH : ${lib.makeBinPath [ ffmpeg ]}
    install -Dm644 ${../files/icons/nova-studios.svg} $out/share/icons/hicolor/scalable/apps/nova-studios.svg
    runHook postInstall
  '';

  desktopItems = [
    (makeDesktopItem {
      name = "nova-studios";
      desktopName = "Nova Studio";
      genericName = "Video and Photo Editor";
      comment = "Accessible video editor, photo editor and file converter";
      categories = [ "AudioVideo" "Video" "Graphics" ];
      exec = "nova-studios %F";
      icon = "nova-studios";
    })
  ];

  meta = { mainProgram = "nova-studios"; platforms = lib.platforms.linux; };
}
