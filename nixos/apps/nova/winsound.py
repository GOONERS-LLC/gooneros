"""Linux stand-in for Windows' winsound (Nova OS): plays through PipeWire/PulseAudio."""
import subprocess, sys, threading

SND_FILENAME = 0x20000
SND_ALIAS = 0x10000
SND_ASYNC = 0x0001
SND_NODEFAULT = 0x0002
SND_MEMORY = 0x0004
SND_LOOP = 0x0008
SND_NOSTOP = 0x0010
SND_PURGE = 0x0040
MB_OK = 0
MB_ICONASTERISK = MB_ICONEXCLAMATION = MB_ICONHAND = MB_ICONQUESTION = 0
_current = None

def _play(path):
    global _current
    for cmd in (["pw-play", path], ["paplay", path], ["aplay", "-q", path]):
        try:
            _current = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            _current.wait()
            return
        except OSError:
            continue

def PlaySound(sound, flags=0):
    global _current
    if sound is None or flags & SND_PURGE:
        if _current and _current.poll() is None:
            _current.terminate()
        return
    if isinstance(sound, (bytes, bytearray)) or flags & SND_MEMORY:
        import tempfile
        f = tempfile.NamedTemporaryFile(suffix=".wav", delete=False); f.write(sound); f.close(); sound = f.name
    if flags & SND_ASYNC:
        threading.Thread(target=_play, args=(str(sound),), daemon=True).start()
    else:
        _play(str(sound))

def Beep(frequency, duration):
    try:
        subprocess.run(["pw-play", "--rate", "8000", "/dev/null"], timeout=duration / 1000 + 1,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass

def MessageBeep(type=MB_OK):
    pass
