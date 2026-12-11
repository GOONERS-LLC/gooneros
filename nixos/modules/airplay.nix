# AirPlay: an iPhone or Mac shows its screen, or plays its sound, on the laptop (UxPlay),
# as airplay-receiver.service did on Ubuntu. It appears on the phone as "Nova".
# On or off: Nova Settings, Bluetooth & devices, AirPlay (the flag ~/.config/nova-os/airplay.off).
{ pkgs, ... }:
{
  environment.systemPackages = [ pkgs.uxplay ];

  # The phone finds the laptop through Bonjour (mDNS).
  services.avahi = {
    enable = true;
    nssmdns4 = true;
    publish = { enable = true; userServices = true; addresses = true; };
  };

  # UxPlay's legacy ports (-p): TCP 7000, 7001, 7100 and UDP 6000, 6001, 7011. mDNS is UDP 5353.
  networking.firewall.allowedTCPPorts = [ 7000 7001 7100 ];
  networking.firewall.allowedUDPPorts = [ 5353 6000 6001 7011 ];

  systemd.user.services.airplay-receiver = {
    description = "AirPlay receiver (UxPlay)";
    wantedBy = [ "graphical-session.target" ];
    partOf = [ "graphical-session.target" ];
    after = [ "graphical-session.target" "pipewire.service" ];
    unitConfig.ConditionPathExists = "!%h/.config/nova-os/airplay.off";
    serviceConfig = {
      # -nh: no "@hostname" after the name; -p: fixed ports for the firewall; -reg: remember
      # phones that were allowed once; -fs: the mirror fills the screen.
      ExecStart = "${pkgs.uxplay}/bin/uxplay -n Nova -nh -p -reg -fs";
      Restart = "on-failure";
      RestartSec = 10;
    };
  };
}
