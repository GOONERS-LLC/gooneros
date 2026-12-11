{ novaos-piper, ... }:
{
  # Speech Dispatcher with Alan (Piper) as the default voice. Linda speaks through it.
  # Setting `config` makes NixOS write only the files below into /etc/speech-dispatcher.
  services.speechd = {
    enable = true;

    # nixpkgs builds speechd with PipeWire and libao output only. "pulse" makes every module fail to start.
    config = ''
      LogLevel 3
      LogDir "default"
      DefaultLanguage "en"
      DefaultRate 0
      AudioOutputMethod "pipewire"
      AddModule "piper" "sd_generic" "piper.conf"
      AddModule "espeak-ng" "sd_espeak-ng" "espeak-ng.conf"
      DefaultModule "piper"
      Include "clients/*.conf"
    '';

    # Piper settings with store paths.
    modules.piper = ''
      GenericExecuteSynth "printf %s \'$DATA\' | ${novaos-piper}/bin/novaos-piper say $RATE"
      GenericCmdDependency "${novaos-piper}/bin/novaos-piper"
      GenericRateAdd 0
      GenericRateMultiply 1
      GenericRateForceInteger 1
      GenericLanguage "en" "en" "utf-8"
      GenericLanguage "en-GB" "en" "utf-8"
      AddVoice "en" "MALE1" "alan-medium"
      AddVoice "en-GB" "MALE1" "alan-medium"
      DefaultVoice "alan-medium"
    '';

    # eSpeak stays as a fallback module, with its stock settings.
    modules.espeak-ng = "";
  };
}
