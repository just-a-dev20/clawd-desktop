"""Animation engines behind the pet window.

``ClaudeSpriteEngine`` plays Clawd's original pixel animations read from the installed
Claude app. ``ClassicEngine`` is the hand-built fallback. Both expose the same interface.
"""

from __future__ import annotations

import random

from PySide6.QtCore import QRectF
from PySide6.QtGui import QPainter

from . import sprite as classic_sprite
from .animation import Animator, strongest_event
from .claude_sprites import Clip, SpriteLibrary


class ClassicEngine:
    name = "classic"
    tricks = [("Look around", "look"), ("Walk", "walk"), ("Jump", "jump"), ("Wave", "wave"),
              ("Stretch", "stretch"), ("Lift weights", "gym"), ("Confetti", "celebrate"), ("Facepalm", "facepalm"),
              ("Shrug", "shrug"), ("Nap", "sleep")]

    def __init__(self, now: float):
        self.animator = Animator(now)
        self.size = (classic_sprite.GRID_W, classic_sprite.GRID_H)

    def update(self, state: str, events: list[str], now: float) -> None:
        self.animator.update(state, events, now)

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
# What Clawd does between clips in each non-working state, and how long he pauses.
STATE_POOLS = {
    "idle": IDLE_WEIGHTS,
    "waiting": {"point": 3, "wave": 2, "excitedPick": 1},  # a session needs you
    "queued": {"thinking": 3, "eyes": 2, "lookAround": 1},  # a run is queued
}
STATE_GAPS = {"idle": (5.0, 14.0), "waiting": (0.6, 2.0), "queued": (1.5, 4.0)}
REACTIONS = {"completed": "confettiCine", "failed": "facepalm", "interrupted": "disappointed"}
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
        self.pools = {st: [(k, w) for k, w in pool.items() if k in self.clips] for st, pool in STATE_POOLS.items()}

        used_keys = [k for pool in self.pools.values() for k, _ in pool] + [k for _, k in self.tricks]
        used_keys += [k for k in ["laptop", "laptopOut", *REACTIONS.values()] if k in self.clips]
        used = {self.stand.name} | {self.clips[k].sprite for k in used_keys}
        sprites = [lib.sprites[n] for n in used]
        self.left = max(s.ax for s in sprites) + PAD
        self.up = max(s.ay for s in sprites) + PAD
        right = max(s.w - s.ax for s in sprites) + PAD
        down = max(s.h - s.ay for s in sprites) + PAD
        self.size = (int(round(self.left + right)), int(round(self.up + down)))

        self.state = "idle"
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

    @property
    def working(self) -> bool:
        return self.state == "working"

    def update(self, state: str, events: list[str], now: float) -> None:
        """state: 'idle' | 'queued' | 'working' | 'waiting'; events: runs that just ended."""
        if state in ("working", "waiting"):
            self.last_active = now
        reaction = None if state == "working" else strongest_event(events)
        prev = self.state
        if state == prev and not reaction:
            return
        self.state = state
        if state == "working":
            if prev != "working":
                self._play(["laptop"], now)  # unpacks the laptop, then loops the typing frames
            return
        keys = []
        if prev == "working":
            keys.append("laptopOut")
        if reaction:
            keys.append(REACTIONS[reaction])
        if state == "waiting" and prev != "waiting":
            keys.append("point")
        if keys:
            self._play(keys, now)
        self.next_idle = now + self.rng.uniform(*STATE_GAPS[state])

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
        pool = self.pools.get(self.state) or self.pools["idle"]
        if self.state == "idle" and now - self.last_active > MEDITATE_AFTER and "meditate" in self.clips                 and self.rng.random() < 0.4:
            key = "meditate"
        elif pool:
            keys, weights = zip(*pool)
            key = self.rng.choices(keys, weights)[0]
        else:
            return
        self._play([key], now)

    # ------------------------------------------------------------------ frame
    def paint(self, p: QPainter, scale: int, now: float) -> None:
        sprite, frame = self.stand, 0
        if self.clip is not None:
            frame, done = self.clip.frame_at(now - self.clip_start)
            if done:
                self.next_idle = max(self.next_idle, now + self.rng.uniform(*STATE_GAPS.get(self.state, (5, 14))))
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
        if self.state == "waiting":
            # "?" over the head of the standing body (top of the a0 box is 16 px above the anchor)
            p.save()
            p.scale(scale, scale)
            classic_sprite.draw_question(p, self.left + 7, max(1, self.up - 16 - 8))
            p.restore()
