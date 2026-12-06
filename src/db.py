"""db.py - the STORAGE LAYER.

Everything that reads or writes the SQLite database lives here: the table
layout (schema), the sample data (seed), and the functions that combine
database reads with engine.py's math. This file does NOT contain rating
formulas; it calls engine.py for those.

Abbreviations used in this file:
  SQL    = Structured Query Language, the text commands a database understands.
  SQLite = a small database that lives in a single file (no server needed).
  PK     = PRIMARY KEY, the column that uniquely identifies each row.
  FK     = FOREIGN KEY / REFERENCES, a column that must match a row elsewhere.
  ISO date = the text format YYYY-MM-DD, e.g. 2026-11-25. It sorts correctly
             as plain text, so comparing dates with < and > just works.
  EWMA   = Exponentially Weighted Moving Average (see engine.py).
  off/def = offensive / defensive rating.
"""
import os
import sqlite3
import tempfile
from datetime import date, timedelta
from pathlib import Path

from . import engine  # the math module. NOTE: engine never imports db (one-way dependency)



def _pick_db_path():
    """Decide where the database file lives.
    1. If the environment variable DATABASE_PATH is set, use that.
    2. Otherwise use the project folder (next to src/ and static/).
    3. If that folder is not writable (some hosts lock it), fall back to the
       system temp folder so the app still starts instead of crashing.
    __file__ is this file's path; .parent.parent goes up two folders."""
    configured = os.environ.get("DATABASE_PATH")
    path = Path(configured) if configured else Path(__file__).resolve().parent.parent / "probablyhoops.db"
    folder = path.parent
    return path if folder.is_dir() and os.access(folder, os.W_OK) else Path(tempfile.gettempdir()) / "probablyhoops.db"


DB_PATH = _pick_db_path()

# Bump this number whenever the table layout changes. On startup, if the file
# was made by a different version (or by an older copy of this app), the tables
# are rebuilt automatically instead of crashing with "no such table".
# It is stored inside the database file using SQLite's built-in PRAGMA user_version.
SCHEMA_VERSION = 1

# The table layout. "IF NOT EXISTS" means running this twice is harmless.
SCHEMA = """
-- One row per team. Ratings are the team's CURRENT values.
CREATE TABLE IF NOT EXISTS teams(
  code TEXT PRIMARY KEY, city TEXT NOT NULL,
  elo REAL NOT NULL, off_ewma REAL NOT NULL, def_ewma REAL NOT NULL);
-- One row per player. CHECK(...) makes the database itself reject any status
-- other than the three allowed ones. REAL = a decimal number.
CREATE TABLE IF NOT EXISTS players(
  id INTEGER PRIMARY KEY, team TEXT NOT NULL REFERENCES teams(code),
  name TEXT NOT NULL, pos TEXT NOT NULL, bpm REAL NOT NULL, minutes REAL NOT NULL,
  status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','QUESTIONABLE','OUT')),
  UNIQUE(team, name));
-- One row per game, scheduled or finished.
-- UNIQUE(game_date, home, away) is the duplicate guard: the database itself
-- refuses a second copy of the same game, even if our Python code forgets.
-- The pre_* columns stay empty until the game is FINAL, then hold a frozen
-- snapshot of the ratings/odds going in (so past predictions never change).
CREATE TABLE IF NOT EXISTS games(
  id INTEGER PRIMARY KEY, game_date TEXT NOT NULL,
  home TEXT NOT NULL REFERENCES teams(code), away TEXT NOT NULL REFERENCES teams(code),
  status TEXT NOT NULL DEFAULT 'SCHEDULED' CHECK(status IN ('SCHEDULED','FINAL')),
  home_pts INTEGER, away_pts INTEGER,
  pre_home_elo REAL, pre_away_elo REAL, pre_home_prob REAL,  -- frozen pre-game snapshot
  UNIQUE(game_date, home, away));
"""

