"""
Jazz Hands game-day runner. Safe to run as often as you like: every step is
idempotent and tracked in state/games.json.

  1. Jazz play today and no thread yet -> open a #game-day forum post with a preview card
  2. A tracked game went final         -> final card with linescore, rename thread to
                                          the score, add W/L tag

Env:
  DISCORD_BOT_TOKEN, DISCORD_FORUM_ID, BALLDONTLIE_API_KEY
  DRY_RUN=1            print payloads, post nothing, save no state
  GAME_DATE=YYYYMMDD   pretend today is this date (testing)
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone

from . import bdl
from .config import (BOT_NAME, ET, LOSS_GRAY, MT, PURPLE, STATE_PATH, TAG_AWAY,
                     TAG_HOME, TAG_LOSS, TAG_WIN, env_flag)
from .discord_api import Discord

FOOTER = {"text": f"{BOT_NAME} 🎷"}


# --- state -------------------------------------------------------------------
def load_state() -> dict:
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=45)).strftime("%Y-%m-%d")
    state = {k: v for k, v in state.items() if v.get("date", "9999") >= cutoff}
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


def short_date(dt: datetime | None, date_iso: str) -> str:
    d = dt.astimezone(MT) if dt else datetime.strptime(date_iso, "%Y-%m-%d")
    return f"{d.strftime('%b')} {d.day}"


def ot_label(g: bdl.Game) -> str:
    n = len(g.jazz_q) - 4
    return "" if n <= 0 else ("OT" if n == 1 else f"{n}OT")


def preview_title(g: bdl.Game, date_iso: str) -> str:
    sep = "vs" if g.jazz_home else "@"
    return f"🎷 {g.jazz.abbr} {sep} {g.opp.abbr} · {short_date(g.start, date_iso)}"


def final_title(g: bdl.Game, date_iso: str) -> str:
    mark = "✅" if g.jazz_won else "❌"
    ot = f" ({ot_label(g)})" if g.overtime else ""
    return (f"{mark} {g.jazz.abbr} {g.jazz.score}–{g.opp.score} {g.opp.abbr}{ot}"
            f" · {short_date(g.start, date_iso)}")


def preview_message(g: bdl.Game, rec: dict, e: Emoji) -> dict:
    where = "vs." if g.jazz_home else "@"
    lines = []
    if g.start:
        ts = int(g.start.timestamp())
        lines.append(f"🕖 **Tip-off:** <t:{ts}:F> (<t:{ts}:R>)")
    lines.append("🏠 Home game" if g.jazz_home else "✈️ Road game")
    jz, oz = rec["jazz"], rec["opp"]
    jazz_split = f"Home {jz[1]}" if g.jazz_home else f"Road {jz[2]}"
    opp_split = f"Road {oz[2]}" if g.jazz_home else f"Home {oz[1]}"
    fields = [
        {"name": f"{e.team('uta') or e.jazz()} Utah Jazz",
         "value": f"**{jz[0]}** · {jazz_split}", "inline": True},
        {"name": f"{e.team(g.opp.abbr)} {g.opp.name}".strip(),
         "value": f"**{oz[0]}** · {opp_split}", "inline": True},
    ]
    embed = {
        "title": f"{e.jazz()} Jazz {where} {g.opp.name}"[:256],
        "description": "\n".join(lines),
        "color": PURPLE,
        "fields": fields,
        "footer": FOOTER,
    }
    return {"embeds": [embed], "allowed_mentions": {"parse": []}}


def linescore(g: bdl.Game) -> str:
    n = max(len(g.jazz_q), len(g.opp_q))
    heads = (["Q1", "Q2", "Q3", "Q4"] + ["OT" if k == 0 else f"OT{k + 1}" for k in range(3)])[:n]
    pad = lambda qs: qs + [0] * (n - len(qs))

    def row(name, qs, total):
        return f"{name:<4}" + "".join(f"{q:>5}" for q in pad(qs)) + f"{total:>6}"

    lines = [f"{'':<4}" + "".join(f"{h:>5}" for h in heads) + f"{'T':>6}",
             row(g.jazz.abbr, g.jazz_q, g.jazz.score),
             row(g.opp.abbr, g.opp_q, g.opp.score)]
    return "```\n" + "\n".join(lines) + "\n```"


def final_message(g: bdl.Game, jazz_record: str, e: Emoji) -> dict:
    won = g.jazz_won
    status = "Final" + (f"/{ot_label(g)}" if g.overtime else "")
    desc = [f"{e.jazz()} **Utah Jazz {g.jazz.score}** — {g.opp.score} {g.opp.name} "
            f"{e.team(g.opp.abbr)}".rstrip(),
            f"*{status}* · Jazz now **{jazz_record}**"]
    if g.jazz_q and sum(g.jazz_q):
        desc.append(linescore(g))
    embed = {
        "title": f"{'✅ WIN' if won else '❌ LOSS'} — Jazz {g.jazz.score}–{g.opp.score}",
        "description": "\n".join(desc),
        "color": PURPLE if won else LOSS_GRAY,
        "footer": FOOTER,
    }
    return {"embeds": [embed], "allowed_mentions": {"parse": []}}


def tags_for(g: bdl.Game, tag_ids: dict[str, str], final: bool) -> list[str]:
    names = [TAG_HOME if g.jazz_home else TAG_AWAY]
    if final and g.jazz_won is not None:
        names.append(TAG_WIN if g.jazz_won else TAG_LOSS)
    return [tag_ids[n.lower()] for n in names if n.lower() in tag_ids]


# --- steps -------------------------------------------------------------------
def open_thread(dc, api, forum_id, g, date_iso, state, tag_ids, e, dry):
    rec = {"jazz": ("—", "—", "—"), "opp": ("—", "—", "—")}
    try:
        rec["jazz"] = bdl.record(api.season_games(g.jazz.id, g.season), g.jazz.id)
        rec["opp"] = bdl.record(api.season_games(g.opp.id, g.season), g.opp.id)
    except Exception as ex:
        print(f"[warn] records unavailable: {ex}")
    msg = preview_message(g, rec, e)
    name = preview_title(g, date_iso)
    if dry:
        print(f"[dry] create thread '{name}'\n{json.dumps(msg, indent=2, ensure_ascii=False)}")
        thread_id = "DRY"
    else:
        thread_id = dc.create_forum_post(forum_id, name, msg, tags_for(g, tag_ids, False))["id"]
        print(f"[ok] opened thread {thread_id}: {name}")
    state[str(g.id)] = {"date": date_iso, "thread_id": thread_id}


def finish_game(dc, api, g, st, tag_ids, e, dry):
    thread_id = st["thread_id"]
    if not st.get("final_posted"):
        try:
            jazz_rec = bdl.record(api.season_games(g.jazz.id, g.season), g.jazz.id,
                                  postseason=g.postseason)[0]
        except Exception as ex:
            print(f"[warn] record unavailable: {ex}")
            jazz_rec = "—"
        msg = final_message(g, jazz_rec, e)
        if dry:
            print(f"[dry] final card\n{json.dumps(msg, indent=2, ensure_ascii=False)}")
        else:
            dc.send(thread_id, msg)
        st["final_posted"] = True

    if not st.get("renamed"):
        name = final_title(g, st["date"])
        if dry:
            print(f"[dry] rename thread -> '{name}'")
        else:
            dc.edit_channel(thread_id, name=name, applied_tags=tags_for(g, tag_ids, True))
        st["renamed"] = True
    st["done"] = True
    print(f"[ok] wrapped up game {g.id}")


def main() -> int:
    dry = env_flag("DRY_RUN")
    raw = (os.environ.get("GAME_DATE") or datetime.now(ET).strftime("%Y%m%d")).replace("-", "")
    today = f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"
    state = load_state()
    api = bdl.BDL()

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
    cached = {}                               # game data already fetched this run
    games = api.games_on(today)
    if not games:
        print(f"[info] no Jazz game on {today}")
    for raw_g in games:
        g = bdl.parse_game(raw_g)
        cached[str(g.id)] = raw_g
        if str(g.id) not in state:
            connect()
            open_thread(dc, api, forum_id, g, today, state, tag_ids, e, dry)

    # 2) wrap up any tracked game that has gone final
    failed = False
    for game_id, st in state.items():
        if st.get("done"):
            continue
        g = bdl.parse_game(cached.get(game_id) or api.game(game_id))
        if g.completed:
            connect()
            try:
                finish_game(dc, api, g, st, tag_ids, e, dry)
            except Exception as ex:  # keep progress flags; retry next run
                print(f"[error] game {game_id}: {ex}")
                failed = True
        else:
            print(f"[info] {g.jazz.abbr} vs {g.opp.abbr}: {g.status}")

    if dry:
        print("[dry] state not saved:\n" + json.dumps(state, indent=2))
    else:
        save_state(state)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
