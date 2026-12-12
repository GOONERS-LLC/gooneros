{ ... }:
{
  imports = [
    ../modules/desktop-mate.nix
    ../modules/audio.nix
    ../modules/linda.nix
    ../modules/piper.nix
    ../modules/speech.nix
    ../modules/novaos-scripts.nix
    ../modules/nova-tools.nix
    ../modules/keybindings.nix
    ../modules/nova-search.nix
    ../modules/apps.nix
    ../modules/look.nix
  ];

  networking.hostName = "spike-vm";
  nova.apps = [ "chrome" "claude" ];

  # The hand-run VM (build.vm): the desktop, Linda and the Piper server need more than 1 GB.
  virtualisation.vmVariant.virtualisation.memorySize = 2048;
  # Full HD in the hand-run VM window (QEMU's default is 1024x768).
  virtualisation.vmVariant.virtualisation.resolution = { x = 1920; y = 1080; };

  services.displayManager.autoLogin.user = "nova";

  # Throwaway test user for the spike VM only.
  users.users.nova = {
    isNormalUser = true;
    initialPassword = "nova";
    extraGroups = [ "wheel" "audio" "video" ];
  };

  system.stateVersion = "25.11";
}
