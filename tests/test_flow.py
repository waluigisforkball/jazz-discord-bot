"""
Offline tests: fake ESPN payloads (shaped like the real endpoints) and a fake
Discord client. Run: python -m pytest tests  (or python tests/test_flow.py)
"""

from __future__ import annotations

import json
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jazzhands import espn, run  # noqa: E402


def competitor(home, tid, abbr, name, short, color, alt, score, rec, split):
    return {"homeAway": "home" if home else "away", "score": str(score),
            "team": {"id": tid, "abbreviation": abbr, "displayName": name,
                     "shortDisplayName": short, "color": color, "alternateColor": alt,
                     "logo": None},
            "records": [{"name": "overall", "summary": rec},
                        {"name": "Home" if home else "Road", "summary": split}]}


def fake_scoreboard(state="post", completed=True, detail="Final/OT"):
    return {"events": [
        {"id": "999", "date": "2026-12-03T02:00Z",
         "competitions": [{"competitors": [competitor(True, "8", "DET", "Detroit Pistons", "Pistons",
                                                       "1d42ba", "c8102e", 99, "10-10", "5-5")]}],
         "status": {"type": {"state": state, "completed": completed}}},
        {"id": "401909890", "date": "2026-12-04T02:00Z",
         "status": {"type": {"state": state, "completed": completed, "shortDetail": detail}},
         "competitions": [{
             "venue": {"fullName": "Delta Center"},
             "broadcasts": [{"market": "national", "names": ["ESPN"]},
                            {"market": "home", "names": ["KJZZ"]}],
             "competitors": [
                 competitor(True, "26", "UTAH", "Utah Jazz", "Jazz", "4e008e", "79a3dc",
                            118, "5-17", "Home 4-8"),
                 competitor(False, "13", "LAL", "Los Angeles Lakers", "Lakers", "552583", "fdb927",
                            114, "14-8", "Road 6-5")]}]}]}


def fake_summary(periods=5):
    random.seed(4)
    plays, wp, hw = [], [], 0.45
    pid = 0
    for p in range(1, periods + 1):
        length = 720 if p <= 4 else 300
        for t in range(length, -1, -20):
            pid += 1
            hw = min(0.99, max(0.01, hw + random.uniform(-0.06, 0.06)))
            if p == 3 and t < 300:
                hw = max(0.06, hw - 0.04)   # dig a hole...
            if p >= 4:
                hw = min(0.99, hw + 0.02)   # ...and climb out
            clock = f"{t // 60}:{t % 60:02d}" if t >= 60 else f"{t}.0"
            plays.append({"id": str(pid), "period": {"number": p},
                          "clock": {"displayValue": clock}})
            wp.append({"playId": str(pid), "homeWinPercentage": round(hw, 3), "tiePercentage": 0})
    wp[-1]["homeWinPercentage"] = 1.0

    def ath(name, short, pts, reb, ast, dnp=False):
        return {"athlete": {"displayName": name, "shortName": short},
                "didNotPlay": dnp,
                "stats": [] if dnp else ["34", str(pts), "1-1", "1-1", "1-1", str(reb), str(ast),
                                         "0", "0", "0", "0", "0", "0", "+5"]}

    names = ["MIN", "PTS", "FG", "3PT", "FT", "REB", "AST", "TO", "STL", "BLK",
             "OREB", "DREB", "PF", "+/-"]
    return {
        "plays": plays, "winprobability": wp,
        "injuries": [{"team": {"id": "26"}, "injuries": [
            {"status": "Out", "athlete": {"displayName": "Walker Kessler"}},
            {"status": "Day-To-Day", "athlete": {"displayName": "Keyonte George"}}]},
            {"team": {"id": "13"}, "injuries": [
                {"status": "Out", "athlete": {"displayName": "Some Laker"}}]}],
        "boxscore": {"players": [{"team": {"id": "26"}, "statistics": [{"names": names, "athletes": [
            ath("Lauri Markkanen", "L. Markkanen", 31, 9, 2),
            ath("Keyonte George", "K. George", 22, 4, 8),
            ath("Ace Bailey", "A. Bailey", 15, 6, 1),
            ath("Isaiah Collier", "I. Collier", 8, 3, 9),
            ath("Bench Guy", "B. Guy", 0, 0, 0, dnp=True)]}]}]},
    }


