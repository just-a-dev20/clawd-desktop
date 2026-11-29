"""Pixel-art renderer for Clawd and his laptop.

Everything is drawn on a GRID_W x GRID_H logical pixel grid, then scaled up. Like the
SVG original, Clawd is only rectangles; tweened parts (body tilt, leg rotation and
stretch) are applied as painter transforms, and the legs are clipped at the ground.
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from .animation import DUMBBELL_AT, Pose

TOP_PAD = 8  # head room for jumps
HOME_X = 24  # room on the left for walking
GRID_W, GRID_H = 64, 28 + TOP_PAD

BODY = QColor("#DD775B")
BODY_SHADE = QColor("#BE5D42")
EYE = QColor("#1E1E1E")
LAPTOP = QColor("#A7ADB4")
LAPTOP_DARK = QColor("#5F656C")
LAPTOP_EDGE = QColor("#3D4247")
GLOW = [QColor("#8FD3FF"), QColor("#B5E3FF"), QColor("#7CC4F5"), QColor("#A6DCFF")]
SPARK = QColor("#FFFFFF")
ZZZ = QColor("#DCE8FF")
ZZZ_OUTLINE = QColor("#3A4256")
BANG = QColor("#FFD54F")
BANG_OUTLINE = QColor("#5A4300")
CONFETTI = [QColor(c) for c in ("#DD775B", "#F4C95D", "#7FB3F5", "#9AD47A", "#F28DB2", "#FFFFFF")]
IRON = QColor("#4A4F55")
IRON_LIGHT = QColor("#8A9097")

ARMS_LEFT = {
    "rest": [(3, 15, 4, 2)],
    "low": [(3, 16, 4, 2)],
    "wave1": [(3, 15, 4, 2), (2, 10, 2, 6)],
    "wave2": [(3, 15, 4, 2), (1, 12, 2, 4), (0, 10, 2, 3)],
    "up": [(3, 6, 2, 11), (3, 15, 4, 2)],
    "db_low": [(3, 15, 2, 4), (3, 15, 4, 2)],
    "db_low2": [(3, 15, 2, 3), (3, 15, 4, 2)],
    "db_mid": [(3, 15, 4, 2), (2, 13, 2, 3)],
    "db_high": [(3, 15, 4, 2), (2, 11, 2, 5)],
    "db_up": [(3, 6, 2, 11), (3, 15, 4, 2)],
    "facepalm": [(3, 15, 4, 2), (4, 12, 2, 4), (6, 11, 6, 3)],
    "shrug": [(3, 15, 4, 2), (1, 13, 2, 3)],
}
ARMS_RIGHT = {
    "rest": [(21, 15, 4, 2)],
    "low": [(21, 16, 4, 2)],
    "type_up": [(21, 16, 3, 2), (24, 17, 2, 2), (26, 18, 2, 1)],
    "type_down": [(21, 16, 3, 2), (24, 18, 2, 2), (26, 20, 2, 1)],
    "up": [(23, 6, 2, 11), (21, 15, 4, 2)],
    "shrug": [(21, 15, 4, 2), (25, 13, 2, 3)],
}
LEG_XS = (7, 10, 16, 19)
LEG_W = 2
LEG_TOP = 19  # hidden under the body; legs pivot here (the hip)
BODY_X, BODY_W, BODY_TOP, BODY_BOTTOM = 6, 16, 10, 22
PIVOT = (BODY_X + BODY_W / 2, BODY_BOTTOM)  # article: svgOrigin "53 65"
GROUND = 25
Z_GLYPH = [(0, 0), (1, 0), (2, 0), (3, 0), (2, 1), (1, 2), (0, 3), (1, 3), (2, 3), (3, 3)]


def _rect(p: QPainter, x: float, y: float, w: float, h: float, color: QColor) -> None:
    p.fillRect(QRectF(x, y, w, h), color)


def _outlined(p: QPainter, x: float, y: float, w: float, h: float, fill: QColor, outline: QColor) -> None:
    _rect(p, x - 1, y - 1, w + 2, h + 2, outline)
    _rect(p, x, y, w, h, fill)


def render(pose: Pose) -> QImage:
    """Draw one frame at grid resolution (1 px per grid pixel)."""
    img = QImage(GRID_W, GRID_H, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    draw(p, 1, pose)
    p.end()
    return img


def paint_scaled(p: QPainter, scale: int, pose: Pose) -> None:
    """Draw at full resolution with antialiasing, like the SVG original: at rest every
    edge sits on the grid and stays crisp; tweened rotations and offsets stay smooth."""
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    draw(p, scale, pose)


def draw(p: QPainter, scale: int, pose: Pose) -> None:
    v = pose.v
    p.save()
    p.scale(scale, scale)
    p.translate(0, TOP_PAD)

    p.save()
    p.translate(HOME_X, 0)
    _draw_laptop(p, pose)
    p.restore()

    p.save()
    p.translate(HOME_X + v["x"], v["y"])
    _draw_legs(p, pose)
    _draw_body(p, pose)
    if pose.zzz_phase is not None:
        _draw_zzz(p, pose.zzz_phase)
    if pose.bang:
        _outlined(p, 14, 1, 2, 4, BANG, BANG_OUTLINE)
        _outlined(p, 14, 6, 2, 1, BANG, BANG_OUTLINE)
    if pose.question:
        draw_question(p, 12, 0)
    for x, y, c in pose.confetti:
        _rect(p, round(x), round(y), 1, 1, CONFETTI[c])
    p.restore()

    p.restore()


def _draw_laptop(p: QPainter, pose: Pose) -> None:
    _rect(p, 25, 22, 12, 2, LAPTOP)
    _rect(p, 25, 23, 12, 1, LAPTOP_DARK)
    if pose.laptop_open:
        _rect(p, 36, 11, 2, 12, LAPTOP_EDGE)  # lid seen edge-on
        _rect(p, 35, 12, 1, 9, GLOW[pose.screen_phase])  # screen light
        for x, y in pose.sparks:
            _rect(p, x, y, 1, 1, SPARK)
    else:
        _rect(p, 25, 21, 12, 1, LAPTOP_EDGE)  # closed lid


def _draw_legs(p: QPainter, pose: Pose) -> None:
    v = pose.v
    p.save()
    # ground is fixed in the world: clip everything below it so stretched legs never poke through
    p.setClipRect(QRectF(-40, -60, 160, GROUND - v["y"] + 60))
    for i, lx in enumerate(LEG_XS):
        p.save()
        p.translate(lx + LEG_W / 2, LEG_TOP)
        p.rotate(v[f"leg{i}_rot"])
        p.scale(1, v[f"leg{i}_sy"])
        _rect(p, -LEG_W / 2, 0, LEG_W, GROUND - LEG_TOP, BODY)
        p.restore()
    p.restore()


def _draw_body(p: QPainter, pose: Pose) -> None:
    v = pose.v
    p.save()
    p.translate(v["bdx"], v["bdy"])
    p.translate(*PIVOT)
    p.rotate(v["brot"])
    p.translate(-PIVOT[0], -PIVOT[1])

    top = BODY_TOP + pose.squash - (1 if pose.stretch else 0)
    _rect(p, BODY_X, top, BODY_W, BODY_BOTTOM - top, BODY)
    _rect(p, BODY_X, BODY_BOTTOM - 1, BODY_W, 1, BODY_SHADE)

    for x, y, w, h in ARMS_LEFT[pose.left_arm]:
        _rect(p, x, y + pose.squash + v["lh_dy"], w, h, BODY)
    for x, y, w, h in ARMS_RIGHT[pose.right_arm]:
        _rect(p, x, y + pose.squash + v["rh_dy"], w, h, BODY)

    if pose.dumbbell is not None:
        cx, cy = pose.dumbbell
        cy += v["lh_dy"]
        _rect(p, cx - 2, cy, 4, 1, IRON_LIGHT)
        _rect(p, cx - 3, cy - 1, 1, 3, IRON)
        _rect(p, cx + 2, cy - 1, 1, 3, IRON)

    ey = 13 + pose.squash + v["edy"] - (1 if pose.stretch else 0)
    for ex in (10, 17):
        x = ex + round(v["edx"])
        if v["eh"] < 0.5:
            _rect(p, x, ey + 2, 2, 1, EYE)
        else:
            _rect(p, x, ey, 2, 3, EYE)
    p.restore()


QUESTION = [".##.", "#..#", "...#", "..#.", "....", "..#."]


def draw_question(p: QPainter, x: float, y: float) -> None:
    """Pixel "?" with an outline: a session is waiting for the user."""
    cells = [(cx, cy) for cy, row in enumerate(QUESTION) for cx, ch in enumerate(row) if ch == "#"]
    for cx, cy in cells:
        _rect(p, x + cx - 1, y + cy - 1, 3, 3, BANG_OUTLINE)
    for cx, cy in cells:
        _rect(p, x + cx, y + cy, 1, 1, BANG)


def _draw_zzz(p: QPainter, phase: float) -> None:
    for i, offset in enumerate((0.0, 0.5)):
        ph = (phase + offset) % 1.0
        x = 24 + round(ph * 6) + i * 2
        y = 7 - round(ph * 6)
        for gx, gy in Z_GLYPH:
            _rect(p, x + gx - 1, y + gy - 1, 3, 3, ZZZ_OUTLINE)
        for gx, gy in Z_GLYPH:
            _rect(p, x + gx, y + gy, 1, 1, ZZZ)


assert set(DUMBBELL_AT) <= set(ARMS_LEFT)
