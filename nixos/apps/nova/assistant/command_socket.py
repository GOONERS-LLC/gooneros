"""Linux: a Unix socket through which nova-desktop tells the running Nova what to do.

A hotkey runs `nova --talk`. When Nova is already
running, the nova launcher writes one word (talk, type, settings, show, mute, quit) to
$XDG_RUNTIME_DIR/nova.sock and exits; this thread acts on it.
"""

import logging
import os
import socket
import threading

log = logging.getLogger("nova")


def socket_path():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "nova.sock")


def start_command_socket(assistant):
    path = socket_path()
    try:
        os.unlink(path)
    except OSError:
        pass
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(path)
    os.chmod(path, 0o600)
    srv.listen(4)

    actions = {
        "talk": assistant._hotkey_activate,
        "activate": assistant._hotkey_activate,
        "type": assistant._hotkey_type_input,
        "chat": assistant._hotkey_type_input,
        "settings": assistant._hotkey_settings,
        "show": assistant.ui.show,
        "mute": assistant._hotkey_mute,
        "toggle-mute": assistant._hotkey_mute,
        "quit": assistant._hotkey_quit,
    }

    def _serve():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            with conn:
                try:
                    msg = conn.recv(4096).decode("utf-8", "replace").strip()
                except OSError:
                    continue
            word, _, rest = msg.partition(" ")
            word = word.lower()
            log.info("Command socket: %r", word)
            if word == "ask" and rest.strip():
                # "ask <text>": answer it as if it had been typed into Nova.
                def _ask(text=rest.strip()):
                    assistant.ui.show()
                    assistant._process(text)
                threading.Thread(target=_ask, daemon=True).start()
                continue
            fn = actions.get(word)
            if fn:
                threading.Thread(target=fn, daemon=True).start()

    threading.Thread(target=_serve, name="NovaCommands", daemon=True).start()
    log.info("Command socket listening on %s", path)
    return srv
