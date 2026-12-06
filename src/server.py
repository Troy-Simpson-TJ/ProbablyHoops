"""server.py - the WEB LAYER.

A web server is a program that waits for requests from a browser and sends
answers back. This file translates each request into a call to db.py and sends
the result back as JSON. No SQL and no rating math lives here.

Run it from the project folder with:   python -m src.server

Abbreviations used in this file:
  HTTP   = HyperText Transfer Protocol, the language browsers and servers speak.
  GET    = an HTTP request that only READS data.
  POST   = an HTTP request that SENDS data (and may change something).
  JSON   = JavaScript Object Notation, a text format for data, e.g. {"a": 1}.
  API    = Application Programming Interface: here, the set of URLs (called
           "endpoints") the page uses to talk to the server, like /api/games.
  regex  = regular expression, a pattern for matching text. "d+" (with a backslash
           in front, as used in ROUTES) means "one or more digits".
  404    = "Not found".   400 = "Bad request" (you sent something invalid).
           200 = "OK".
"""
import json
import os
import re
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import db

# The page and its two supporting files. We serve ONLY these exact URLs (a
# "whitelist"), so a visitor can never request other files on the computer by
# typing paths like ../../secret. Each entry is: URL -> (file name, content type).
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


def overrides_from(body):
    """Read the what-if choices out of a request body.
    JSON keys are always text ("12"), so we turn each player id back into an int."""
    return {int(k): v for k, v in (body.get("overrides") or {}).items()}


def points(body, key):
    """Read a score from the request and make sure it is a whole number >= 0.
    int() raises ValueError on junk like "abc", which becomes a 400 response."""
    value = int(body.get(key, -1))
    if value < 0:
        raise ValueError(f"{key} must be a whole number of 0 or more")
    return value


def game_view(d):
    """Pick and rename the fields the page needs from a predict_game result."""
    g = d["game"]
    return {"id": g["id"], "date": g["game_date"], "home": g["home"], "away": g["away"],
            "home_days": d["home"]["days_since"], "away_days": d["away"]["days_since"],
            "home_players": d["home"]["players"], "away_players": d["away"]["players"],
            "prediction": d["prediction"]}


# ---- Endpoint functions. Each takes (conn, m, body):
#   conn = database connection, m = the regex match of the URL (m[1] is the
#   game id in the URL), body = the JSON the browser sent (empty for GET).

def list_games(conn, m, body):
    ids = [r["id"] for r in conn.execute("SELECT id FROM games WHERE status='SCHEDULED' ORDER BY game_date, id")]
    return [game_view(db.predict_game(conn, i)) for i in ids]


def get_game(conn, m, body):
    return game_view(db.predict_game(conn, int(m[1])))


def what_if(conn, m, body):  # read-only: never writes
    return game_view(db.predict_game(conn, int(m[1]), overrides_from(body)))


def save(conn, m, body):
    db.save_statuses(conn, overrides_from(body))
    return game_view(db.predict_game(conn, int(m[1])))


def result(conn, m, body):
    return db.record_game_result(conn, int(m[1]), points(body, "home_pts"), points(body, "away_pts"))


def reset(conn, m, body):
    db.reset(conn)
    return {"ok": True}


def teams(conn, m, body):
    return db.rows(conn, "SELECT code, city, elo, off_ewma, def_ewma FROM teams ORDER BY elo DESC")


def results(conn, m, body):
    return db.rows(conn, "SELECT game_date, home, away, home_pts, away_pts, pre_home_prob FROM games "
                         "WHERE status='FINAL' ORDER BY game_date DESC, id DESC")


# The routing table: (HTTP method, URL pattern, function to run).
# (\d+) captures the game id from the URL, e.g. /api/games/3/predict -> m[1] = "3".
ROUTES = [("GET", r"/api/games", list_games), ("GET", r"/api/games/(\d+)", get_game),
          ("POST", r"/api/games/(\d+)/predict", what_if), ("POST", r"/api/games/(\d+)/save-statuses", save),
          ("POST", r"/api/games/(\d+)/result", result), ("POST", r"/api/reset", reset),
          ("GET", r"/api/teams", teams), ("GET", r"/api/results", results)]


class Handler(BaseHTTPRequestHandler):
    """One instance of this class handles one incoming request."""

    def send(self, status, payload, ctype="application/json"):
        # Bytes go on the wire. Dicts/lists are converted to JSON text first.
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)                        # e.g. 200
        self.send_header("Content-Type", ctype)           # tells the browser what it received
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":   # HEAD requests (used by some hosts for health checks) get headers only
            self.wfile.write(data)

    def handle_request(self, method):
        path = self.path.split("?")[0]   # drop anything after "?" in the URL
        if path == "/favicon.ico":   # browsers request this automatically; answer "no content" instead of an error
            return self.send(204, b"", "image/x-icon")
        if method in ("GET", "HEAD") and path in STATIC_FILES:
            name, ctype = STATIC_FILES[path]
            return self.send(200, (STATIC_DIR / name).read_bytes(), ctype)
        for route_method, pattern, fn in ROUTES:
            m = re.fullmatch(pattern, path)   # does the whole URL match this pattern?
            if route_method == method and m:
                conn = db.connect()  # one connection per request: sqlite3 objects can't be shared across threads
                try:
                    length = int(self.headers.get("Content-Length", 0))   # size of the request body
                    body = json.loads(self.rfile.read(length) or b"{}")   # parse JSON text into a dict
                    return self.send(200, fn(conn, m, body))
                except (ValueError, TypeError) as e:
                    return self.send(400, {"error": str(e)})   # the caller sent something invalid
                except LookupError:
                    return self.send(404, {"error": "Not found"})   # e.g. no game with that id
                except Exception as e:
                    # Anything unexpected (a bug, a locked database...). Without this,
                    # the server would drop the connection and the browser would get an
                    # EMPTY reply. Instead we print the full error to the server log
                    # (visible in Render's Logs tab) and send back readable JSON with status 500.
                    traceback.print_exc()
                    return self.send(500, {"error": f"Server error: {type(e).__name__}: {e}"})
                finally:
                    conn.close()   # always runs, even after an error, so we never leak connections
        self.send(404, {"error": "Not found"})

    # The server calls these automatically for each kind of request.
    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def do_HEAD(self):
        self.handle_request("HEAD")


def main():
    conn = db.connect()
    db.init_db(conn)   # create tables and seed sample data on first run
    conn.close()
    # Hosting services (like Render) tell us which port to use through the PORT
    # environment variable, and need us to listen on 0.0.0.0 ("all network
    # interfaces") so the outside world can reach us. On your own computer we
    # stay on 127.0.0.1 (your machine only) and port 8000.
    port = int(os.environ.get("PORT", 8000))
    host = "0.0.0.0" if "PORT" in os.environ else "127.0.0.1"
    print(f"ProbablyHoops running at http://{host}:{port}")
    # "Threading" = handle several requests at once. serve_forever = keep running until Ctrl+C.
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":   # true only when run directly, not when imported
    main()
