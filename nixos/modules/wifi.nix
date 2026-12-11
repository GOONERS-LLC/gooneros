{ pkgs, ... }:
# Wi-Fi on any card. The kernel picks the driver from each card's PCI ID by itself: rtw89 for
# Realtek (10ec:b852 is the RTL8852BE), iwlwifi for Intel, ath for Qualcomm. Nothing here names a card.
#
# The RTL8852BE fails to power up after PCIe power saving ("mac preinit fail, ret: -110"); it then
# never shows in NetworkManager. Nova OS turns that power saving off.
# Options for a module that is not loaded do nothing, so other computers are unaffected.
let
  revive = pkgs.writeShellApplication {
    name = "nova-wifi-revive";
    runtimeInputs = with pkgs; [ coreutils kmod util-linux networkmanager ];
    text = builtins.readFile ../scripts/nova-wifi-revive.sh;
    checkPhase = "";
  };
in
{
  boot.extraModprobeConfig = ''
    options rtw89_pci disable_aspm_l1=y disable_aspm_l1ss=y disable_clkreq=y
    options rtw89_core disable_ps_mode=y
  '';
  # NetworkManager's own Wi-Fi power saving drops the connection on some cards (2 = off).
  networking.networkmanager.wifi.powersave = false;
  # Each country's Wi-Fi channels and power limits, so 5 GHz networks show up.
  hardware.wirelessRegulatoryDatabase = true;

  # A card that failed to start (after a restart from Windows, or after sleep) is restarted, and
  # Wi-Fi is unblocked. The log: journalctl -u nova-wifi-revive
  environment.systemPackages = [ revive ];
  systemd.services.nova-wifi-revive = {
    description = "Start the Wi-Fi card, restarting it when it failed to start";
    wants = [ "NetworkManager.service" ];
    after = [ "NetworkManager.service" "systemd-udev-settle.service" "post-resume.target" ];
    wantedBy = [ "multi-user.target" "post-resume.target" ];
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${revive}/bin/nova-wifi-revive";
    };
  };
}
