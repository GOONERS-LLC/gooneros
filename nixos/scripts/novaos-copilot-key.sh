#!/usr/bin/env bash
# The Copilot key (it sends Shift+Win+F23): one tap does nothing, a double tap opens Keyboard
# Shortcuts, a triple tap shows a Goontionary entry, holding it opens Nova. Three quick taps of
# Alt on its own also show a Goontionary entry. MATE shortcuts only see presses, so this system service reads
# the keyboards directly for F23's press and release times, and starts the app in the desktop
# session of whoever is at the computer. With Linda running, keys reach it through linda-keyd's
# virtual keyboard, which it reads too.
#
#   novaos-copilot-key            run (novaos-copilot-key.service)
#   novaos-copilot-key --test     print taps and holds instead of opening apps
exec python3 -u - "$@" <<'PY'
import glob, os, select, struct, subprocess, sys, time

TEST = "--test" in sys.argv
KEY_F23 = 193
KEY_LEFTALT, KEY_RIGHTALT = 56, 100
KEY_ASSIST = 0x247   # KEY_ASSISTANT, what some Copilot keys send
EV_KEY = 1
HOLD = 0.6        # seconds held to count as "hold"
DOUBLE = 0.4      # seconds within which a second tap counts as a double tap
EVENT = struct.Struct("llHHi")
DOUBLE_TAP = ["nova-shortcuts"]
HELD = ["nova", "--talk"]
TRIPLE_TAP = ["novaos-goontionary"]


def keyboards():
    """Event devices that can send F23 (the KEY bitmap in /proc/bus/input/devices has bit 193)."""
    found, block = [], {}
    with open("/proc/bus/input/devices") as f:
        text = f.read()
    for entry in text.split("\n\n"):
        handlers = keys = None
        for line in entry.splitlines():
            if line.startswith("H: Handlers="):
                handlers = line.split("=", 1)[1].split()
            elif line.startswith("B: KEY="):
                keys = line.split("=", 1)[1].split()
        if not handlers or not keys:
            continue
        words = [int(w, 16) for w in reversed(keys)]  # lowest word last in the file
        word, bit = divmod(KEY_F23, 64)
        mword, mbit = divmod(KEY_LEFTALT, 64)
        aword, abit = divmod(KEY_ASSIST, 64)
        if (word < len(words) and words[word] >> bit & 1) or (mword < len(words) and words[mword] >> mbit & 1)            or (aword < len(words) and words[aword] >> abit & 1):
            found += [f"/dev/input/{h}" for h in handlers if h.startswith("event")]
    return found