class FakeDiscord:
    def __init__(self):
        self.calls = []

    def forum_tag_ids(self, forum_id):
        return {"home": "t_home", "away": "t_away", "w": "t_w", "l": "t_l", "national tv": "t_nat"}

    def app_emojis(self):
        return {"jazz": "<:jazz:1>", "team_lal": "<:team_lal:2>"}

    def create_forum_post(self, forum_id, name, message, tag_ids=None):
        self.calls.append(("create", name, message, tag_ids))
        return {"id": "T1"}

    def send(self, channel_id, payload, files=None):
        self.calls.append(("send", channel_id, payload, sorted(files or {})))
        return {"id": "M"}

    def edit_channel(self, channel_id, **fields):
        self.calls.append(("edit", channel_id, fields))
        return {}


def _run(monkey_sb, tmp_state, fake):
    espn_sb, espn_sum = espn.scoreboard, espn.summary
    run.Discord = lambda token: fake
    espn.scoreboard = lambda d: monkey_sb
    espn.summary = lambda e: fake_summary()
    os.environ.update(DISCORD_BOT_TOKEN="x", DISCORD_FORUM_ID="F", GAME_DATE="20261203")
    os.environ.pop("DRY_RUN", None)
    run.STATE_PATH = tmp_state
    try:
        return run.main()
    finally:
        espn.scoreboard, espn.summary = espn_sb, espn_sum


def test_parse_and_series():
    g = espn.parse_game(espn.find_jazz_event(fake_scoreboard()))
    assert g.jazz.abbr == "UTA" and g.opp.abbr == "LAL" and g.jazz_home
    assert g.national and g.tv == ["ESPN", "KJZZ"] and g.overtime and g.jazz_won
    xs, ys, periods = espn.win_prob_series(fake_summary(), g.jazz_home)
    assert periods == 5 and xs[-1] == 2880 + 300 and ys[-1] == 1.0
    assert all(b >= a for a, b in zip(xs, xs[1:]))
    top = espn.player_lines(fake_summary(), "26")
    assert top[0]["name"] == "Lauri Markkanen" and all(p["name"] != "Bench Guy" for p in top)


def test_full_game_day():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "games.json")
        fake = FakeDiscord()
        # morning: game scheduled -> thread opens, nothing else
        assert _run(fake_scoreboard("pre", False, "7:00 PM MST"), path, fake) == 0
        assert [c[0] for c in fake.calls] == ["create"]
        create = fake.calls[0]
        assert create[1].startswith("🎷 UTA vs LAL") and set(create[3]) == {"t_home", "t_nat"}
        assert "Walker Kessler (Out)" in json.dumps(create[2])
        # a second morning-ish run is a no-op
        assert _run(fake_scoreboard("pre", False, "7:00 PM MST"), path, fake) == 0
        assert len(fake.calls) == 1
        # game final -> card w/ chart, poll, rename + W tag
        assert _run(fake_scoreboard(), path, fake) == 0
        kinds = [c[0] for c in fake.calls]
        assert kinds == ["create", "send", "send", "edit"]
        card, poll, edit = fake.calls[1], fake.calls[2], fake.calls[3]
        assert card[3] == ["winprob.png"] and "WIN" in card[2]["embeds"][0]["title"]
        assert len(poll[2]["poll"]["answers"]) == 4
        assert edit[2]["name"].startswith("✅ UTA 118–114 LAL (OT)")
        assert set(edit[2]["applied_tags"]) == {"t_home", "t_nat", "t_w"}
        # and nothing repeats afterwards
        assert _run(fake_scoreboard(), path, fake) == 0
        assert len(fake.calls) == 4
        st = json.load(open(path))
        assert st["401909890"]["done"]


def test_chart_renders():
    xs, ys, periods = espn.win_prob_series(fake_summary(), True)
    from jazzhands import chart
    png = chart.render(xs, ys, periods, jazz_abbr="UTA", opp_abbr="LAL", jazz_logo=None,
                       opp_logo=None, opp_color="#552583", opp_color2="#fdb927",
                       title="UTA 118–114 LAL", badge="FINAL/OT",
                       out_path=os.environ.get("CHART_OUT"))
    assert png[:4] == b"\x89PNG"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
