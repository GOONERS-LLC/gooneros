{ pkgs, ... }:
{
  services.xserver.enable = true;
  services.xserver.desktopManager.mate.enable = true;
  services.xserver.displayManager.lightdm.enable = true;

  services.displayManager.defaultSession = "mate";
  # Each host names its own auto-login user (hosts/*.nix).
  services.displayManager.autoLogin.enable = true;

  # Not needed: the MATE manual and its viewer (Yelp brings a whole web engine), and the netbook panel.
  environment.mate.excludePackages = with pkgs; [ mate-user-guide yelp mate-netbook ];
}
