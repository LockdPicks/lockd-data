"""Shared helpers: find the current season and load a season's file from data/ or data/history/."""
import os, glob
import pandas as pd

REMAP = {"OAK": "LV", "SD": "LAC", "STL": "LA", "LAR": "LA"}


def season_file(data, prefix, season):
    """Path of <prefix>_<season>.csv(.gz) in data/ or data/history/, or None."""
    for d in (data, os.path.join(data, "history")):
        for ext in (".csv", ".csv.gz"):
            p = os.path.join(d, f"{prefix}_{season}{ext}")
            if os.path.exists(p):
                return p
    return None


def read_season(data, prefix, season, **kw):
    p = season_file(data, prefix, season)
    return pd.read_csv(p, low_memory=False, **kw) if p else None


def all_seasons(data, prefix):
    out = set()
    for d in (data, os.path.join(data, "history")):
        for p in glob.glob(os.path.join(d, f"{prefix}_*.csv*")):
            s = os.path.basename(p)[len(prefix) + 1:].split(".")[0]
            if s.isdigit():
                out.add(int(s))
    return sorted(out)


def current_season(games):
    """Season of the next unplayed game; if none, the latest season in the file."""
    up = games[games.home_score.isna()]
    return int(up.season.min()) if len(up) else int(games.season.max())
