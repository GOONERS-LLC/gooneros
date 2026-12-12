# Nova Recorder: github.com/demon-of-fire/access-recorder on nixpkgs' Electron.
# Trimmed: the old PyQt app in src/, the Windows installer scripts and the 73 MB PyTorch model.
# Transcription runs whisper.cpp with the English tiny model in place of PyTorch Whisper,
# which would pull about 2 GB of torch for the same model size.
{ pkgs, lib, electronApp }:
let
  model = pkgs.fetchurl {
    url = "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-tiny.en.bin";
    sha256 = "921e4cf8686fdd993dcd081a5da5b6c365bfde1162e72b08d75ac75289920b1f";
  };

  # Same JSON as the old src/transcribe.py: {"text", "summary"} or {"error"}.
  transcribe = pkgs.writeShellApplication {
    name = "novacorder-transcribe";
    runtimeInputs = [ pkgs.ffmpeg-headless pkgs.whisper-cpp pkgs.jq pkgs.coreutils pkgs.gnused ];
    text = ''
      audio=''${1:?usage: novacorder-transcribe <audio file>}
      fail() { jq -n --arg e "$1" '{error: $e}'; exit 0; }
      [ -f "$audio" ] || fail "Audio file not found at: $audio"
      tmp=$(mktemp -d)
      trap 'rm -rf "$tmp"' EXIT
      ffmpeg -nostdin -loglevel error -i "$audio" -ar 16000 -ac 1 -c:a pcm_s16le "$tmp/in.wav" \
        || fail "Could not read the recording."
      whisper-cli -m ${model} -f "$tmp/in.wav" -nt -np -otxt -of "$tmp/out" >/dev/null 2>"$tmp/err" \
        || fail "Transcription failed: $(tail -n 3 "$tmp/err")"
      text=$(tr '\n' ' ' < "$tmp/out.txt" | sed 's/^ *//; s/ *$//')
      summary=$(printf '%s' "$text" | sed 's/\([.!?]\) /\1\n/g' | head -n 3 | tr '\n' ' ')
      jq -n --arg t "$text" --arg s "Summary:
      $summary" '{text: $t, summary: $s}'
    '';
  };
in
(electronApp {
  pname = "novacorder";
  displayName = "Nova Recorder";
  repo = "access-recorder";
  rev = "931098d97d6a093ca1820e49f83549171244dbf0";
  hash = "sha256-BjjGonwabMJdUs/Up2xZlyAyDSn1d8smZM2fCtVVVhQ=";
  comment = "Record audio with beats and transcribe it";
  categories = [ "AudioVideo" "Audio" "Recorder" ];
  icon = ../files/icons/novacorder.svg;
}).overrideAttrs (old: {
  postInstall = ''
    cd $out/share/novacorder
    rm -rf whisper_model src build.py build_all.py build_setup.py installer.iss requirements.txt \
      FINAL_NOTES.md IMPLEMENTATION_SUMMARY.md
    substituteInPlace renderer.js \
      --replace-fail 'const cmd = `py "''${transcribeScript}" "''${settings.ai_model}" "''${lastRec.filepath}"`;' \
                     'const cmd = `${transcribe}/bin/novacorder-transcribe "''${lastRec.filepath}"`;'
    # Recordings, history and settings go where Nova Recorder runs: ~/Music/Nova Recorder.
    wrapProgram $out/bin/novacorder \
      --run 'mkdir -p "$HOME/Music/Nova Recorder" && cd "$HOME/Music/Nova Recorder"'
  '';
})
