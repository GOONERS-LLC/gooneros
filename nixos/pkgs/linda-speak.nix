# linda-speak: say text through Linda, Nova OS's screen reader.
#
# Linda answers the D-Bus calls scripts make to Orca (linuxPlatform/speakService.py in Linda):
# PresentMessage queues the text after what Linda is saying, in Linda's own voice, so apps and
# Linda never talk over each other. When Linda is not running (the Nova stick before it starts,
# or Linda turned off), the text goes to speech-dispatcher instead.
#
#   linda-speak [-w] [--] text...   speak (-w waits, only when speech-dispatcher speaks)
#   echo text | linda-speak          speak standard input
#   linda-speak --stop               stop speech now
#
# spd-say's -e, -P, -r, -o and -y options are accepted and ignored, so old calls keep working.
{ writeShellApplication, glib, speechd, procps, coreutils, gnugrep }:
writeShellApplication {
  name = "linda-speak";
  runtimeInputs = [ glib speechd procps coreutils gnugrep ];
  text = ''
    wait=() stop="" args=()
    while [ $# -gt 0 ]; do
      case "$1" in
        -w|--wait) wait=(-w) ;;
        -S|--stop) stop=1 ;;
        -e|--pipe-mode) ;;
        -P|-r|-o|-y|-i|-p|-t|-l) shift ;;
        --) shift; args+=("$@"); break ;;
        *) args+=("$1") ;;
      esac
      shift
    done
    text="''${args[*]:-}"
    if [ -z "$text" ] && [ -z "$stop" ] && [ ! -t 0 ]; then
      text=$(cat)
    fi

    # Linda has the Orca name on the session bus only while it runs.
    linda_on() {
      pgrep -u "$(id -u)" -f linda >/dev/null 2>&1 &&
        gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
          --method org.freedesktop.DBus.NameHasOwner org.gnome.Orca.Service 2>/dev/null | grep -q true
    }

    if [ -n "$stop" ]; then
      if linda_on; then
        gdbus call --session --dest org.gnome.Orca1.Service \
          --object-path /org/gnome/Orca1/Service/SpeechManager \
          --method org.gnome.Orca1.SpeechManager.InterruptSpeech false >/dev/null 2>&1 || true
      fi
      spd-say -S >/dev/null 2>&1 || true
      exit 0
    fi
    [ -n "$text" ] || exit 0

    if linda_on && gdbus call --session --dest org.gnome.Orca.Service \
        --object-path /org/gnome/Orca/Service --method org.gnome.Orca.Service.PresentMessage \
        "$text" >/dev/null 2>&1; then
      exit 0
    fi
    exec spd-say "''${wait[@]}" -- "$text"
  '';
}