# ---- Sample data. Player names are fictional placeholders, not real people. ----
SEED_TEAMS = {  # code: (city, starting Elo, offensive rating, defensive rating)
    "BOS": ("Boston", 1665, 119.2, 110.1), "NYK": ("New York", 1580, 116.4, 112.0),
    "LAL": ("Los Angeles", 1550, 115.1, 113.8), "DEN": ("Denver", 1630, 118.6, 111.5),
    "GSW": ("Golden State", 1530, 114.9, 112.9), "DAL": ("Dallas", 1560, 117.0, 113.2),
    "OKC": ("Oklahoma City", 1690, 118.1, 108.4), "MIL": ("Milwaukee", 1570, 116.0, 112.4)}
SEED_PLAYERS = {  # (name, position, BPM, minutes per game)
    "BOS": [("J. Marlowe", "G/F", 7.0, 36), ("D. Okafor", "C", 3.8, 30), ("T. Reyes", "G", 3.0, 32), ("K. Lindqvist", "F", 1.2, 28)],
    "NYK": [("M. Castellan", "G", 6.0, 35), ("R. Abara", "C", 4.5, 32), ("S. Whitlock", "F", 2.0, 33), ("P. Danvers", "G", 0.8, 26)],
    "LAL": [("C. Valdez", "G", 7.8, 35), ("E. Brannigan", "C", 5.5, 33), ("H. Sato", "F", 1.5, 31), ("B. Oyelaran", "G", 1.0, 27)],
    "DEN": [("A. Novak", "C", 11.5, 34), ("L. Mercer", "G", 3.3, 33), ("V. Holt", "F", 2.2, 31), ("I. Prado", "F", 1.4, 29)],
    "GSW": [("N. Kessler", "G", 6.5, 33), ("O. Falk", "F", 3.9, 31), ("Z. Mbeki", "F", 1.2, 28), ("W. Tran", "G", 1.0, 26)],
    "DAL": [("F. Ivanov", "G", 5.2, 35), ("Q. Rhodes", "C", 4.8, 30), ("G. Amadi", "G", 1.6, 30), ("U. Lowell", "F", 1.0, 27)],
    "OKC": [("S. Adeyemi", "G", 9.0, 34), ("R. Holmes", "C", 4.0, 30), ("J. Whitaker", "F", 3.0, 32), ("L. Dorsey", "F", 0.8, 28)],
    "MIL": [("Y. Kallas", "F", 8.8, 34), ("B. Moreau", "G", 4.0, 33), ("C. Ostrander", "C", 1.3, 28), ("D. Pike", "F", 1.5, 30)]}
# Players who start the sample data injured. Everyone else defaults to ACTIVE.
SEED_STATUS = {("BOS", "D. Okafor"): "QUESTIONABLE", ("LAL", "E. Brannigan"): "OUT", ("DAL", "Q. Rhodes"): "QUESTIONABLE"}
SEED_GAMES = [  # (days from today, home, away, final score (home, away) or None if not played)
    (-3, "MIL", "BOS", (109, 114)), (-1, "LAL", "DAL", (112, 105)),
    (0, "BOS", "DEN", None), (0, "NYK", "LAL", None), (0, "OKC", "MIL", None), (0, "GSW", "DAL", None),
    (1, "BOS", "MIL", None), (1, "DAL", "DEN", None), (1, "NYK", "GSW", None), (2, "OKC", "LAL", None)]


def connect():
    """Open a database connection. Each web request opens its own, because a
    sqlite3 connection cannot safely be shared between threads."""
    conn = sqlite3.connect(DB_PATH, timeout=10)   # timeout: wait up to 10s if another request is writing
    conn.row_factory = sqlite3.Row            # lets us read columns by name: row["elo"]
    conn.execute("PRAGMA foreign_keys = ON")  # PRAGMA = SQLite setting; makes REFERENCES actually enforced
    return conn


def rows(conn, sql, args=()):
    """Run a query and return a list of plain dicts.
    The ? marks in `sql` are placeholders filled from `args`. Always pass values
    this way, never by pasting them into the text (that prevents "SQL injection")."""
    return [dict(r) for r in conn.execute(sql, args)]


def one(conn, sql, args=()):
    """Like rows() but returns exactly one dict, or raises LookupError if none."""
    found = rows(conn, sql, args)
    if not found:
        raise LookupError("Not found")
    return found[0]


