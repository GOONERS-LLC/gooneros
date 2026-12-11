# Claude Desktop from Anthropic's own Linux build (the .deb in their apt repository).
# Unfree. Update: new version and SHA256 from
#   https://downloads.claude.ai/claude-desktop/apt/stable/dists/stable/main/binary-amd64/Packages
{ lib, stdenv, fetchurl, dpkg, autoPatchelfHook, makeWrapper, wrapGAppsHook3
, alsa-lib, at-spi2-atk, at-spi2-core, cairo, cups, dbus, expat, glib, gtk3, libdrm, libgbm
, libnotify, libsecret, libuuid, libxkbcommon, nspr, nss, pango, pipewire, systemd, libGL
, vulkan-loader, xdg-utils, xorg, libseccomp, libcap_ng }:
stdenv.mkDerivation rec {
  pname = "claude-desktop";
  version = "18.35363.2";

  src = fetchurl {
    url = "https://downloads.claude.ai/claude-desktop/apt/stable/pool/main/c/claude-desktop/claude-desktop_${version}_amd64.deb";
    sha256 = "524f1235f3d5b49bcd7351569def75c5744155d81db4f1c2d05c42e94f40ea40";
  };

  nativeBuildInputs = [ dpkg autoPatchelfHook makeWrapper wrapGAppsHook3 ];
  buildInputs = [
    alsa-lib at-spi2-atk at-spi2-core cairo cups dbus expat glib gtk3 libdrm libgbm libnotify
    libsecret libuuid libxkbcommon nspr nss pango pipewire systemd
    libseccomp libcap_ng  # virtiofsd, for Claude's VM features
    xorg.libX11 xorg.libXcomposite xorg.libXdamage xorg.libXext xorg.libXfixes xorg.libXrandr
    xorg.libXtst xorg.libxcb xorg.libxshmfence
  ];
  dontWrapGApps = true;

  # The .deb marks chrome-sandbox setuid. The Nix build sandbox refuses setuid, so tar
  # (through dpkg-deb) failed with exit 2. ar plus tar skips that one file instead.
  unpackPhase = ''
    ar x $src
    tar -xf data.tar.* --no-same-owner --no-same-permissions \
      --exclude=./usr/lib/claude-desktop/chrome-sandbox
  '';

  installPhase = ''
    mkdir -p $out
    cp -r usr/lib usr/share $out/
    # Without chrome-sandbox (setuid root, impossible in the store), Electron uses
    # user namespaces, which NixOS allows, as its sandbox.
    makeWrapper $out/lib/claude-desktop/claude-desktop $out/bin/claude-desktop \
      "''${gappsWrapperArgs[@]}" \
      --prefix LD_LIBRARY_PATH : ${lib.makeLibraryPath [ libGL vulkan-loader systemd ]} \
      --prefix PATH : ${lib.makeBinPath [ xdg-utils ]} \
      --add-flags "--force-renderer-accessibility"
    substituteInPlace $out/share/applications/com.anthropic.Claude.desktop \
      --replace-quiet /usr/bin/claude-desktop $out/bin/claude-desktop
  '';

  meta = {
    description = "Claude Desktop, Anthropic's app for Claude";
    homepage = "https://claude.ai";
    license = lib.licenses.unfree;
    platforms = [ "x86_64-linux" ];
    mainProgram = "claude-desktop";
  };
}
