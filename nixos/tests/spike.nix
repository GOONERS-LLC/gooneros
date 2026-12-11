{ inputs }:
{
  name = "spike";

  node.specialArgs = { inherit inputs; };

  # browser.nix sets nixpkgs.config (unfree Chrome), so the node builds its own package set.
  node.pkgsReadOnly = false;

  nodes.machine = { pkgs, ... }: {
    imports = [ ../hosts/spike-vm.nix ];

    # The full desktop plus Linda and the Piper server (about 450 MB) needs more than the default 1 GB.
    virtualisation.memorySize = 3072;  # Claude Desktop needs room beside Linda and Piper

    # wpctl reads the volume for the script checks.
    environment.systemPackages = [ pkgs.wireplumber ];

    # A virtual sound card, so the normal audio path is tested.
    # Without one, mate-settings-daemon aborts in libmatemixer (no-audio case, tracked separately).
    virtualisation.qemu.options = [
      "-audiodev" "none,id=snd0"
      "-device" "intel-hda"
      "-device" "hda-duplex,audiodev=snd0"
    ];
  };

  testScript = ''
    machine.wait_for_unit("multi-user.target")
    machine.wait_for_x()
    machine.wait_for_unit("display-manager.service")

    # Task 3: Linda and linda-keyd
    machine.wait_for_unit("linda-keyd.service")
    machine.wait_until_succeeds("pgrep -u goon -f linda", timeout=120)

    # Review Focus 3: with linda-keyd stopped, logins and the session still work.
    machine.systemctl("stop linda-keyd.service")
    machine.succeed("loginctl list-sessions")

    # Task 4: Piper Alan server answers with audio.
    user = "su - goon -c 'export XDG_RUNTIME_DIR=/run/user/1000 NOVAOS_PIPER_SOCK=/run/user/1000/novaos-piper.sock; %s'"
    machine.wait_until_succeeds(user % "test -S /run/user/1000/novaos-piper.sock", timeout=120)
    audio = int(machine.succeed(user % "piper-probe test").strip())
    assert audio > 10000, f"Piper returned only {audio} bytes"

    # Review Focus 1: Piper restarts under a running Linda; Linda stays up and Piper answers again.
    machine.succeed("pgrep -u goon -f linda")
    machine.succeed(user % "systemctl --user restart piper-server.service")
    machine.wait_until_succeeds(user % "piper-probe again", timeout=180)
    machine.succeed("pgrep -u goon -f linda")

    # Plumbing Task 1: Linda's first start wrote the Nova OS defaults (Speech Dispatcher, Alan).
    machine.succeed("grep -q 'synth = speechDispatcher' /home/goon/.config/linda/nvda.ini")
    machine.succeed("grep -q 'voice = piper/alan-medium' /home/goon/.config/linda/nvda.ini")

    # Speech Dispatcher's piper module speaks through the Alan server: the phrase lands in its cache.
    import hashlib
    phrase = "giraffe"
    names = {hashlib.sha1(f"1.000|{t}".encode()).hexdigest() + ".raw" for t in (phrase, phrase + "\n", phrase + " ")}
    cache = "/home/goon/.cache/novaos/piper/en_GB-alan-medium"
    # The client alone first: novaos-piper say speaks a phrase through the server.
    status, out = machine.execute(user % "echo zebra | env SHELLOPTS=xtrace novaos-piper say 0 2>&1", timeout=60)
    print(out)
    assert status == 0, f"novaos-piper say failed ({status})"
    try:
        machine.succeed(user % f"spd-say -o piper -w '{phrase}'", timeout=60)
    finally:
        # Evidence for a failure: Speech Dispatcher's logs, the cache, the processes.
        print(machine.execute("tail -n 40 /run/user/1000/speech-dispatcher/log/*.log")[1])
        print(machine.execute(f"ls -la {cache}")[1])
        print(machine.execute("ps -u goon -o pid,args | grep -iE 'speech|piper|sd_' ")[1])
    listing = set(machine.succeed(f"ls {cache}").split())
    assert names & listing, f"Alan did not say the phrase; cache has {sorted(listing)}"

    # Linda answers Orca's speech service on the session bus, so linda-speak goes through Linda's queue.
    machine.wait_until_succeeds(user % "gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus "
                                "--method org.freedesktop.DBus.NameHasOwner org.gnome.Orca.Service | grep -q true", timeout=120)
    machine.succeed(user % "linda-speak Linda speak test")
    machine.succeed(user % "linda-speak --stop")

    # Scripts batch 1: every command is on PATH for the user.
    for cmd in ["volume-up", "volume-down", "volume-mute", "mic-mute", "brightness-up", "brightness-down",
                "media-controls", "play-sound", "novaos-startup-sound", "novaos-shutdown-sound",
                "about-your-device", "detect-hardware", "battery-manager", "low-power-mode", "camera-toggle",
                "kbd-backlight", "dim-screen", "game-mode", "novaos-power-mode", "novaos-report",
                "novaos-report-upload", "nav-map", "reading-mode", "recently-used", "notification-daemon",
                "voice-switcher", "shortcut-sound", "wellness-check", "novaos-gestures",
                "right-click", "do-not-disturb", "touchpad-toggle", "novaos-backup-reader", "dictation-toggle", "novaos-wine", "ocr-snap", "live-text", "novaos-activity-log", "novaos-diagnose", "linda-speak", "novaos-sound", "novaos-soundboard", "novaos-settings-helper", "goon-audio", "goon-soundboard", "goon-soundpad", "goon-shortcuts", "nova-settings", "novaos-streamdeck", "novaos-goontionary", "novaos-copilot-key", "nova-launchpad", "nova-streamdeck", "nova-brightness", "novaos-notify-speak", "novaos-fkeys",
                "novaos-crash-watcher", "clipboard-daemon", "clipboard-history", "screenshot", "pdf-protect",
                "quick-actions", "novaos-winx", "accessibility-profile", "novaos-power-menu"]:
        machine.succeed(user % f"command -v {cmd}")

    # volume-down then volume-up changes the PipeWire volume and lands back where it started.
    vol = user % "wpctl get-volume @DEFAULT_AUDIO_SINK@"
    before = machine.succeed(vol).strip()
    machine.succeed(user % "volume-down")
    lowered = machine.succeed(vol).strip()
    assert lowered != before, f"volume-down did nothing: {before}"
    machine.succeed(user % "volume-up")
    assert machine.succeed(vol).strip() == before, "volume-up did not restore the volume"
    machine.succeed(user % "volume-mute")
    assert "MUTED" in machine.succeed(vol), "volume-mute did not mute"
    machine.succeed(user % "volume-mute")

    # Batch 2 dry runs: power mode reads the machine, shortcut-sound lists its map, gestures writes config.
    assert machine.succeed("DRY_RUN=1 novaos-power-mode status").strip().splitlines()[0] in ("charger", "battery")
    assert "volume-up" in machine.succeed(user % "shortcut-sound --list")
    machine.succeed(user % "novaos-gestures apply && test -s ~/.config/libinput-gestures.conf")
    # Stream deck: the service runs and lists its actions for Settings.
    machine.wait_for_unit("novaos-streamdeck.service")
    assert "actions" in machine.succeed(user % "novaos-streamdeck info")
    machine.succeed("detect-hardware && grep -q keyboard_backlight /etc/gooner/hardware.json")

    # Sounds are in the store and play-sound finds them.
    assert "Sosumi" in machine.succeed(user % "play-sound --list")

    # Start-up sound ran once this boot; the shutdown helper holds a logind delay lock.
    machine.wait_until_succeeds("test -e /tmp/.novaos-startup-sound-played", timeout=60)
    machine.wait_until_succeeds("systemd-inhibit --list --no-pager | grep -q 'Shutdown sound'", timeout=60)

    # Shortcuts: MATE defaults from keybindings.nix reach the user, and the keys run their commands.
    assert machine.succeed(user % "dconf read /org/mate/marco/global-keybindings/panel-main-menu").strip() == "'<Alt>F1'"
    machine.wait_until_succeeds("pgrep -u goon xcape", timeout=30)
    assert "gooner-search" in machine.succeed(user % "dconf read /org/mate/desktop/keybindings/custom0/action")
    machine.send_key("meta_l-g")
    machine.wait_until_succeeds("test -e /tmp/gooner_game_mode", timeout=30)
    machine.send_key("meta_l-g")
    machine.wait_until_fails("test -e /tmp/gooner_game_mode", timeout=30)

    # Ctrl+Alt+N turns Linda off and on again (the blind user's way back).
    machine.send_key("ctrl-alt-n")
    machine.wait_until_fails("pgrep -u goon -f linda", timeout=30)
    machine.send_key("ctrl-alt-n")
    machine.wait_until_succeeds("pgrep -u goon -f linda", timeout=60)

    # Chrome is installed and is the default browser.
    machine.succeed("grep -q 'x-scheme-handler/https=google-chrome.desktop' /etc/xdg/mimeapps.list")
    machine.succeed("test -e /run/current-system/sw/share/applications/google-chrome.desktop")

    # Look: Nova OS theme, Yaru icons and the wallpaper reach the user.
    assert machine.succeed(user % "dconf read /org/mate/desktop/interface/gtk-theme").strip() == "'NovaOS'"
    machine.succeed("grep -q 'window_bg_color #000000' /run/current-system/sw/share/themes/NovaOS/gtk-3.0/gtk.css")
    wall = machine.succeed(user % "dconf read /org/mate/desktop/background/picture-filename").strip().strip("'")
    machine.succeed(f"test -s {wall}")
    machine.screenshot("look")

    # Claude Desktop (Anthropic's Linux build) starts and keeps running.
    machine.succeed(user % "command -v claude-desktop && command -v claude")
    machine.succeed(user % "export DISPLAY=:0 XAUTHORITY=/home/goon/.Xauthority; setsid claude-desktop >/tmp/claude-desktop.log 2>&1 < /dev/null &")
    machine.sleep(15)
    print(machine.execute("tail -n 20 /tmp/claude-desktop.log")[1])
    machine.succeed("pgrep -u goon -f lib/claude-desktop/claude-desktop")
    machine.screenshot("claude-desktop")
    machine.execute("pkill -u goon -f lib/claude-desktop/claude-desktop")

    # Nova Search: the search logic finds an app and does sums, with no window (test hook).
    print(machine.succeed(user % "GOONER_SEARCH_TEST=files gooner-search"))
    out = machine.succeed(user % "GOONER_SEARCH_TEST=pluma gooner-search")
    assert "Best match\tPluma\tapp" in out, out
    out = machine.succeed(user % "GOONER_SEARCH_TEST=2+3 gooner-search")
    assert "Best match\t5\tanswer" in out, out
    # Super+S opens the window and a second press closes it; a lone Super tap opens it through xcape.
    machine.send_key("meta_l-s")
    machine.wait_until_succeeds("pgrep -u goon -f gooner-search", timeout=30)
    machine.sleep(2)
    machine.send_key("meta_l-s")
    machine.wait_until_fails("pgrep -u goon -f gooner-search", timeout=30)
    machine.send_key("meta_l")
    machine.wait_until_succeeds("pgrep -u goon -f gooner-search", timeout=30)

    # Rewrite batch 1: MATE settings flip through dconf.
    x = "export DISPLAY=:0 XAUTHORITY=/home/goon/.Xauthority; "
    machine.succeed(user % "do-not-disturb")
    assert machine.succeed(user % "dconf read /org/mate/notification-daemon/do-not-disturb").strip() == "true"
    machine.succeed(user % "do-not-disturb")
    assert machine.succeed(user % "dconf read /org/mate/notification-daemon/do-not-disturb").strip() == "false"
    machine.succeed(user % "touchpad-toggle")
    assert machine.succeed(user % "dconf read /org/mate/desktop/peripherals/touchpad/touchpad-enabled").strip() == "false"
    machine.succeed(user % "touchpad-toggle")
    machine.succeed(user % "novaos-crash-watcher")
    machine.succeed(user % "systemctl --user is-active novaos-crash-watcher.timer")

    # The clipboard keeper records what is copied.
    machine.wait_until_succeeds("pgrep -u goon -f clipboard-daemon", timeout=30)
    machine.succeed(user % (x + "printf okapi-clip | xclip -selection clipboard >/dev/null 2>&1"))  # xclip stays to serve the copy; closed outputs let succeed() return
    machine.wait_until_succeeds("grep -q okapi-clip /home/goon/.cache/gooner_clipboard", timeout=30)

    # Screenshot to clipboard works on X11.
    machine.succeed(user % (x + "screenshot"))
    machine.succeed(user % (x + "xclip -selection clipboard -t TARGETS -o | grep -q image/png"))

    # Alt+F4 closes the search window, then on the bare desktop opens the shut down menu.
    machine.send_key("alt-f4")
    machine.wait_until_fails("pgrep -u goon -f gooner-search", timeout=30)
    # Other windows may still be open (the daily Goontionary word); each Alt+F4 closes one,
    # until the bare desktop's Alt+F4 opens the menu. xdotool asks X as the user (root is refused).
    for _ in range(5):
        machine.send_key("alt-f4")
        machine.sleep(3)  # time for the menu to appear, so the next Alt+F4 cannot close it
        if machine.execute(user % (x + "xdotool search --name 'Shut down'"))[0] == 0:
            break
    machine.wait_until_succeeds(user % (x + "xdotool search --name 'Shut down'"), timeout=30)
    machine.screenshot("power-menu")
    machine.send_key("esc")
  '';
}
