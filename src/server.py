"""
server.py - the Web Layer

A web server is a program that waits for requests form a browser and sends answers back. This file translate each request into a call to db.py and sends the result back as a JSON. No SQL and no rating math lives here.

To run it from the project folder use: python -m src.server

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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import db

#The page and its two supporting files. We serve Only these exact URLs ("whitelist"),
# so a visitor can never request other files on the computer by typing paths
#like ../.../secret. Each entry is: URL -> (file name, content type).

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "app.js": ("app.js", "text/javascript; charset=utf-8"),
}

def overrides_from(body):
    """
    Read the what-if choices out of a request body.
    JSON keys are always text ("12"), so we turn each player id back into an int.
    """
    return {int(k): v for k, v in (body.get("overrides") or {}).items()}

def points(body,key):
    """
    Read a score from the request and make sure it is a whole number >= 0.
    int() raises ValueError on junk like "abc", which becomes a 400 response.
    """
    value = int(body.get(key, -1))
    if value < 0:
        raise ValueError(f"{key} must be a whole number of 0 or more")
    return value

def game_view(d):
    """
    Pick and rename the fields the page needs from a predict_game result.
    """
    g = d["game"]
    return {"id": g["id"], "date": g["game_date"], "home": g["home"], "away": g["away"],
            "home_days": d["home"]["days_since"], "away_days": d["away"]["days_since"],
            "home_players": d["home"]["players"], "away_players": d["away"]["players"],
            "prediction": d["prediction"]}
        
#Endpoint functions. Each takes (conn, m, body):
#conn = database connection, m = the regex match of the URL (m[1] is the game id in the URL),
#body = the JSON the browser sent (empty or GET).

def list_games(conn, m, body):
    ids = [r["id"] for r in conn.execute("SELECT id FROM games WHERE status='SCHEDULED' ORDER BY game_date, id")]
    return [game_view(db.predict_game(conn, i))for  i in ids]

def get_game(conn, m, body):
    return game_view(db.predict_game(conn, int(m[1])))

def what_if(conn, m, body):  # read-only:never writes
    return game_view(db.predict_game(conn, int(m[1]), overrides_from(body)))

def save(conn, m, body):
    db.save_statuses(conn, overrides_from(body))
    return game_view(db.predict_game(conn, int(m[1])))

def result(conn,m,body):
    return db.record_game_result(conn, int(m[1]), points(body,"home_pts"), points(body,"away_pts"))


    