"""Jazz Hands — shared settings."""

from __future__ import annotations

import os
from zoneinfo import ZoneInfo

BOT_NAME = "Jazz Hands"

# ESPN's id for the Utah Jazz (abbreviation on ESPN is "UTAH").
JAZZ_ESPN_ID = "26"

# Brand: Jazz purple + white.
PURPLE_HEX = "#4E008E"
PURPLE = 0x4E008E
LOSS_GRAY = 0x80848E

ET = ZoneInfo("America/New_York")   # ESPN's scoreboard dates are ET days
MT = ZoneInfo("America/Denver")

# Forum tags the bot applies, matched by name (case-insensitive) against the
# tags you create on the #game-day forum. Missing tags are simply skipped.
TAG_HOME = "Home"
TAG_AWAY = "Away"
TAG_WIN = "W"
TAG_LOSS = "L"
TAG_NATIONAL = "National TV"

NATIONAL_NETWORKS = {"ESPN", "ABC", "TNT", "NBC", "PEACOCK", "PRIME VIDEO",
                     "AMAZON PRIME VIDEO", "NBA TV"}

# ESPN abbreviations -> the ones fans actually use.
ABBR_FIX = {"UTAH": "UTA", "GS": "GSW", "NY": "NYK", "NO": "NOP",
            "SA": "SAS", "WSH": "WAS"}

POTG_HOURS = 12          # Player of the Game poll length
WP_MAX_WAITS = 3         # runs to wait for ESPN win-prob data before posting without the chart
STATE_PATH = os.environ.get("STATE_PATH", "state/games.json")


def env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes"}
