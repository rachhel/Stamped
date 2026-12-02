"""Stamped: The Runway Passport, web server. Standard library only.

Run:   python server.py            then open http://localhost:8000
Port:  PORT=8080 python server.py

API (all JSON):
  GET  /api/meta                      years, seasons (counts, whether they can be opened), themes, LLM status
  GET  /api/season?key=fall-2016[&city=paris]   one season's theme shares (optionally one city)
  POST /api/looks    {"season_key", "theme", "city"?}    runs the agent -> looks + captions + trace
  POST /api/wrapped  {"season_key", "theme"}    season summary + K-Means results + headline + trace
  POST /api/vibe     {"text", "city"?}          a described look -> season + theme (in that city)
"""

import json
import mimetypes
import os
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import agent
import llm
from themes import THEMES

WEB = Path(__file__).resolve().parent / "web"


def meta():
    years = {}
    for k, s in agent.SEASONS.items():
        years.setdefault(s["year"], []).append({"key": k, "label": s["label"], "season": s["season"],
                                                "n_shows": s["n_shows"], "offered": s["offered"]})
    return {"years": [{"year": y, "seasons": v} for y, v in sorted(years.items()) if any(x["offered"] for x in v)],
            "themes": [{"key": k, "label": v["label"], "words": v["words"]} for k, v in THEMES.items()],
            "llm": llm.status(), "photos": len(agent.PHOTOS) > 0, "cities": agent.CITIES, "vibe_words": agent.VIBE_WORDS,
            "theme_share": {k: s["theme_share"] for k, s in agent.SEASONS.items()}}


def season(key, city=None):
    return agent.season_info(key, city or None)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        try:
            if url.path == "/api/meta":
                return self._send(200, meta())
            if url.path == "/api/season":
                q = parse_qs(url.query)
                s = season(q.get("key", [""])[0], q.get("city", [""])[0])
                return self._send(200, s) if s else self._send(404, {"status": "error", "message": "Season not found."})
            path = (WEB / ("index.html" if url.path in ("", "/") else url.path.lstrip("/"))).resolve()
            if WEB not in path.parents and path != WEB / "index.html" or not path.is_file():
                return self._send(404, b"Not found", "text/plain")
            return self._send(200, path.read_bytes(), mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        except Exception:
            traceback.print_exc()
            return self._send(500, {"status": "error", "message": "Something went wrong on the server."})

    def do_POST(self):
        url = urlparse(self.path)
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return self._send(400, {"status": "error", "message": "Request body must be JSON."})
        try:
            if url.path == "/api/looks":
                return self._send(200, agent.run_looks(body.get("season_key", ""), body.get("theme", ""), city=body.get("city") or None))
            if url.path == "/api/wrapped":
                return self._send(200, agent.run_wrapped(body.get("season_key", ""), body.get("theme")))
            if url.path == "/api/vibe":
                return self._send(200, agent.route_vibe(body.get("text", ""), city=body.get("city") or None))
            return self._send(404, {"status": "error", "message": "Unknown endpoint."})
        except Exception:
            traceback.print_exc()
            return self._send(500, {"status": "error", "message": "Something went wrong on the server."})

    def log_message(self, fmt, *args):
        if "/api/" in self.path:
            print("  ", self.command, self.path, fmt % args if args else "")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    st = llm.status()
    print(f"Stamped: The Runway Passport running at http://localhost:{port}")
    print(f"LLM: {st['mode']}" + (f" ({st['model']})" if st.get("model") else " — set ANTHROPIC_API_KEY or OPENAI_API_KEY to turn captions on"))
    print(f"Photos: {'on' if agent.PHOTOS else 'off — run scripts/build_photos.py to add runway photos'}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
