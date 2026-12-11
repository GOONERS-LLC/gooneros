{ lib, pkgs, ... }:
{
  # Google Chrome, the owner's browser. Installed as the "chrome" app (apps-catalogue.nix),
  # which also allows its unfree licence.
  # --force-renderer-accessibility: Chrome sends web pages to AT-SPI, so Linda reads them.
  # libva picks the GPU's own video driver (Intel or AMD), see hosts/laptop.nix.
  environment.systemPackages = [
    # Video decoding on the GPU (VA-API): YouTube uses 30 to 50% less power.
    (pkgs.google-chrome.override {
      commandLineArgs = "--force-renderer-accessibility "
        + "--enable-features=AcceleratedVideoDecodeLinuxGL,AcceleratedVideoDecodeLinuxZeroCopyGL,VaapiVideoDecoder,VaapiIgnoreDriverChecks";
    })
  ];

  # Links, web pages and Nova Search's Google results open in Chrome.
  xdg.mime.defaultApplications = lib.genAttrs [
    "text/html"
    "x-scheme-handler/http"
    "x-scheme-handler/https"
    "x-scheme-handler/about"
    "x-scheme-handler/unknown"
  ] (_: "google-chrome.desktop");
}
