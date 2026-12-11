# A demon-of-fire Electron app with no npm runtime dependencies: its files run on nixpkgs' Electron.
# --force-renderer-accessibility: the page goes to AT-SPI, so Linda reads it.
{ lib, stdenvNoCC, fetchFromGitHub, electron, makeWrapper, makeDesktopItem, copyDesktopItems }:
{ pname, displayName, repo, rev, hash, comment, categories, mimeTypes ? [ ], icon }:
stdenvNoCC.mkDerivation {
  inherit pname;
  version = builtins.substring 0 7 rev;
  src = fetchFromGitHub { owner = "demon-of-fire"; inherit repo rev hash; };

  nativeBuildInputs = [ makeWrapper copyDesktopItems ];
  dontBuild = true;

  installPhase = ''
    runHook preInstall
    mkdir -p $out/share/${pname}
    cp -r . $out/share/${pname}/
    makeWrapper ${electron}/bin/electron $out/bin/${pname} \
      --add-flags $out/share/${pname} \
      --add-flags --force-renderer-accessibility \
      --set ELECTRON_ENABLE_ACCESSIBILITY 1 \
      --set ELECTRON_DISABLE_SECURITY_WARNINGS 1
    install -Dm644 ${icon} $out/share/icons/hicolor/scalable/apps/${pname}.svg
    runHook postInstall
  '';

  desktopItems = [
    (makeDesktopItem {
      name = pname;
      desktopName = displayName;
      inherit comment categories mimeTypes;
      exec = "${pname} %F";
      icon = pname;
    })
  ];

  meta = { description = comment; mainProgram = pname; platforms = lib.platforms.linux; };
}
