"""Linux: the Nova Chrome extension talks to Nova here, on http://127.0.0.1:8765.

Only the extension may call it: Chrome sets the Origin header itself, and web pages
cannot claim the extension's chrome-extension:// origin.

POST /api/extension  {"action": ..., "text": ..., "url": ..., "title": ...}
  ask        answer the text as a typed question
  summarize  summarise the page or selection
  explain    explain the selection simply
  translate  translate the selection into English
  read       read the text through Linda (no Gemini call)
  talk       start listening, like Ctrl+Shift+T
GET /api/health  {"ok": true}
"""

import json
import logging
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger("nova")

PORT = 8765
EXTENSION_ORIGIN = "chrome-extension://glgdbmmeapacdimjlkkoelfdboclcael"
MAX_TEXT = 20000

PROMPTS = {
    "ask": "{text}",
    "summarize": "Summarise this for me in a few short sentences. It is from the web page "
                 "\"{title}\" ({url}):\n\n{text}",
    "explain": "Explain this simply. It is from the web page \"{title}\" ({url}):\n\n{text}",
    "translate": "Translate this into English, then say what language it was:\n\n{text}",
}


def start_browser_bridge(assistant):
    class Handler(BaseHTTPRequestHandler):
        def _reply(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _allowed(self):
            return self.headers.get("Origin", "") == EXTENSION_ORIGIN

        def do_GET(self):
            if self.path == "/api/health" and self._allowed():
                return self._reply(200, {"ok": True})
            self._reply(404, {"ok": False})

        def do_POST(self):
            if self.path != "/api/extension" or not self._allowed():
                return self._reply(403, {"success": False, "error": "Not allowed"})
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 4 * MAX_TEXT)
                req = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, OSError):
                return self._reply(400, {"success": False, "error": "Bad request"})
            action = str(req.get("action", "ask"))
            text = str(req.get("text", "")).strip()[:MAX_TEXT]
            fields = {"text": text, "url": str(req.get("url", ""))[:500],
                      "title": str(req.get("title", ""))[:300]}

            if action == "talk":
                threading.Thread(target=assistant._hotkey_activate, daemon=True).start()
                return self._reply(200, {"success": True, "message": "Nova is listening"})
            if not text:
                return self._reply(200, {"success": False, "error": "No text"})
            if action == "read":
                speak = shutil.which("linda-speak") or "spd-say"
                subprocess.Popen([speak, "--", text])
                return self._reply(200, {"success": True, "message": "Reading"})
            template = PROMPTS.get(action)
            if not template:
                return self._reply(400, {"success": False, "error": "Unknown action"})

            def _run(prompt=template.format(**fields)):
                assistant.ui.show()
                assistant._process(prompt)

            threading.Thread(target=_run, daemon=True).start()
            return self._reply(200, {"success": True, "message": "Sent to Nova"})

        def log_message(self, fmt, *args):
            log.debug("Browser bridge: " + fmt, *args)

    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, name="NovaBrowser", daemon=True).start()
    log.info("Browser bridge listening on 127.0.0.1:%d", PORT)
    return server
