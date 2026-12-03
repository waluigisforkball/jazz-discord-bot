"""
Jazz Hands game-day runner. Safe to run as often as you like: every step is
idempotent and tracked in state/games.json.

  1. Jazz play today and no thread yet  -> open a #game-day forum post with a preview card
  2. A tracked game went final          -> final card + win-prob chart, Player of the
                                           Game poll, rename thread to the score, W/L tag

Env:
  DISCORD_BOT_TOKEN, DISCORD_FORUM_ID   required (unless DRY_RUN)
  DRY_RUN=1                             print payloads / save chart, touch nothing
  GAME_DATE=YYYYMMDD                    pretend today is this date (testing)
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone

from . import chart, espn
from .config import (BOT_NAME, ET, LOSS_GRAY, MT, POTG_HOURS, PURPLE, STATE_PATH,
                     TAG_AWAY, TAG_HOME, TAG_LOSS, TAG_NATIONAL, TAG_WIN,
                     WP_MAX_WAITS, env_flag)
from .discord_api import Discord

FOOTER = {"text": f"{BOT_NAME} 🎷 • data via ESPN"}


# --- state -------------------------------------------------------------------
def load_state() -> dict:
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=45)).strftime("%Y%m%d")
    state = {k: v for k, v in state.items() if v.get("date", "99999999") >= cutoff}
    os.makedirs(os.path.dirname(STATE_PATH) or ".", exist_ok=True)
    with open(STATE_PATH, "w") as f:
        json.dump(state, f, indent=2, sort_keys=True)
        f.write("\n")


# --- formatting --------------------------------------------------------------
class Emoji:
    """Custom app emojis when uploaded, plain fallbacks otherwise."""

    def __init__(self, table: dict[str, str]):
        self.t = table

    def jazz(self) -> str:
        return self.t.get("jazz", "🎷")

    def team(self, abbr: str) -> str:
        return self.t.get(f"team_{abbr.lower()}", "")


def short_date(dt: datetime) -> str:
    d = dt.astimezone(MT)
    return f"{d.strftime('%b')} {d.day}"


def preview_title(g: espn.Game) -> str:
    sep = "vs" if g.jazz_home else "@"
    return f"🎷 {g.jazz.abbr} {sep} {g.opp.abbr} · {short_date(g.start)}"


def final_title(g: espn.Game) -> str:
    mark = "✅" if g.jazz_won else "❌"
    ot = f" ({g.detail.split('/')[-1]})" if g.overtime else ""
    return (f"{mark} {g.jazz.abbr} {g.jazz.score}–{g.opp.score} {g.opp.abbr}{ot}"
            f" · {short_date(g.start)}")


def team_line(e: Emoji, t: espn.Team) -> str:
    bits = [f"**{t.record}**" if t.record else "", t.split]
    return " · ".join(b for b in bits if b) or "—"


def preview_message(g: espn.Game, inj_jazz: list[str], inj_opp: list[str], e: Emoji) -> dict:
    ts = int(g.start.timestamp())
    where = "vs." if g.jazz_home else "@"
    lines = [f"🕖 **Tip-off:** <t:{ts}:F> (<t:{ts}:R>)"]
    if g.tv:
        lines.append(f"📺 **Watch:** {', '.join(g.tv)}")
    if g.venue:
        lines.append(f"📍 **Where:** {g.venue}")
    fields = [
        {"name": f"{e.team('uta') or e.jazz()} Utah Jazz".strip(),
         "value": team_line(e, g.jazz), "inline": True},
        {"name": f"{e.team(g.opp.abbr)} {g.opp.name}".strip(),
         "value": team_line(e, g.opp), "inline": True},
    ]
    if inj_jazz or inj_opp:
        inj = []
        if inj_jazz:
            inj.append(f"**UTA:** {', '.join(inj_jazz)}")
        if inj_opp:
            inj.append(f"**{g.opp.abbr}:** {', '.join(inj_opp)}")
        fields.append({"name": "🩹 Injury report", "value": "\n".join(inj)[:1024], "inline": False})
    embed = {
        "title": f"{e.jazz()} Jazz {where} {g.opp.name}"[:256],
        "description": "\n".join(lines),
        "color": PURPLE,
        "fields": fields,
        "footer": FOOTER,
    }
    return {"embeds": [embed], "allowed_mentions": {"parse": []}}


def final_message(g: espn.Game, top: list[dict], e: Emoji, wp_note: str | None,
                  has_chart: bool) -> dict:
    won = g.jazz_won
    result = "WIN" if won else "LOSS"
    perf = [f"**{p['name']}** — {p['pts']} PTS · {p['reb']} REB · {p['ast']} AST"
            for p in top[:3]]
    desc = [f"{e.jazz()} **Utah Jazz {g.jazz.score}** — {g.opp.score} {g.opp.name} "
            f"{e.team(g.opp.abbr)}".rstrip(),
            f"*{g.detail}* · Jazz now **{g.jazz.record}**" if g.jazz.record else f"*{g.detail}*"]
    embed = {
        "title": f"{'✅' if won else '❌'} {result} — Jazz {g.jazz.score}–{g.opp.score}",
        "description": "\n".join(desc),
        "color": PURPLE if won else LOSS_GRAY,
        "fields": [],
        "footer": FOOTER,
    }
    if perf:
        embed["fields"].append({"name": "⭐ Top performers", "value": "\n".join(perf), "inline": False})
    if wp_note:
        embed["fields"].append({"name": "📈 Win probability", "value": wp_note, "inline": False})
    if has_chart:
        embed["image"] = {"url": "attachment://winprob.png"}
    return {"embeds": [embed], "allowed_mentions": {"parse": []}}


def poll_message(top: list[dict]) -> dict | None:
    options = top[:4]
    if len(options) < 2:
        return None
    return {
        "poll": {
            "question": {"text": "🎷 Jazz Player of the Game?"},
            "answers": [{"poll_media": {
                "text": f"{p['short']} ({p['pts']}/{p['reb']}/{p['ast']})"[:55]}}
                for p in options],
            "duration": POTG_HOURS,
            "allow_multiselect": False,
        },
        "allowed_mentions": {"parse": []},
    }


def wp_summary(xs, ys, won: bool) -> str:
    q = lambda n: f"Q{n}" if n <= 4 else ("OT" if n == 5 else f"{n - 4}OT")
    if won:
        lo, p = chart.low_point(xs, ys)
        return f"Jazz low point: **{lo:.0%}** in {q(p)}" + (" — comeback! 🔥" if lo <= 0.15 else "")
    hi, p = chart.high_point(xs, ys)
    return f"Jazz high point: **{hi:.0%}** in {q(p)}" + (" — let one slip 😩" if hi >= 0.85 else "")


def tags_for(g: espn.Game, tag_ids: dict[str, str], final: bool) -> list[str]:
    names = [TAG_HOME if g.jazz_home else TAG_AWAY]
    if g.national:
        names.append(TAG_NATIONAL)
    if final and g.jazz_won is not None:
        names.append(TAG_WIN if g.jazz_won else TAG_LOSS)
    return [tag_ids[n.lower()] for n in names if n.lower() in tag_ids]


# --- steps -------------------------------------------------------------------
def open_thread(dc, forum_id, g, state, tag_ids, e, dry):
    try:
        summ = espn.summary(g.event_id)
        inj_j = espn.injuries(summ, g.jazz.id)
        inj_o = espn.injuries(summ, g.opp.id)
    except Exception as ex:
        print(f"[warn] injuries unavailable: {ex}")
        inj_j, inj_o = [], []
    msg = preview_message(g, inj_j, inj_o, e)
    name = preview_title(g)
    if dry:
        print(f"[dry] create thread '{name}'\n{json.dumps(msg, indent=2, ensure_ascii=False)}")
        thread_id = "DRY"
    else:
        thread = dc.create_forum_post(forum_id, name, msg, tags_for(g, tag_ids, final=False))
        thread_id = thread["id"]
        print(f"[ok] opened thread {thread_id}: {name}")
    state[g.event_id] = {"date": g.start.astimezone(ET).strftime("%Y%m%d"),
                         "thread_id": thread_id, "wp_waits": 0}


def finish_game(dc, g, st, tag_ids, e, dry):
    thread_id = st["thread_id"]
    summ = espn.summary(g.event_id)
    top = espn.player_lines(summ, g.jazz.id)

    if not st.get("final_posted"):
        xs, ys, periods = espn.win_prob_series(summ, g.jazz_home)
        if not xs and st.get("wp_waits", 0) < WP_MAX_WAITS:
            st["wp_waits"] = st.get("wp_waits", 0) + 1
            print(f"[wait] no win-prob data yet ({st['wp_waits']}/{WP_MAX_WAITS})")
            return
        png = None
        if xs:
            badge = "FINAL" + (f"/{g.detail.split('/')[-1]}" if g.overtime else "")
            png = chart.render(
                xs, ys, periods, jazz_abbr=g.jazz.abbr, opp_abbr=g.opp.abbr,
                jazz_logo=g.jazz.logo, opp_logo=g.opp.logo,
                opp_color=g.opp.color, opp_color2=g.opp.alt_color,
                title=f"{g.jazz.abbr} {g.jazz.score}–{g.opp.score} {g.opp.abbr}",
                badge=badge, out_path="winprob.png" if dry else None)
        note = wp_summary(xs, ys, bool(g.jazz_won)) if xs else None
        msg = final_message(g, top, e, note, has_chart=png is not None)
        if dry:
            print(f"[dry] final card\n{json.dumps(msg, indent=2, ensure_ascii=False)}")
        else:
            dc.send(thread_id, msg, files={"winprob.png": png} if png else None)
        st["final_posted"] = True

    if not st.get("poll_posted"):
        poll = poll_message(top)
        if poll:
            if dry:
                print(f"[dry] poll\n{json.dumps(poll, indent=2, ensure_ascii=False)}")
            else:
                dc.send(thread_id, poll)
        st["poll_posted"] = True

    if not st.get("renamed"):
        name = final_title(g)
        if dry:
            print(f"[dry] rename thread -> '{name}'")
        else:
            dc.edit_channel(thread_id, name=name, applied_tags=tags_for(g, tag_ids, final=True))
        st["renamed"] = True
    st["done"] = True
    print(f"[ok] wrapped up {g.event_id}")


def main() -> int:
    dry = env_flag("DRY_RUN")
    today = os.environ.get("GAME_DATE") or datetime.now(ET).strftime("%Y%m%d")
    state = load_state()

    dc = forum_id = None
    tag_ids, e = {}, Emoji({})
    if not dry:
        dc = Discord(os.environ["DISCORD_BOT_TOKEN"])
        forum_id = os.environ["DISCORD_FORUM_ID"]

    def connect():
        nonlocal tag_ids, e
        if dc and not tag_ids:
            tag_ids = dc.forum_tag_ids(forum_id)
            try:
                e = Emoji(dc.app_emojis())
            except Exception as ex:
                print(f"[warn] emojis unavailable: {ex}")

    # 1) today's preview thread
    ev = espn.find_jazz_event(espn.scoreboard(today))
    if ev is None:
        print(f"[info] no Jazz game on {today}")
    else:
        g = espn.parse_game(ev)
        if g.event_id not in state:
            connect()
            open_thread(dc, forum_id, g, state, tag_ids, e, dry)

    # 2) wrap up any tracked game that has gone final
    failed = False
    for event_id, st in state.items():
        if st.get("done"):
            continue
        ev = espn.find_jazz_event(espn.scoreboard(st["date"]), event_id)
        if ev is None:
            continue
        g = espn.parse_game(ev)
        if g.completed:
            connect()
            try:
                finish_game(dc, g, st, tag_ids, e, dry)
            except Exception as ex:  # keep progress flags; retry next run
                print(f"[error] {event_id}: {ex}")
                failed = True
        else:
            print(f"[info] {g.jazz.abbr} vs {g.opp.abbr}: {g.detail or g.state}")

    if dry:
        print("[dry] state not saved:\n" + json.dumps(state, indent=2))
    else:
        save_state(state)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
