"""
ESPN data layer (public, unofficial, no key). Parses only what Jazz Hands needs.

Endpoints:
  scoreboard ?dates=YYYYMMDD  -> schedule, status, scores, records, TV
  summary    ?event=ID        -> injuries, box score, plays, winprobability
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime

import requests

from .config import ABBR_FIX, JAZZ_ESPN_ID, NATIONAL_NETWORKS

BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
HEADERS = {"User-Agent": "jazz-hands-discord-bot"}


def _get(url: str, params: dict | None = None) -> dict:
    last = None
    for attempt in range(3):
        try:
            r = requests.get(url, params=params, headers=HEADERS, timeout=15)
            r.raise_for_status()
            return r.json()
        except Exception as e:  # network blips are common; retry briefly
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"ESPN request failed: {url} {params} ({last})")


def scoreboard(date_yyyymmdd: str) -> dict:
    return _get(f"{BASE}/scoreboard", {"dates": date_yyyymmdd})


def summary(event_id: str) -> dict:
    return _get(f"{BASE}/summary", {"event": event_id})


# --- Parsing -----------------------------------------------------------------

def fix_abbr(abbr: str) -> str:
    return ABBR_FIX.get(abbr, abbr)


@dataclass
class Team:
    id: str
    abbr: str
    name: str        # "Los Angeles Lakers"
    short: str       # "Lakers"
    color: str       # "#552583"
    alt_color: str
    logo: str | None
    score: int | None
    record: str      # "4-17"
    split: str       # home/road record, e.g. "Home 3-8"


@dataclass
class Game:
    event_id: str
    start: datetime
    state: str           # "pre" | "in" | "post"
    completed: bool
    detail: str          # "Final", "Final/OT", "7:00 PM MST", ...
    jazz: Team
    opp: Team
    jazz_home: bool
    venue: str | None
    tv: list[str] = field(default_factory=list)
    national: bool = False

    @property
    def overtime(self) -> bool:
        return "OT" in self.detail.upper()

    @property
    def jazz_won(self) -> bool | None:
        if not self.completed or self.jazz.score is None or self.opp.score is None:
            return None
        return self.jazz.score > self.opp.score


def _hex(c: str | None, fallback: str) -> str:
    c = (c or "").strip().lstrip("#")
    return f"#{c}" if len(c) == 6 else fallback


def _record(comp: dict, home: bool) -> tuple[str, str]:
    overall, split = "", ""
    for r in comp.get("records") or []:
        name = (r.get("name") or r.get("type") or "").lower()
        if name in ("overall", "total"):
            overall = r.get("summary", "")
        elif home and name == "home":
            split = f"Home {r.get('summary', '')}"
        elif not home and name in ("road", "away"):
            split = f"Road {r.get('summary', '')}"
    return overall, split


def _team(comp: dict) -> Team:
    t = comp.get("team", {})
    home = comp.get("homeAway") == "home"
    overall, split = _record(comp, home)
    score = comp.get("score")
    if isinstance(score, dict):
        score = score.get("displayValue")
    try:
        score = int(score) if score not in (None, "") else None
    except (TypeError, ValueError):
        score = None
    logo = t.get("logo") or next((l.get("href") for l in t.get("logos", [])), None)
    return Team(
        id=str(t.get("id", "")),
        abbr=fix_abbr(t.get("abbreviation", "???")),
        name=t.get("displayName", "Unknown"),
        short=t.get("shortDisplayName") or t.get("name") or t.get("displayName", ""),
        color=_hex(t.get("color"), "#888888"),
        alt_color=_hex(t.get("alternateColor"), "#888888"),
        logo=logo,
        score=score,
        record=overall,
        split=split,
    )


def _broadcasts(comp: dict) -> tuple[list[str], bool]:
    names, national = [], False
    for b in comp.get("broadcasts") or []:
        for n in b.get("names") or []:
            if n not in names:
                names.append(n)
        if (b.get("market") or "").lower() == "national":
            national = True
    for gb in comp.get("geoBroadcasts") or []:
        n = (gb.get("media") or {}).get("shortName")
        if n and n not in names:
            names.append(n)
        if ((gb.get("market") or {}).get("type") or "").lower() == "national":
            national = True
    if any(n.upper() in NATIONAL_NETWORKS for n in names):
        national = True
    return names, national


def find_jazz_event(sb: dict, event_id: str | None = None) -> dict | None:
    for ev in sb.get("events", []):
        if event_id and str(ev.get("id")) != str(event_id):
            continue
        comps = ev.get("competitions", [{}])[0].get("competitors", [])
        if any(str(c.get("team", {}).get("id")) == JAZZ_ESPN_ID for c in comps):
            return ev
    return None


def parse_game(ev: dict) -> Game:
    comp = ev["competitions"][0]
    teams = {c.get("homeAway"): c for c in comp["competitors"]}
    home, away = _team(teams["home"]), _team(teams["away"])
    jazz_home = home.id == JAZZ_ESPN_ID
    status = (ev.get("status") or comp.get("status") or {}).get("type", {})
    tv, national = _broadcasts(comp)
    return Game(
        event_id=str(ev["id"]),
        start=datetime.fromisoformat(ev["date"].replace("Z", "+00:00")),
        state=status.get("state", "pre"),
        completed=bool(status.get("completed")),
        detail=status.get("shortDetail") or status.get("detail") or "",
        jazz=home if jazz_home else away,
        opp=away if jazz_home else home,
        jazz_home=jazz_home,
        venue=(comp.get("venue") or {}).get("fullName"),
        tv=tv,
        national=national,
    )


# --- Summary helpers ---------------------------------------------------------

def injuries(summ: dict, team_id: str, limit: int = 6) -> list[str]:
    """['Name (Out)', ...] for one team; skips anyone listed as Active."""
    out = []
    for block in summ.get("injuries") or []:
        if str((block.get("team") or {}).get("id")) != str(team_id):
            continue
        for inj in block.get("injuries") or []:
            status = inj.get("status") or ""
            if status.lower() == "active":
                continue
            name = (inj.get("athlete") or {}).get("displayName", "?")
            out.append(f"{name} ({status})" if status else name)
    return out[:limit]


def player_lines(summ: dict, team_id: str) -> list[dict]:
    """Box-score lines for one team, sorted by PTS+REB+AST (desc)."""
    rows = []
    for block in (summ.get("boxscore") or {}).get("players") or []:
        if str((block.get("team") or {}).get("id")) != str(team_id):
            continue
        for stats in block.get("statistics") or []:
            names = [n.upper() for n in (stats.get("names") or stats.get("labels") or [])]
            idx = {k: names.index(k) for k in ("PTS", "REB", "AST", "MIN") if k in names}
            for a in stats.get("athletes") or []:
                vals = a.get("stats") or []
                if a.get("didNotPlay") or not vals:
                    continue

                def num(k):
                    try:
                        return int(vals[idx[k]])
                    except (KeyError, IndexError, ValueError):
                        return 0

                pts, reb, ast = num("PTS"), num("REB"), num("AST")
                ath = a.get("athlete") or {}
                rows.append({
                    "name": ath.get("displayName", "?"),
                    "short": ath.get("shortName") or ath.get("displayName", "?"),
                    "pts": pts, "reb": reb, "ast": ast,
                    "impact": pts + reb + ast,
                })
    rows.sort(key=lambda r: (r["impact"], r["pts"]), reverse=True)
    return rows


def _clock_seconds(display: str) -> float:
    display = (display or "0").strip()
    try:
        if ":" in display:
            m, s = display.split(":", 1)
            return int(m) * 60 + float(s)
        return float(display)
    except ValueError:
        return 0.0


def elapsed_seconds(period: int, clock: str) -> float:
    """Game seconds elapsed at a play (12-min quarters, 5-min OTs)."""
    if period <= 4:
        return (period - 1) * 720 + (720 - _clock_seconds(clock))
    return 2880 + (period - 5) * 300 + (300 - _clock_seconds(clock))


def win_prob_series(summ: dict, jazz_home: bool) -> tuple[list[float], list[float], int]:
    """
    (x = elapsed game seconds, y = Jazz win probability, periods played).
    Empty lists if ESPN hasn't published win probability yet.
    """
    wp = summ.get("winprobability") or []
    plays = {str(p.get("id")): p for p in summ.get("plays") or []}
    xs, ys, periods = [0.0], [None], 4
    for row in wp:
        play = plays.get(str(row.get("playId")))
        hwp = row.get("homeWinPercentage")
        if play is None or hwp is None:
            continue
        period = int((play.get("period") or {}).get("number") or 1)
        periods = max(periods, period)
        x = elapsed_seconds(period, (play.get("clock") or {}).get("displayValue", "0"))
        y = float(hwp) if jazz_home else 1.0 - float(hwp)
        if x < xs[-1]:          # out-of-order safety
            continue
        xs.append(x)
        ys.append(y)
    if len(xs) < 3:
        return [], [], 4
    ys[0] = ys[1]               # anchor tip-off at the first known value
    return xs, ys, periods
