"""Local web server for the dashboard: shows us.html and saves manual trades."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import trades

FILES = {"/": ("us.html", "text/html"), "/us.html": ("us.html", "text/html"),
         "/index.html": ("index.html", "text/html"),
         "/data/state.js": ("data/state.js", "text/javascript")}


def make(port, root, config_path, trades_path, lock, refresh):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, body, kind="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def local_host(self):
            # Stops other websites reaching this server through a rebound domain name.
            port_ = self.server.server_address[1]
            return self.headers.get("Host") in (f"127.0.0.1:{port_}", f"localhost:{port_}")

        def do_GET(self):
            entry = FILES.get(self.path.split("?")[0])
            if not self.local_host() or not entry or not (root / entry[0]).exists():
                return self.reply(404, b"Not found", "text/plain")
            self.reply(200, (root / entry[0]).read_bytes(), entry[1])

        def do_POST(self):
            # JSON content type plus matching Origin: another site cannot forge a trade.
            origin = self.headers.get("Origin")
            if (not self.local_host() or self.headers.get("Content-Type") != "application/json"
                    or origin not in (None, "http://" + self.headers["Host"])):
                return self.reply(403, b'{"error":"Forbidden"}')
            try:
                with lock:
                    saved = trades.load(trades_path)
                    if self.path == "/trade":
                        length = int(self.headers.get("Content-Length", 0))
                        if not 0 < length <= 10_000:
                            raise ValueError("Invalid trade")
                        config = json.loads(config_path.read_text())
                        symbols = [p["symbol"] for p in config["positions"]]
                        saved.append(trades.validate(json.loads(self.rfile.read(length)), symbols))
                        trades.apply(config, saved)  # rejects overselling before saving
                    elif self.path == "/undo" and saved:
                        saved.pop()
                    else:
                        raise ValueError("Nothing to do")
                    trades.save(trades_path, saved)
            except (OSError, ValueError, KeyError) as e:
                return self.reply(400, json.dumps({"error": str(e)}).encode())
            try:
                refresh()
            except Exception as e:  # the trade is saved; don't invite a duplicate entry
                print(f"refresh failed: {e}")
            self.reply(200, b'{"ok":true}')

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
