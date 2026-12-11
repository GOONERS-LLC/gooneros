{ inputs }:
# The laptop's own Nova OS (hosts/laptop.nix) in a VM, after Setup's account step:
#   the account Setup makes signs in by itself, Linda and Alan speak for it, Linda reads a new
#   window, Settings renames the computer, the name and the user name (home folder moved, still
#   signed in after the restart), Nova OS Update installs, keeps the owner's settings and rolls
#   back a failed build, and an error report is sent.
# Only the network sources differ: updates and reports go to local git repositories here.
{
  name = "laptop";

  node.specialArgs = { inherit inputs; };
  # browser.nix sets nixpkgs.config (unfree Chrome), so the node builds its own package set.
  node.pkgsReadOnly = false;

  nodes.machine = { pkgs, ... }: {
    imports = [ ../hosts/laptop.nix ];
    virtualisation.memorySize = 4096;
    virtualisation.cores = 4;
    virtualisation.diskSize = 4096;
    environment.systemPackages = [ pkgs.git pkgs.zenity pkgs.wireplumber ];
    # A virtual sound card, so the normal audio path is tested.
    virtualisation.qemu.options = [
      "-audiodev" "none,id=snd0"
      "-device" "intel-hda"
      "-device" "hda-duplex,audiodev=snd0"
    ];
  };

  testScript = ''
    import hashlib
    make_account = "${../apps/nova-os-setup/nova-os-make-account.sh}"

    def as_user(name, command):
        return (f"su - {name} -c 'export XDG_RUNTIME_DIR=/run/user/1000 DISPLAY=:0 "
                f"NOVAOS_PIPER_SOCK=/run/user/1000/novaos-piper.sock; {command}'")

    def check_speech(name):
        # Linda runs for this owner, and Alan speaks through Piper and Speech Dispatcher.
        machine.wait_until_succeeds(f"pgrep -u {name} -f linda", timeout=180)
        machine.wait_until_succeeds(as_user(name, "test -S /run/user/1000/novaos-piper.sock"), timeout=180)
        audio = int(machine.succeed(as_user(name, "piper-probe test")).strip())
        assert audio > 10000, f"Piper returned only {audio} bytes"
        cache = f"/home/{name}/.cache/novaos/piper/en_GB-alan-medium"
        phrase = f"giraffe {name}"
        names = {hashlib.sha1(f"1.000|{t}".encode()).hexdigest() + ".raw" for t in (phrase, phrase + "\n", phrase + " ")}
        machine.succeed(as_user(name, f"spd-say -o piper -w \"{phrase}\""), timeout=60)
        assert names & set(machine.succeed(f"ls {cache}").split()), "Alan did not say the phrase"
        machine.wait_until_succeeds(as_user(name, "gdbus call --session --dest org.freedesktop.DBus "
            "--object-path /org/freedesktop/DBus --method org.freedesktop.DBus.NameHasOwner "
            "org.gnome.Orca.Service | grep -q true"), timeout=120)
        machine.succeed(as_user(name, "linda-speak Linda speak test"))
        # Linda reads a window as it opens: Alan says something new, so the phrase cache grows.
        before = int(machine.succeed(f"ls {cache} | wc -l").strip())
        machine.succeed(as_user(name, "zenity --info --title=Quokka --text=\"Quokka window {name}\" >/dev/null 2>&1 &"))
        machine.wait_until_succeeds(f"test $(ls {cache} | wc -l) -gt {before}", timeout=90)
        machine.succeed("pkill -f 'zenity --info'")

    with subtest("Nova OS names nobody until Setup makes the account"):
        machine.wait_for_unit("multi-user.target")
        machine.fail("getent passwd 1000")
        machine.succeed(f"printf 'sam\\nSam Test\\nsecret-pw\\nsamsbook\\n' | bash {make_account}")
        machine.succeed("grep -q '^sam:x:1000:100:Sam Test:/home/sam:' /etc/passwd")
        machine.succeed("id -nG sam | grep -qw wheel")
        machine.succeed("grep -q '^sam:\\$' /etc/shadow")

    with subtest("After a restart: computer name kept, the owner signs in by themself"):
        machine.shutdown()
        machine.start()
        machine.wait_for_unit("multi-user.target")
        assert machine.succeed("hostname").strip() == "samsbook"
        machine.wait_until_succeeds("pgrep -u sam mate-session", timeout=240)
        # The account survived the boot's user and group update (mutable users).
        machine.succeed("getent passwd sam")

    with subtest("Linda and Alan speak for the owner"):
        check_speech("sam")

    with subtest("Microphone mute reaches every microphone, and new ones while muted"):
        pa = lambda c: as_user("sam", "pactl " + c)
        machine.succeed(pa("load-module module-null-sink media.class=Audio/Source/Virtual sink_name=headset_mic"))
        machine.wait_until_succeeds(pa("list short sources | grep -q headset_mic"), timeout=30)
        sources = machine.succeed(pa("list short sources | awk '$2 !~ /monitor$/ {print $2}'")).split()
        assert len(sources) >= 2, sources
        machine.succeed(as_user("sam", "mic-mute on"))
        for src in sources:
            machine.succeed(pa(f"get-source-mute {src} | grep -q yes"))
        assert machine.succeed(as_user("sam", "mic-mute get")).strip() == "on"
        # Plugged in while muted: the sign-in keeper mutes it.
        machine.wait_until_succeeds(as_user("sam", "pgrep -f 'mic-mute keep'"), timeout=60)
        machine.succeed(pa("load-module module-null-sink media.class=Audio/Source/Virtual sink_name=usb_mic"))
        machine.wait_until_succeeds(pa("get-source-mute usb_mic | grep -q yes"), timeout=30)
        machine.succeed(as_user("sam", "mic-mute"))  # the key toggles: all back on
        for src in sources + ["usb_mic"]:
            machine.succeed(pa(f"get-source-mute {src} | grep -q no"))

    with subtest("Soundboard keeps working when a headset is unplugged and plugged back in"):
        sb = lambda c: as_user("sam", "novaos-soundboard " + c)
        pa = lambda c: as_user("sam", "pactl " + c)
        machine.wait_until_succeeds(pa("list short sources | grep -qw gooner_mic"), timeout=120)
        mix_default = lambda: machine.wait_until_succeeds(pa("get-default-source | grep -qx gooner_mic"), timeout=30)
        mix_default()
        plug = "load-module module-null-sink media.class=Audio/Source/Virtual sink_name=replug_headset"
        # Plugged in: the headset becomes the default, the watcher feeds it into the mix.
        machine.succeed(pa(plug))
        machine.wait_until_succeeds(pa("list short sources | grep -qw replug_headset"), timeout=30)
        machine.succeed(pa("set-default-source replug_headset"))
        mix_default()
        machine.wait_until_succeeds(sb("real-mic") + " | grep -qx replug_headset", timeout=30)
        # Unplugged: another microphone feeds the mix, which stays the default.
        machine.succeed(pa("unload-module $(pactl list short modules | grep sink_name=replug_headset | cut -f1)"))
        mix_default()
        machine.wait_until_succeeds(sb("real-mic") + " | grep -vqx replug_headset", timeout=30)
        # Plugged back in, three times over: the same again each time.
        for _ in range(3):
            machine.succeed(pa(plug))
            machine.wait_until_succeeds(pa("list short sources | grep -qw replug_headset"), timeout=30)
            machine.succeed(pa("set-default-source replug_headset"))
            mix_default()
            machine.wait_until_succeeds(sb("real-mic") + " | grep -qx replug_headset", timeout=30)
            machine.succeed(pa("unload-module $(pactl list short modules | grep sink_name=replug_headset | cut -f1)"))
            mix_default()
        # Only one copy of the mix, and its microphone link points at a microphone that exists.
        assert machine.succeed(pa("list short sources | grep -cw gooner_mic")).strip() == "1"

    with subtest("Settings: computer name, name and user name"):
        helper = "PKEXEC_UID=1000 novaos-settings-helper"
        machine.succeed(f"{helper} computer-name testbox")
        assert machine.succeed("hostname").strip() == "testbox"
        machine.fail(f"{helper} computer-name -bad-")
        machine.succeed(f"{helper} full-name 'Sam Renamed'")
        machine.succeed("getent passwd sam | grep -q ':Sam Renamed:'")
        machine.fail(f"{helper} full-name 'Bad:Name'")
        machine.fail(f"{helper} user-name 'Bad Name'")
        machine.fail(f"{helper} user-name root")
        machine.succeed(as_user("sam", "echo kept > ~/note.txt"))
        machine.succeed(f"{helper} user-name samuel")
        machine.succeed("test -f /etc/novaos/rename-user")
        machine.shutdown()
        machine.start()
        machine.wait_for_unit("multi-user.target")
        machine.succeed("getent passwd samuel | grep -q ':1000:100:Sam Renamed:/home/samuel:'")
        machine.fail("getent passwd sam")
        machine.succeed("test \"$(cat /home/samuel/note.txt)\" = kept")
        machine.fail("test -e /home/sam")
        machine.succeed("grep -qx autologin-user=samuel /etc/lightdm/lightdm.conf.d/50-nova-autologin.conf")
        assert machine.succeed("hostname").strip() == "testbox"
        machine.wait_until_succeeds("pgrep -u samuel mate-session", timeout=240)
        check_speech("samuel")

    with subtest("Nova OS Update: installs, keeps the owner's settings, rolls back a failed build"):
        # The installed settings, as Setup leaves them.
        machine.succeed(
            "mkdir -p /etc/nova-os/secrets && echo v1 > /etc/nova-os/version"
            " && echo '[\"chrome\"]' > /etc/nova-os/apps.json && echo key > /etc/nova-os/secrets/report_key"
            " && echo old > /etc/nova-os/removed-later",
            # A stand-in for GitHub: a repository with nixos/ in it.
            "git init -q -b main /srv/src && mkdir /srv/src/nixos && echo v2 > /srv/src/nixos/version"
            " && echo '[]' > /srv/src/nixos/apps.json"
            " && git -C /srv/src -c user.name=t -c user.email=t@t add -A"
            " && git -C /srv/src -c user.name=t -c user.email=t@t commit -qm v2"
            " && git clone -q --bare /srv/src /srv/remote.git",
            "echo test-key > /root/update_key",
        )
        env = "NOVA_UPDATE_SOURCE='/srv/remote.git main' NOVA_UPDATE_KEY=/root/update_key"
        out = machine.succeed(f"{env} NOVA_REBUILD=true nova-update")
        print(out)
        assert "Nova OS is updated." in out, out
        machine.succeed("grep -qx v2 /etc/nova-os/version")
        machine.succeed("grep -q chrome /etc/nova-os/apps.json")
        machine.succeed("grep -qx key /etc/nova-os/secrets/report_key")
        machine.fail("test -e /etc/nova-os/removed-later")
        assert "up to date" in machine.succeed(f"{env} NOVA_REBUILD=true nova-update")
        # A newer version whose build fails: everything goes back to v2.
        machine.succeed(
            "echo v3 > /srv/src/nixos/version && git -C /srv/src -c user.name=t -c user.email=t@t commit -qam v3"
            " && git -C /srv/src push -q /srv/remote.git main"
        )
        assert "newer Nova OS is ready" in machine.succeed(f"{env} nova-update --check")
        status, out = machine.execute(f"{env} NOVA_REBUILD=false nova-update")
        print(out)
        assert status == 6, (status, out)
        machine.succeed("grep -qx v2 /etc/nova-os/version")
        machine.succeed("grep -q chrome /etc/nova-os/apps.json")
        # Install anyway: the untested branch, with a warning.
        machine.succeed(
            "git -C /srv/src checkout -qb next && echo v4 > /srv/src/nixos/version"
            " && git -C /srv/src -c user.name=t -c user.email=t@t commit -qam v4"
            " && git -C /srv/src push -q /srv/remote.git next"
        )
        out = machine.succeed(f"NOVA_UPDATE_SOURCE='/srv/remote.git main next' NOVA_UPDATE_KEY=/root/update_key NOVA_REBUILD=true nova-update --untested")
        assert "not passed" in out, out
        machine.succeed("grep -qx v4 /etc/nova-os/version")
        machine.succeed("grep -q chrome /etc/nova-os/apps.json")
        # The daily run waits for the charger when on battery and needs its key.
        machine.succeed("systemctl cat nova-update.timer | grep -q OnUnitActiveSec=1d")
        status, out = machine.execute("NOVA_UPDATE_KEY=/nonexistent nova-update")
        assert status == 3, (status, out)

    with subtest("An error report is sent"):
        machine.succeed("git init -q --bare /srv/reports.git && chown -R samuel /srv/reports.git",
                        "install -o samuel -m 600 /root/update_key /home/samuel/report_key")
        machine.succeed(as_user("samuel", "NOVA_REPORT_REMOTE=/srv/reports.git NOVA_REPORT_KEY=$HOME/report_key novaos-report"), timeout=300)
        branches = machine.succeed("git --git-dir=/srv/reports.git branch --list 'report-*'")
        print(branches)
        assert "report-error-report-testbox" in branches, branches
        machine.succeed("ls '/home/samuel/Nova OS reports/' | grep -q 'nova-os-report-.*tar.gz'")
  '';
}