def drop_all(conn):
    """Delete all three tables. Order matters: games/players point at teams,
    so teams is dropped last."""
    with conn:
        for table in ("games", "players", "teams"):
            conn.execute(f"DROP TABLE IF EXISTS {table}")


def init_db(conn):
    """Make sure the database is ready to use. Safe to call on every start:
    - wrong/old schema version -> wipe and rebuild (sample data only, so nothing real is lost)
    - create any missing tables
    - seed sample data only if the database is empty (so a restart never
      duplicates or overwrites your data)."""
    if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
        drop_all(conn)
    conn.executescript(SCHEMA)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()
    if not conn.execute("SELECT 1 FROM teams").fetchone():
        seed(conn)


def seed(conn):
    today = date.today()
    # "with conn:" = one TRANSACTION. Either every insert below is saved, or
    # (if an error happens) none are. Never a half-filled database.
    with conn:
        for code, (city, elo, off, dfn) in SEED_TEAMS.items():
            # INSERT OR IGNORE silently skips a row that already exists
            # (because of the PRIMARY KEY / UNIQUE rules). That is what makes
            # seeding safe to run twice.
            conn.execute("INSERT OR IGNORE INTO teams VALUES(?,?,?,?,?)", (code, city, elo, off, dfn))
        for team, plist in SEED_PLAYERS.items():
            for name, pos, bpm, mins in plist:
                conn.execute("INSERT OR IGNORE INTO players(team,name,pos,bpm,minutes,status) VALUES(?,?,?,?,?,?)",
                             (team, name, pos, bpm, mins, SEED_STATUS.get((team, name), "ACTIVE")))
        for offset, home, away, score in SEED_GAMES:
            day = (today + timedelta(days=offset)).isoformat()   # e.g. "2026-11-25"
            hp, ap = score or (None, None)                       # no score -> both empty (NULL)
            # Seeded finals are already baked into the seed Elo, so we insert
            # them directly instead of replaying them through the rating update.
            conn.execute("INSERT OR IGNORE INTO games(game_date,home,away,status,home_pts,away_pts) VALUES(?,?,?,?,?,?)",
                         (day, home, away, "FINAL" if score else "SCHEDULED", hp, ap))


def reset(conn):
    """Wipe everything and re-seed (the 'Reset sample data' button)."""
    drop_all(conn)
    init_db(conn)


def days_since_last_game(conn, team, game_date):
    # LEAKAGE GUARD: only FINAL games strictly BEFORE game_date count.
    # Without "<" a game could use its own (or a future) result to compute rest.
    # ("Leakage" = information from the future sneaking into a prediction.)
    last = conn.execute("SELECT MAX(game_date) FROM games WHERE status='FINAL' AND game_date < ? "
                        "AND (home=? OR away=?)", (game_date, team, team)).fetchone()[0]
    return (date.fromisoformat(game_date) - date.fromisoformat(last)).days if last else None


def load_matchup(conn, game_id):
    """Gather everything engine.predict needs for one game: the game row, and
    for each side the ratings, players (best BPM first) and rest days."""
    game = one(conn, "SELECT * FROM games WHERE id=?", (game_id,))
    sides = {}
    for side in ("home", "away"):
        code = game[side]   # the 3-letter team code, e.g. "BOS"
        t = one(conn, "SELECT * FROM teams WHERE code=?", (code,))
        sides[side] = {
            "code": code, "elo": t["elo"], "off": t["off_ewma"], "def": t["def_ewma"],
            "players": rows(conn, "SELECT id,name,pos,bpm,minutes,status FROM players WHERE team=? ORDER BY bpm DESC", (code,)),
            "days_since": days_since_last_game(conn, code, game["game_date"])}
    return game, sides


def check_status(status):
    if status not in engine.STATUS_WEIGHT:
        raise ValueError(f"Status must be one of {list(engine.STATUS_WEIGHT)}")


