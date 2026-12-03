"""
One-time (re-runnable) upload of custom emojis to the Jazz Hands application.

Drop PNGs in /emojis and run the "Upload emojis" workflow. The filename becomes
the emoji name, and the bot looks for these names:

  jazz.png        Jazz icon used on cards and titles (falls back to 🎷)
  team_uta.png    optional; team_<abbr>.png for opponents, e.g. team_lal.png,
                  team_den.png (abbreviations: UTA, GSW, NYK, NOP, SAS, WAS...)

Rules from Discord: 2-32 chars (letters, numbers, _), PNG under 256 KB,
square ~128x128 looks best. Existing names are skipped, never overwritten.
"""

from __future__ import annotations

import os
import re
import sys

from .discord_api import Discord

FOLDER = "emojis"
NAME_OK = re.compile(r"^[A-Za-z0-9_]{2,32}$")


def main() -> int:
    dc = Discord(os.environ["DISCORD_BOT_TOKEN"])
    have = dc.app_emojis()
    files = sorted(f for f in os.listdir(FOLDER) if f.lower().endswith(".png"))
    if not files:
        print("No PNGs in /emojis — nothing to upload.")
        return 0
    bad = 0
    for fn in files:
        name = os.path.splitext(fn)[0]
        path = os.path.join(FOLDER, fn)
        if not NAME_OK.match(name):
            print(f"[skip] {fn}: name must be 2-32 letters/numbers/_"); bad += 1; continue
        if name in have:
            print(f"[skip] {name}: already uploaded"); continue
        if os.path.getsize(path) > 256 * 1024:
            print(f"[skip] {fn}: over 256 KB"); bad += 1; continue
        with open(path, "rb") as f:
            dc.upload_app_emoji(name, f.read())
        print(f"[ok] uploaded :{name}:")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
