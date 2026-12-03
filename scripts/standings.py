"""
standings.py — Western Conference standings, posted Mondays to #analytics.

Built from balldontlie's free games data: counts every finished regular-season
game this season. Order is by win %; official NBA tiebreakers aren't applied.
"""

from __future__ import annotations

import os
import sys
import time
from datetime import datetime

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jazzhands.config import ET, JAZZ_BDL_ID, PURPLE  # noqa: E402

API = "https://api.balldontlie.io/v1"
WEBHOOK_URL = os.environ["WEBHOOK_ANALYTICS"]
HEADERS = {"Authorization": os.environ["BALLDONTLIE_API_KEY"]}


def current_season() -> int:
    now = datetime.now(ET)
    return now.year if now.month >= 10 else now.year - 1


def all_games(season: int) -> list[dict]:
    games, cursor = [], None
    while True:
        params = [("seasons[]", season), ("per_page", 100)]
        if cursor:
            params.append(("cursor", cursor))
        for attempt in range(4):
            r = requests.get(f"{API}/games", params=params, headers=HEADERS, timeout=20)
            if r.status_code != 429:
                break
            time.sleep(20 * (attempt + 1))
        r.raise_for_status()
        data = r.json()
        games += data.get("data", [])
        cursor = (data.get("meta") or {}).get("next_cursor")
        if not cursor:
            return games
        time.sleep(13)          # free tier: 5 requests/minute


def west_table(games: list[dict]) -> list[dict]:
    teams: dict[int, dict] = {}
    for g in games:
        if g.get("postseason") or not str(g.get("status", "")).lower().startswith("final"):
            continue
        for side, other in (("home", "visitor"), ("visitor", "home")):
            t = g[f"{side}_team"]
            row = teams.setdefault(t["id"], {"id": t["id"], "name": t["full_name"],
                                             "conf": t.get("conference"), "w": 0, "l": 0})
            won = (g[f"{side}_team_score"] or 0) > (g[f"{other}_team_score"] or 0)
            row["w" if won else "l"] += 1
    west = [t for t in teams.values() if t["conf"] == "West"]
    for t in west:
        gp = t["w"] + t["l"]
        t["pct"] = t["w"] / gp if gp else 0.0
    west.sort(key=lambda t: (t["pct"], t["w"]), reverse=True)
    if west:
        lead = west[0]
        for t in west:
            t["gb"] = ((lead["w"] - t["w"]) + (t["l"] - lead["l"])) / 2
    return west


def post(west: list[dict]) -> None:
    lines, seed_note = [], ""
    for i, t in enumerate(west, 1):
        gb = "—" if t["gb"] == 0 else f"{t['gb']:g}"
        line = f"{i}. {t['name']} ({t['w']}-{t['l']}, {t['pct']:.3f}) GB: {gb}"
        if t["id"] == JAZZ_BDL_ID:
            line = f"**{line} ← 🎷**"
            seed_note = ("✅ Playoff seed" if i <= 6 else
                         "🎯 Play-In spot" if i <= 10 else "📉 Outside the picture") + f" (#{i})"
        lines.append(line)
    embed = {
        "title": "📊 Western Conference Standings",
        "description": f"{seed_note}\n\n" + "\n".join(lines),
        "color": PURPLE,
        "footer": {"text": "Jazz Hands 🎷 • Mondays • by win % (no tiebreakers)"},
    }
    r = requests.post(WEBHOOK_URL, json={"username": "Jazz Hands", "embeds": [embed]}, timeout=20)
    r.raise_for_status()
    print("✅ Standings posted")


if __name__ == "__main__":
    west = west_table(all_games(current_season()))
    if not west:
        print("No finished games yet this season.")
    else:
        post(west)