def predict_game(conn, game_id, overrides=None):
    """What-if prediction. `overrides` is {player_id: status}; it is applied to
    in-memory copies only; nothing is written, so saved state stays intact."""
    game, sides = load_matchup(conn, game_id)
    if game["status"] != "SCHEDULED":
        # A finished game's ratings have already been updated by its own result;
        # re-predicting it now would leak that result into the "prediction".
        raise ValueError("Game is final; see its stored pre-game snapshot instead")
    for status in (overrides or {}).values():
        check_status(status)
    for side in sides.values():
        for p in side["players"]:
            p["saved_status"] = p["status"]                                   # what is in the database
            p["status"] = (overrides or {}).get(p["id"], p["status"])         # what the user is trying out
    return {"game": game, **sides, "prediction": engine.predict(sides["home"], sides["away"])}


def save_statuses(conn, overrides):
    """Actually write the chosen statuses to the database (the Save button)."""
    for status in overrides.values():
        check_status(status)
    with conn:
        for pid, status in overrides.items():
            conn.execute("UPDATE players SET status=? WHERE id=?", (status, pid))


def next_game_probs(conn, teams, after_date):
    """For each team, the win probability in its next scheduled game dated
    AFTER `after_date`. Used to show how a result changes future odds."""
    out = {}
    for team in teams:
        nxt = conn.execute("SELECT id FROM games WHERE status='SCHEDULED' AND game_date > ? AND (home=? OR away=?) "
                           "ORDER BY game_date, id LIMIT 1", (after_date, team, team)).fetchone()
        if nxt:
            d = predict_game(conn, nxt["id"])
            is_home = d["game"]["home"] == team
            p = d["prediction"]["home_prob"]
            out[team] = {"opponent": d["game"]["away" if is_home else "home"], "home": is_home,
                         "win_prob": p if is_home else 1 - p}   # flip if the team is the visitor
    return out


def record_game_result(conn, game_id, home_pts, away_pts):
    """The post-game cascade: freeze the pre-game snapshot, update Elo + EWMA,
    and return before/after numbers (including next-game odds)."""
    game, sides = load_matchup(conn, game_id)
    if game["status"] == "FINAL":  # DUPLICATE GUARD: never apply one result twice
        raise ValueError("This game has already been recorded")
    teams = (game["home"], game["away"])
    # Ratings must be updated in date order, or a later game's result could
    # leak into the prediction of an earlier one. (*teams unpacks the pair so
    # the four ? placeholders each get one code.)
    if conn.execute("SELECT 1 FROM games WHERE status='SCHEDULED' AND game_date < ? AND (home IN (?,?) OR away IN (?,?))",
                    (game["game_date"], *teams, *teams)).fetchone():
        raise ValueError("Record this team's earlier unfinished games first")

    before_next = next_game_probs(conn, teams, game["game_date"])
    pred = engine.predict(sides["home"], sides["away"])  # PRE-game: must run before ratings change
    new = engine.apply_result(sides["home"], sides["away"], pred, home_pts, away_pts)

    with conn:  # all three writes succeed together or roll back together
        for side in ("home", "away"):
            n = new[side]
            conn.execute("UPDATE teams SET elo=?, off_ewma=?, def_ewma=? WHERE code=?",
                         (n["elo"], n["off"], n["def"], sides[side]["code"]))
        # "AND status='SCHEDULED'" is a second guard: if two requests race, only
        # the first can flip the game to FINAL; the second changes 0 rows.
        cur = conn.execute("UPDATE games SET status='FINAL', home_pts=?, away_pts=?, pre_home_elo=?, pre_away_elo=?, "
                           "pre_home_prob=? WHERE id=? AND status='SCHEDULED'",
                           (home_pts, away_pts, sides["home"]["elo"], sides["away"]["elo"], pred["home_prob"], game_id))
        if cur.rowcount != 1:   # rowcount = how many rows the UPDATE changed
            raise ValueError("This game has already been recorded")  # raising inside "with" undoes the writes
    after_next = next_game_probs(conn, teams, game["game_date"])   # now uses the NEW ratings and new rest days

    return {"home": game["home"], "away": game["away"], "home_pts": home_pts, "away_pts": away_pts,
            "pre_home_prob": pred["home_prob"],
            "ratings": {sides[s]["code"]: {"before": {k: sides[s][k] for k in ("elo", "off", "def")}, "after": new[s]}
                        for s in ("home", "away")},
            "next": {t: {"before": before_next.get(t), "after": after_next.get(t)} for t in teams}}