def run_in_session(argv):
    if TEST:
        print("would open:", " ".join(argv)); return
    try:
        out = subprocess.run(["loginctl", "list-sessions", "--no-legend"], capture_output=True, text=True).stdout
    except OSError:
        return
    for line in out.splitlines():
        sid = line.split()[0]
        props = subprocess.run(["loginctl", "show-session", sid, "-p", "Active", "-p", "Type", "-p", "Name", "-p", "User"],
                               capture_output=True, text=True).stdout
        info = dict(l.split("=", 1) for l in props.splitlines() if "=" in l)
        if info.get("Active") != "yes" or info.get("Type") not in ("wayland", "x11"):
            continue
        if info.get("Name", "").startswith(("gdm", "lightdm")):
            continue
        uid = info["User"]
        home = os.path.expanduser(f"~{info['Name']}")
        env = {"XDG_RUNTIME_DIR": f"/run/user/{uid}", "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{uid}/bus",
               "XDG_SESSION_TYPE": "x11", "DISPLAY": ":0", "XAUTHORITY": f"{home}/.Xauthority",
               "PATH": f"/run/wrappers/bin:/etc/profiles/per-user/{info['Name']}/bin:/run/current-system/sw/bin",
               "HOME": home}
        subprocess.Popen(["runuser", "-u", info["Name"], "--", "env", *[f"{k}={v}" for k, v in env.items()], *argv],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return


def main():
    files, scanned = {}, 0
    fd_names = {}
    down_at = None          # when the Copilot key (F23) went down
    held_fired = False
    taps, last_tap = 0, None             # Copilot taps in a row, and when the last one ended
    # Alt taps are counted per keyboard: with Linda running every key arrives twice (the real
    # keyboard and linda-keyd's copy), which used to turn two taps, or startup noise, into three.
    alt = {}                # fd -> [down, clean, taps, last]
    alt_fired = -10.0
    while True:
        now = time.monotonic()
        if now - scanned > 5:   # keyboards come and go (and Linda's virtual one with it)
            scanned = now
            want = set(keyboards())
            for path in list(files):
                if path not in want:
                    os.close(files.pop(path))
            for path in want - set(files):
                try:
                    files[path] = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                    fd_names[files[path]] = path
                except OSError:
                    pass
        timeout = 1.0
        if down_at is not None and not held_fired:
            timeout = max(0.0, HOLD - (now - down_at))
        for last in [last_tap] + [a[3] for a in alt.values()]:
            if last is not None:
                timeout = min(timeout, max(0.0, DOUBLE - (now - last)))
        ready, _, _ = select.select(list(files.values()), [], [], timeout)
        now = time.monotonic()
        for fd in ready:
            try:
                data = os.read(fd, EVENT.size * 64)
            except OSError:
                continue
            for i in range(0, len(data) - EVENT.size + 1, EVENT.size):
                _s, _u, etype, code, value = EVENT.unpack_from(data, i)
                if etype != EV_KEY or value == 2:
                    continue
                # Special keys only (F13 and up, assistant keys; never letters or typing), so a
                # problem report shows what this laptop's Copilot key really sends.
                if code >= 183 and value == 1:
                    print(f"special key {code} from {fd_names.get(fd, '?')}", flush=True)
                    if code in (KEY_ASSIST, 0x1E0) and KEY_F23 != code:
                        code = KEY_F23   # newer keyboards send an "assistant" key instead of F23
                a = alt.setdefault(fd, [False, False, 0, None])
                if code in (KEY_LEFTALT, KEY_RIGHTALT):
                    if value == 1:
                        a[0], a[1] = True, True
                    elif a[0]:
                        a[0] = False
                        if a[1]:
                            a[2] = a[2] + 1 if a[3] is not None and now - a[3] <= DOUBLE else 1
                            a[3] = now
                            if a[2] == 3:
                                a[2], a[3] = 0, None
                                if now - alt_fired > 2:     # the other copy of the same taps
                                    alt_fired = now
                                    if TEST: print("alt triple tap")
                                    run_in_session(TRIPLE_TAP)
                    continue
                a[1] = False                # another key with Alt (Alt+Tab, Alt+F4...)
                if code != KEY_F23:
                    continue
                if value == 1 and down_at is None:
                    down_at, held_fired = now, False
                elif value == 0 and down_at is not None:
                    if not held_fired:
                        taps = taps + 1 if last_tap is not None and now - last_tap <= DOUBLE else 1
                        last_tap = now
                    down_at = None
        # Held long enough: open Nova once, while the key is still down.
        if down_at is not None and not held_fired and now - down_at >= HOLD:
            held_fired, taps, last_tap = True, 0, None
            if TEST: print("hold")
            run_in_session(HELD)
        # The taps are counted once no further tap follows.
        if last_tap is not None and down_at is None and now - last_tap > DOUBLE:
            if taps == 2:
                if TEST: print("double tap")
                run_in_session(DOUBLE_TAP)
            elif taps >= 3:
                if TEST: print("triple tap")
                run_in_session(TRIPLE_TAP)
            elif TEST:
                print("single tap (nothing)")
            taps, last_tap = 0, None
        for a in alt.values():
            if a[3] is not None and now - a[3] > DOUBLE:
                a[2], a[3] = 0, None


main()
PY
