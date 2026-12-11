{ pkgs, ... }:
let
  # piper-tts is a Python application in nixpkgs; expose its module to our own interpreter.
  # Training, alignment and Japanese extras are off: they pull in torch and are not needed.
  piperLib = pkgs.piper-tts.override {
    withTrain = false;
    withAlignment = false;
    withJapanese = false;
    withHTTP = false;
  };
  python = pkgs.python3.withPackages (ps: [
    (ps.toPythonModule piperLib)
    ps.onnxruntime
    ps.pathvalidate
  ]);

  voiceBase = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_GB/alan/medium";
  voiceModel = pkgs.fetchurl {
    url = "${voiceBase}/en_GB-alan-medium.onnx";
    # Hugging Face serves a different build than the Ubuntu laptop has; compare by ear in Task 5.
    hash = "sha256-FJmE/wrttT2dWgBR9c5dBTK8pSN9eo8W7GJNTZiQTdE=";
  };
  voiceConfig = pkgs.fetchurl {
    url = "${voiceBase}/en_GB-alan-medium.onnx.json";
    # Hugging Face serves a newer config than the one installed on the Ubuntu laptop.
    hash = "sha256-cDHmmnjFNBAj3pkWZBV3BKvFwuHoBozfDpHHM4/P5oU=";
  };
  # Piper looks for the config next to the model, named model + ".json".
  voice = pkgs.runCommand "piper-voice-alan" { } ''
    mkdir -p $out
    ln -s ${voiceModel} $out/en_GB-alan-medium.onnx
    ln -s ${voiceConfig} $out/en_GB-alan-medium.onnx.json
  '';

  # novaos-piper {serve|say <rate>}: the speech server and the Speech Dispatcher client.
  novaos-piper = pkgs.runCommand "novaos-piper" { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
    install -Dm755 ${../pkgs/novaos-piper.sh} $out/bin/novaos-piper
    patchShebangs $out/bin/novaos-piper
    wrapProgram $out/bin/novaos-piper \
      --set NOVAOS_PIPER_PYTHON ${python}/bin/python \
      --set NOVAOS_PIPER_BIN ${piperLib}/bin/piper \
      --set NOVAOS_PIPER_DIR ${voice} \
      --prefix PATH : ${pkgs.lib.makeBinPath [ python pkgs.pipewire pkgs.alsa-utils pkgs.gawk pkgs.coreutils ]}
  '';

  probe = pkgs.writeShellScriptBin "piper-probe" ''
    exec ${python}/bin/python ${./piper-probe.py} "$@"
  '';
in
{
  environment.systemPackages = [ novaos-piper probe ];
  _module.args.novaos-piper = novaos-piper;

  # Same socket location as novaos-piper: $XDG_RUNTIME_DIR/novaos-piper.sock
  environment.sessionVariables.NOVAOS_PIPER_SOCK = "\${XDG_RUNTIME_DIR}/novaos-piper.sock";

  systemd.user.services.piper-server = {
    description = "Piper speech server (Alan)";
    wantedBy = [ "default.target" ];
    serviceConfig = {
      ExecStart = "${novaos-piper}/bin/novaos-piper serve";
      Restart = "on-failure";
    };
  };
}
