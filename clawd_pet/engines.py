"""Animation engines behind the pet window.

``ClaudeSpriteEngine`` plays Clawd's original pixel animations read from the installed
Claude app. ``ClassicEngine`` is the hand-built fallback. Both expose the same interface.
"""

from __future__ import annotations

import random

from PySide6.QtCore import QRectF
from PySide6.QtGui import QPainter

from . import sprite as classic_sprite
from .animation import Animator
from .claude_sprites import Clip, SpriteLibrary


class ClassicEngine:
    name = "classic"
    tricks = [("Look around", "look"), ("Walk", "walk"), ("Jump", "jump"), ("Wave", "wave"),
              ("Stretch", "stretch"), ("Lift weights", "gym"), ("Confetti", "celebrate"), ("Nap", "sleep")]

    def __init__(self, now: float):
        self.animator = Animator(now)
        self.size = (classic_sprite.GRID_W, classic_sprite.GRID_H)

    def set_working(self, working: bool, now: float) -> None:
        self.animator.set_working(working, now)

    def poke(self, now: float) -> None:
        self.animator.poke(now)

    def start(self, name: str, now: float) -> None:
        self.animator.start(name, now)

    def paint(self, p: QPainter, scale: int, now: float) -> None:
        classic_sprite.paint_scaled(p, scale, self.animator.pose(now))


# Idle clips from the Claude app and how often to pick them.
IDLE_WEIGHTS = {
    "eyes": 4, "lookAround": 4, "wave": 2, "sway": 2, "turning": 1.5, "thinking": 1, "lightbulb": 1,
    "point": 1, "danceOnce": 1, "excitedPick": 1, "facepalm": 0.5, "breakOnce": 0.5, "disappointed": 0.3,
}
TRICK_LABELS = [
    ("Look around", "lookAround"), ("Wave", "wave"), ("Sway", "sway"), ("Turn around", "turning"),
    ("Think", "thinking"), ("Idea!", "lightbulb"), ("Point", "point"), ("Dance", "danceOnce"),
    ("Excited", "excitedPick"), ("Facepalm", "facepalm"), ("Breakdance", "breakOnce"), ("Hop", "startHop"),
    ("Confetti", "confettiCine"), ("Meditate", "meditate"),
]
MEDITATE_AFTER = 120.0
PAD = 2  # transparent margin around the sprites, in sprite pixels


class ClaudeSpriteEngine:
    name = "claude"

    def __init__(self, lib: SpriteLibrary, now: float, rng: random.Random | None = None):
        self.lib = lib
        self.rng = rng or random.Random()
        self.clips = dict(lib.clips)
        eyes = lib.sprites.get("LookingAroundEyesOnly")
        if eyes:
            self.clips["eyes"] = Clip("eyes", eyes.name, 0, 12, end=len(eyes.frames) - 1, one_shot=True)
        self.stand = lib.sprites["LookingAround"]
        self.tricks = [(label, key) for label, key in TRICK_LABELS if key in self.clips]
        self.idle_pool = [(k, w) for k, w in IDLE_WEIGHTS.items() if k in self.clips]

        used = {self.stand.name} | {self.clips[k].sprite for k in
                                    [k for k, _ in self.idle_pool] + [k for _, k in self.tricks] + ["laptop", "laptopOut"]}
        sprites = [lib.sprites[n] for n in used]
        self.left = max(s.ax for s in sprites) + PAD
        self.up = max(s.ay for s in sprites) + PAD
        right = max(s.w - s.ax for s in sprites) + PAD
        down = max(s.h - s.ay for s in sprites) + PAD
        self.size = (int(round(self.left + right)), int(round(self.up + down)))

        self.working = False
        self.queue: list[str] = []
        self.clip: Clip | None = None
        self.clip_start = 0.0
        self.last_active = now
        self.next_idle = now + self.rng.uniform(3, 7)

    # ------------------------------------------------------------------ control
    def _play(self, keys: list[str], now: float) -> None:
        keys = [k for k in keys if k in self.clips]
        self.queue = keys[1:]
        self.clip = self.clips[keys[0]] if keys else None
        self.clip_start = now

    def set_working(self, working: bool, now: float) -> None:
        if working:
            self.last_active = now
        if working == self.working:
            return
        self.working = working
        if working:
            self._play(["laptop"], now)  # unpacks the laptop, then loops the typing frames
        else:
            self._play(["laptopOut", "confettiCine"], now)
            self.next_idle = now + 8 + self.rng.uniform(4, 10)

    def poke(self, now: float) -> None:
        self.last_active = now
        if not self.working and (self.clip is None or self.clip.key != "startHop"):
            self._play(["startHop"], now)

    def start(self, key: str, now: float) -> None:
        if self.working:
            return  # busy typing
        self._play([key], now)

    def _maybe_idle(self, now: float) -> None:
        if self.working or self.clip is not None or now < self.next_idle:
            return
        if now - self.last_active > MEDITATE_AFTER and "meditate" in self.clips and self.rng.random() < 0.4:
            key = "meditate"
        else:
            keys, weights = zip(*self.idle_pool)
            key = self.rng.choices(keys, weights)[0]
        self._play([key], now)

    # ------------------------------------------------------------------ frame
    def paint(self, p: QPainter, scale: int, now: float) -> None:
        sprite, frame = self.stand, 0
        if self.clip is not None:
            frame, done = self.clip.frame_at(now - self.clip_start)
            if done:
                self.next_idle = max(self.next_idle, now + self.rng.uniform(5, 14))
                if self.queue:
                    self._play(self.queue, now)
                    frame, _ = self.clip.frame_at(0)
                else:
                    self.clip = None
                    frame = 0
            if self.clip is not None:
                sprite = self.lib.sprites[self.clip.sprite]
        self._maybe_idle(now)

        img = sprite.image(frame)
        x = (self.left - sprite.ax) * scale
        y = (self.up - sprite.ay) * scale
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        p.drawImage(QRectF(x, y, sprite.w * scale, sprite.h * scale), img)
