
# ProbablyHoops

An independent basketball matchup win-probability predictor and injury-impact simulator.
Python standard library only (no installs). Sample data uses fictional player names.

## Run locally

    python -m src.server

Then open http://127.0.0.1:8000 (Python 3.9+).

## Project structure

    probablyhoops/
      src/
        __init__.py     marks src as a Python package
        engine.py       prediction math (pure functions)
        db.py           SQLite schema, seed data, queries, post-game cascade
        server.py       HTTP API + serves the static files
      static/
        index.html      page structure
        style.css       look and layout
        app.js          browser behaviour (fetches data, draws it, handles clicks)
      requirements.txt  (empty of packages; hosts look for it)
      render.yaml       deployment settings for Render
      .gitignore        keeps the local database out of Git
      README.md

## Disclaimer

ProbablyHoops is an independent analytics tool and is not affiliated with or endorsed by the NBA or any team.
