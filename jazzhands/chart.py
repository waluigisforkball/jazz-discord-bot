"""
Jazz win-probability "squiggle" — adapted from Squiggle's chart.py.

One game, Jazz-centric: the line is Jazz win probability, so up = good.
Gradient runs from the opponent's color (bottom) to Jazz purple (top), so the
squiggle turns purple as the Jazz take control. White background to match the
purple-and-white brand.
"""

from __future__ import annotations

import colorsys
import io
import urllib.request

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import LineCollection
from matplotlib.offsetbox import AnnotationBbox, OffsetImage

from .config import BOT_NAME, PURPLE_HEX

BG = "#ffffff"
MID = "#d9d4e3"       # 50% line, faint lavender-gray
TEXT = "#1d1430"
SUBTLE = "#8b8499"

plt.rcParams.update({
    "figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG,
    "text.color": TEXT, "axes.edgecolor": MID,
    "xtick.color": SUBTLE, "ytick.color": SUBTLE, "axes.labelcolor": SUBTLE,
    "font.family": "DejaVu Sans",
})


# --- color helpers (from Squiggle) -------------------------------------------
def _hex_to_rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _vivid(rgb):
    h, l, s = colorsys.rgb_to_hls(*rgb)
    s = min(1.0, s * 1.35 + 0.05)
    if l < 0.35:
        l = 0.42
    elif l > 0.82:
        l = 0.70
    return colorsys.hls_to_rgb(h, l, s)


def _dist(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def _shift_hue(rgb, amount=0.18):
    h, l, s = colorsys.rgb_to_hls(*rgb)
    return colorsys.hls_to_rgb((h + amount) % 1.0, l, max(s, 0.5))


def opponent_color(opp_c: str, opp_c2: str, jazz_rgb) -> tuple:
    """Opponent color that stays distinct from Jazz purple (Lakers, Suns, Kings...)."""
    MIN_SEP = 0.35
    for c in (opp_c, opp_c2):
        rgb = _vivid(_hex_to_rgb(c))
        if _dist(rgb, jazz_rgb) >= MIN_SEP:
            return rgb
    rgb = _vivid(_hex_to_rgb(opp_c))
    for _ in range(5):
        rgb = _shift_hue(rgb)
        if _dist(rgb, jazz_rgb) >= MIN_SEP:
            break
    return rgb


def _gradient(x, y, low_rgb, high_rgb):
    pts = np.array([x, y]).T.reshape(-1, 1, 2)
    segs = np.concatenate([pts[:-1], pts[1:]], axis=1)
    lo, hi = np.array(low_rgb), np.array(high_rgb)
    mids = (y[:-1] + y[1:]) / 2
    return LineCollection(segs, colors=[tuple(lo + (hi - lo) * t) for t in mids])


def _load_logo(url: str | None):
    if not url:
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "jazz-hands-bot"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return plt.imread(io.BytesIO(r.read()), format="png")
    except Exception:
        return None


def _marker(ax, logo_url, abbr, color, y):
    logo = _load_logo(logo_url)
    if logo is not None:
        zoom = 34 / max(logo.shape[0], 1)   # ~34px tall regardless of source size
        ab = AnnotationBbox(OffsetImage(logo, zoom=zoom), (0, y),
                            xycoords=("axes fraction", "data"),
                            box_alignment=(1.3, 0.5), frameon=False,
                            annotation_clip=False)
        ax.add_artist(ab)
    else:
        ax.text(-0.02, y, abbr, transform=ax.get_yaxis_transform(), ha="right",
                va="bottom" if y == 0 else "top", fontsize=9, color=color,
                fontweight="bold")


# --- main --------------------------------------------------------------------
def render(xs, ys, periods: int, *, jazz_abbr: str, opp_abbr: str,
           jazz_logo: str | None, opp_logo: str | None,
           opp_color: str, opp_color2: str, title: str, badge: str,
           out_path: str | None = None) -> bytes:
    x = np.array(xs, dtype=float)
    y = np.array(ys, dtype=float)
    jazz_rgb = _vivid(_hex_to_rgb(PURPLE_HEX))
    opp_rgb = opponent_color(opp_color, opp_color2, jazz_rgb)

    fig = plt.figure(figsize=(8, 3.8), dpi=150)
    ax = fig.add_axes([0.13, 0.15, 0.82, 0.64])

    ax.axhline(0.5, color=MID, lw=1.2, ls=(0, (1, 4)), zorder=1)
    # quarter / OT dividers
    bounds = [720 * q for q in range(1, 4)] + [2880 + 300 * k for k in range(periods - 4)]
    for b in bounds:
        ax.axvline(b, color="#f0edf5", lw=1, zorder=0)

    lc = _gradient(x, y, opp_rgb, jazz_rgb)
    lc.set_linewidth(4.6)
    lc.set_capstyle("round")
    lc.set_joinstyle("round")
    lc.set_zorder(3)
    ax.add_collection(lc)
    ax.plot(x[-1], y[-1], "o", ms=8, zorder=4,
            color=jazz_rgb if y[-1] >= 0.5 else opp_rgb)

    end = 2880 + 300 * max(0, periods - 4)
    ax.set_xlim(0, end)
    ax.set_ylim(0, 1)
    ax.set_yticks([0, 0.5, 1])
    ax.set_yticklabels(["", "50%", ""], fontsize=8)

    labels = ["Q1", "Q2", "Q3", "Q4"] + [("OT" if k == 0 else f"{k + 1}OT")
                                         for k in range(periods - 4)]
    centers = [360 + 720 * q for q in range(4)] + [3030 + 300 * k for k in range(periods - 4)]
    ax.set_xticks(centers)
    ax.set_xticklabels(labels, fontsize=8)

    _marker(ax, opp_logo, opp_abbr, "#%02x%02x%02x" % tuple(int(c * 255) for c in opp_rgb), 0.0)
    _marker(ax, jazz_logo, jazz_abbr, PURPLE_HEX, 1.0)

    fig.text(0.13, 0.925, title, fontsize=14, color=TEXT, fontweight="bold", va="center")
    fig.text(0.95, 0.925, badge, fontsize=9, color=PURPLE_HEX, fontweight="bold",
             ha="right", va="center")
    fig.text(0.13, 0.86, "Jazz win probability", fontsize=8.5, color=SUBTLE, va="center")
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.tick_params(length=0)
    fig.text(0.95, 0.02, f"{BOT_NAME} · data: ESPN", ha="right", va="bottom",
             fontsize=7, color=SUBTLE)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=BG)
    plt.close(fig)
    png = buf.getvalue()
    if out_path:
        with open(out_path, "wb") as f:
            f.write(png)
    return png


def low_point(xs, ys) -> tuple[float, int]:
    """(lowest Jazz WP, quarter number where it happened)."""
    i = int(np.argmin(ys))
    return float(ys[i]), _period_of(xs[i])


def high_point(xs, ys) -> tuple[float, int]:
    i = int(np.argmax(ys))
    return float(ys[i]), _period_of(xs[i])


def _period_of(sec: float) -> int:
    if sec <= 2880:
        return min(4, int(sec // 720) + 1)
    return 5 + int((sec - 2880) // 300)
