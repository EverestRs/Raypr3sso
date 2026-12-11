#!/usr/bin/env python3
"""Static file server with no-cache headers (dev viewer).

python -m http.server omits Cache-Control, so browsers fall back to
heuristic freshness and keep serving stale main.js for minutes after an
edit — which looks exactly like "the fix didn't work" during UI iteration.
"""
import http.server
import sys


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):  # keep the launcher log clean
        pass


port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
http.server.ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
