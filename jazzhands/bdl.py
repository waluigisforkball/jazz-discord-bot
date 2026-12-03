"""
balldontlie data layer (free tier: teams, players, games; 5 requests/min).
Docs: https://docs.balldontlie.io  — key goes in the Authorization header.

Free-tier games include status, tip-off time, final and quarter-by-quarter
scores. Records are computed by counting this season's finished games.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import requests

from .config import JAZZ_BDL_ID

API = "https://api.balldontlie.io/v1"


class BDL:
    def __init__(self, api_key: str | None = None):
        self.s = requests.Session()
        self.s.headers.update({"Authorization": api_key or os.environ["BALLDONTLIE_API_KEY"]})

    def _get(self, path: str, params=None) -> dict:
        for attempt in range(4):
            r = self.s.get(f"{API}{path}", params=params, timeout=20)
            if r.status_code == 429:          # free tier: 5/min — wait it out
                time.sleep(15 * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"balldontlie {path} -> {r.status_code}: {r.text[:300]}")
            return r.json()
        raise RuntimeError(f"balldontlie {path}: rate limited repeatedly")

    def games_on(self, date_iso: str) -> list[dict]:
        """Jazz games on a date (YYYY-MM-DD)."""
        data = self._get("/games", [("dates[]", date_iso), ("team_ids[]", JAZZ_BDL_ID)])
        return data.get("data", [])

    def game(self, game_id: int | str) -> dict:
        return self._get(f"/games/{game_id}").get("data", {})

    def season_games(self, team_id: int, season: int) -> list[dict]:
        out, cursor = [], None
        for _ in range(3):                    # 82 games fit in one page of 100
            params = [("team_ids[]", team_id), ("seasons[]", season), ("per_page", 100)]
            if cursor:
                params.append(("cursor", cursor))
            data = self._get("/games", params)
            out += data.get("data", [])
            cursor = (data.get("meta") or {}).get("next_cursor")
            if not cursor:
                break
        return out


# --- parsing -----------------------------------------------------------------

@dataclass
class Team:
    id: int
    abbr: str
    name: str        # "Los Angeles Lakers"
    short: str       # "Lakers"
    score: int | None


@dataclass
class Game:
    id: int
    season: int
    start: datetime | None
    status: str
    period: int
    jazz: Team
    opp: Team
    jazz_home: bool
    jazz_q: list[int]       # points per quarter / OT played
    opp_q: list[int]
    postseason: bool

    @property
    def completed(self) -> bool:
        return self.status.lower().startswith("final")

    @property
    def overtime(self) -> bool:
        return len(self.jazz_q) > 4

    @property
    def jazz_won(self) -> bool | None:
        if not self.completed or self.jazz.score is None or self.opp.score is None:
            return None
        return self.jazz.score > self.opp.score


def _team(t: dict, score) -> Team:
    return Team(id=int(t.get("id", 0)), abbr=t.get("abbreviation", "???"),
                name=t.get("full_name") or t.get("name", "Unknown"),
                short=t.get("name") or t.get("full_name", ""),
                score=int(score) if isinstance(score, (int, float)) else None)


def _quarters(g: dict, side: str) -> list[int]:
    qs = [g.get(f"{side}_q{i}") for i in range(1, 5)]
    qs += [g.get(f"{side}_ot{i}") for i in range(1, 4)]
    while qs and qs[-1] is None:
        qs.pop()
    return [int(q or 0) for q in qs]


def _start(g: dict) -> datetime | None:
    for key in ("datetime", "status"):         # scheduled games put the tip time in status
        v = g.get(key)
        if isinstance(v, str) and "T" in v:
            try:
                return datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone(timezone.utc)
            except ValueError:
                pass
    return None


def parse_game(g: dict) -> Game:
    home, away = g["home_team"], g["visitor_team"]
    jazz_home = int(home["id"]) == JAZZ_BDL_ID
    h = _team(home, g.get("home_team_score"))
    v = _team(away, g.get("visitor_team_score"))
    return Game(
        id=int(g["id"]), season=int(g.get("season", 0)), start=_start(g),
        status=str(g.get("status") or ""), period=int(g.get("period") or 0),
        jazz=h if jazz_home else v, opp=v if jazz_home else h, jazz_home=jazz_home,
        jazz_q=_quarters(g, "home" if jazz_home else "visitor"),
        opp_q=_quarters(g, "visitor" if jazz_home else "home"),
        postseason=bool(g.get("postseason")),
    )


def record(games: list[dict], team_id: int, postseason: bool = False) -> tuple[str, str, str]:
    """(overall 'W-L', home 'W-L', road 'W-L') from finished games."""
    tally = {"all": [0, 0], "home": [0, 0], "road": [0, 0]}
    for g in games:
        if not str(g.get("status", "")).lower().startswith("final"):
            continue
        if bool(g.get("postseason")) != postseason:
            continue
        home = int(g["home_team"]["id"]) == team_id
        mine = g.get("home_team_score" if home else "visitor_team_score") or 0
        theirs = g.get("visitor_team_score" if home else "home_team_score") or 0
        idx = 0 if mine > theirs else 1
        tally["all"][idx] += 1
        tally["home" if home else "road"][idx] += 1
    f = lambda k: f"{tally[k][0]}-{tally[k][1]}"
    return f("all"), f("home"), f("road")
