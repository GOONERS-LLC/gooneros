{ ... }:
# Wi-Fi on any card. The kernel picks the driver from each card's PCI ID by itself: rtw89 for
# Realtek (10ec:b852 is the RTL8852BE), iwlwifi for Intel, ath for Qualcomm. Nothing here names a card.
#
# The RTL8852BE fails to power up after PCIe power saving ("mac preinit fail, ret: -110"); it then
# never shows in NetworkManager. Nova OS turns that power saving off.
# Options for a module that is not loaded do nothing, so other computers are unaffected.
{
  boot.extraModprobeConfig = ''
    options rtw89_pci disable_aspm_l1=y disable_aspm_l1ss=y disable_clkreq=y
    options rtw89_core disable_ps_mode=y
  '';
  # NetworkManager's own Wi-Fi power saving drops the connection on some cards (2 = off).
  networking.networkmanager.wifi.powersave = false;
}
