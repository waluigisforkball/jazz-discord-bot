"""Jazz Hands — shared settings."""

from __future__ import annotations

import os
from zoneinfo import ZoneInfo

BOT_NAME = "Jazz Hands"

# balldontlie team id for the Utah Jazz (ids are alphabetical by city; UTA = 29).
JAZZ_BDL_ID = 29

# Brand: Jazz purple + white.
PURPLE = 0x4E008E
LOSS_GRAY = 0x80848E

ET = ZoneInfo("America/New_York")   # NBA game dates are ET days
MT = ZoneInfo("America/Denver")

# Forum tags the bot applies, matched by name (case-insensitive) against the
# tags on the #game-day forum. Missing tags are simply skipped.
TAG_HOME = "Home"
TAG_AWAY = "Away"
TAG_WIN = "W"
TAG_LOSS = "L"

STATE_PATH = os.environ.get("STATE_PATH", "state/games.json")


def env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes"}
