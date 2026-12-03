"""
Offline tests: fake balldontlie payloads (shaped like the real /v1/games
response) and a fake Discord client. Run: python tests/test_flow.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("BALLDONTLIE_API_KEY", "test")

from jazzhands import bdl, run  # noqa: E402

UTA = {"id": 29, "abbreviation": "UTA", "full_name": "Utah Jazz", "name": "Jazz",
       "conference": "West"}
LAL = {"id": 14, "abbreviation": "LAL", "full_name": "Los Angeles Lakers", "name": "Lakers",
       "conference": "West"}


def game(status="Final", gid=101, home=UTA, away=LAL, hs=118, vs=114, ot=True):
    g = {"id": gid, "date": "2026-12-03", "season": 2026, "datetime": "2026-12-04T02:00:00Z",
         "status": status, "period": 5 if ot else 4, "postseason": False,
         "home_team": home, "visitor_team": away,
         "home_team_score": hs, "visitor_team_score": vs,
         "home_q1": 29, "home_q2": 27, "home_q3": 22, "home_q4": 28,
         "visitor_q1": 34, "visitor_q2": 20, "visitor_q3": 22, "visitor_q4": 30}
    if ot:
        g.update(home_ot1=12, visitor_ot1=8)
    if status != "Final":
        for k in list(g):
            if "_q" in k or "_ot" in k:
                g[k] = None
        g.update(home_team_score=0, visitor_team_score=0, period=0)
    return g


SEASON = [game(gid=1, hs=100, vs=90, ot=False),                       # W home
          game(gid=2, home=LAL, away=UTA, hs=110, vs=100, ot=False),  # L road
          game(gid=3, hs=95, vs=99, ot=False)]                        # L home


class FakeAPI:
    def __init__(self, today):
        self.today = today
        self.calls = 0

    def games_on(self, d):
        self.calls += 1
        return [self.today]

    def game(self, gid):
        self.calls += 1
        return self.today

    def season_games(self, team_id, season):
        self.calls += 1
        return SEASON


class FakeDiscord:
    def __init__(self):
        self.calls = []

    def forum_tag_ids(self, forum_id):
        return {"home": "t_home", "away": "t_away", "w": "t_w", "l": "t_l"}

    def app_emojis(self):
        return {"jazz": "<:jazz:1>", "team_lal": "<:team_lal:2>"}

    def create_forum_post(self, forum_id, name, message, tag_ids=None):
        self.calls.append(("create", name, message, tag_ids))
        return {"id": "T1"}

    def send(self, channel_id, payload, files=None):
        self.calls.append(("send", channel_id, payload))
        return {"id": "M"}

    def edit_channel(self, channel_id, **fields):
        self.calls.append(("edit", channel_id, fields))
        return {}


def _run(today_game, state_path, fake, api_box):
    api = FakeAPI(today_game)
    api_box.append(api)
    run.bdl.BDL = lambda: api
    run.Discord = lambda token: fake
    os.environ.update(DISCORD_BOT_TOKEN="x", DISCORD_FORUM_ID="F", GAME_DATE="20261203")
    os.environ.pop("DRY_RUN", None)
    run.STATE_PATH = state_path
    return run.main()


def test_parse():
    g = bdl.parse_game(game())
    assert g.jazz.abbr == "UTA" and g.opp.abbr == "LAL" and g.jazz_home
    assert g.completed and g.overtime and g.jazz_won
    assert g.jazz_q == [29, 27, 22, 28, 12] and g.opp_q == [34, 20, 22, 30, 8]
    assert g.start.isoformat().startswith("2026-12-04T02:00")
    assert bdl.record(SEASON, 29) == ("1-2", "1-1", "0-1")
    assert bdl.record(SEASON, 14) == ("2-1", "1-0", "1-1")
    pre = bdl.parse_game(game("2026-12-04T02:00:00Z"))
    assert not pre.completed and pre.jazz_won is None


def test_full_game_day():
    with tempfile.TemporaryDirectory() as d:
        path, fake, apis = os.path.join(d, "games.json"), FakeDiscord(), []
        # morning: scheduled -> thread opens
        assert _run(game("2026-12-04T02:00:00Z"), path, fake, apis) == 0
        assert [c[0] for c in fake.calls] == ["create"]
        _, name, msg, tags = fake.calls[0]
        assert name == "🎷 UTA vs LAL · Dec 3" and tags == ["t_home"]
        blob = json.dumps(msg, ensure_ascii=False)
        assert "**1-2** · Home 1-1" in blob and "**2-1** · Road 1-1" in blob
        assert apis[-1].calls <= 4                  # stays under the free 5/min limit
        # repeat run: no-op
        assert _run(game("2026-12-04T02:00:00Z"), path, fake, apis) == 0
        assert len(fake.calls) == 1
        # final -> card + rename
        assert _run(game(), path, fake, apis) == 0
        assert [c[0] for c in fake.calls] == ["create", "send", "edit"]
        card, edit = fake.calls[1][2]["embeds"][0], fake.calls[2][2]
        assert card["title"] == "✅ WIN — Jazz 118–114" and "OT" in card["description"]
        assert "UTA    29   27   22   28   12   118" in card["description"]
        assert edit["name"] == "✅ UTA 118–114 LAL (OT) · Dec 3"
        assert set(edit["applied_tags"]) == {"t_home", "t_w"}
        assert apis[-1].calls <= 4
        # nothing repeats afterwards
        assert _run(game(), path, fake, apis) == 0
        assert len(fake.calls) == 3


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
