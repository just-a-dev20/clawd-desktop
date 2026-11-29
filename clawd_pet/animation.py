"""Time-based animation for Clawd.

Motion follows the breakdown in "Reverse-Engineering Claude AI's Mascot Animations
with SVG and GSAP" (Codrops, 2026): GSAP-style tweens with the same easings and
timings, converted from the article's SVG units (~6.7 units per grid pixel).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Callable

# --------------------------------------------------------------------------- easing
# GSAP naming: power1 = quad, power2 = cubic, power3 = quart.


def _p_in(n: int) -> Callable[[float], float]:
    return lambda t: t**n


def _p_out(n: int) -> Callable[[float], float]:
    return lambda t: 1 - (1 - t) ** n


def _p_inout(n: int) -> Callable[[float], float]:
    return lambda t: (2 ** (n - 1)) * t**n if t < 0.5 else 1 - ((-2 * t + 2) ** n) / 2


EASE: dict[str, Callable[[float], float]] = {
    "none": lambda t: t,
    "power1.in": _p_in(2),
    "power1.out": _p_out(2),
    "power1.inOut": _p_inout(2),
    "power2.in": _p_in(3),
    "power2.out": _p_out(3),
    "power2.inOut": _p_inout(3),
    "power3.in": _p_in(4),
    "power3.out": _p_out(4),
    "sine.out": lambda t: math.sin(t * math.pi / 2),
    "sine.inOut": lambda t: -(math.cos(math.pi * t) - 1) / 2,
}

# --------------------------------------------------------------------------- pose

LEGS = range(4)


def neutral() -> dict[str, float]:
    v = dict(x=0.0, y=0.0, bdx=0.0, bdy=0.0, brot=0.0, edx=0.0, edy=0.0, eh=1.0, lh_dy=0.0, rh_dy=0.0)
    for i in LEGS:
        v[f"leg{i}_rot"] = 0.0
        v[f"leg{i}_sy"] = 1.0
    return v


NEUTRAL_KEYS = [k for k in neutral() if k != "x"]


@dataclass
class Pose:
    v: dict[str, float] = field(default_factory=neutral)
    squash: int = 0  # 0/1 breathing: body top drops one pixel
    left_arm: str = "rest"
    right_arm: str = "rest"
    stretch: bool = False
    laptop_open: bool = False
    screen_phase: int = 0
    sparks: list[tuple[int, int]] = field(default_factory=list)
    zzz_phase: float | None = None
    bang: bool = False
    question: bool = False  # "?" bubble: a session waits for the user
    confetti: list[tuple[float, float, int]] = field(default_factory=list)  # x, y, color index
    dumbbell: tuple[float, float] | None = None  # centre, in Clawd coordinates


# --------------------------------------------------------------------------- timeline


class Timeline:
    """A tiny GSAP-like timeline: absolute-time tweens on named float props."""

    def __init__(self) -> None:
        self.tweens: dict[str, list[tuple[float, float, float, Callable[[float], float]]]] = {}
        self.end = 0.0
        self._prev_start = 0.0

    def to(self, props: dict[str, float], dur: float, ease: str = "power1.out", at: float | str | None = None) -> "Timeline":
        if at is None:
            start = self.end
        elif at == "<":
            start = self._prev_start
        else:
            start = float(at)
        for k, target in props.items():
            self.tweens.setdefault(k, []).append((start, dur, target, EASE[ease]))
            self.tweens[k].sort(key=lambda tw: tw[0])
        self._prev_start = start
        self.end = max(self.end, start + dur)
        return self

    def wait(self, dur: float) -> "Timeline":
        self.end += dur
        self._prev_start = self.end
        return self

    def sample(self, t: float, v: dict[str, float]) -> None:
        for prop, tweens in self.tweens.items():
            val = v[prop]
            for start, dur, target, ease in tweens:
                if t < start:
                    break
                p = 1.0 if dur <= 0 else min(1.0, (t - start) / dur)
                val = val + (target - val) * ease(p)
            v[prop] = val


def to_neutral(tl: Timeline, dur: float, ease: str, at: float | str | None = None) -> None:
    n = neutral()
    tl.to({k: n[k] for k in NEUTRAL_KEYS}, dur, ease, at)


@dataclass
class Action:
    name: str
    tl: Timeline
    extra: Callable[[float, Pose], None] | None = None
    blocks_typing: bool = True

    @property
    def duration(self) -> float:
        return self.tl.end


# --------------------------------------------------------------------------- constants

WALK_MIN_X, WALK_MAX_X = -24.0, 0.0  # Clawd's home (next to the laptop) is x = 0
WALK_SPEED = 9.0  # grid px per second
STEP_PERIOD = 0.42  # seconds per full leg cycle
JUMP_HEIGHT = 9.0  # article: y -90 units
CONFETTI_FRAME = 0.125
CONFETTI_Y = [v * 0.12 for v in (-65, -72, -76, -70, -58, -42, -22, 0)]
CONFETTI_R = [2.0, 4.0, 6.0, 7.5, 8.5, 9.5, 10.0, 10.5]
CONFETTI_VISIBLE = [1.0, 1.0, 1.0, 0.85, 0.7, 0.5, 0.3, 0.12]
SLEEP_AFTER = 120.0  # seconds without T3 activity before naps become possible
IDLE_CHOICES = [("look", 4), ("walk", 3), ("jump", 2), ("wave", 2), ("stretch", 1), ("gym", 1)]
# what to do between actions in each non-working state, and how long to pause
STATE_CHOICES = {"idle": IDLE_CHOICES, "waiting": [("wave", 3), ("jump", 1)], "queued": [("look", 1)]}
STATE_GAPS = {"idle": (6.0, 16.0), "waiting": (1.0, 3.0), "queued": (2.0, 5.0)}
REACTIONS = {"completed": "celebrate", "failed": "facepalm", "interrupted": "shrug"}
EVENT_PRIORITY = ("failed", "interrupted", "completed")


def strongest_event(events: list[str]) -> str | None:
    for e in EVENT_PRIORITY:
        if e in events:
            return e
    return None


class Animator:
    def __init__(self, now: float, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.working = False
        self.state = "idle"
        self.x = 0.0
        self.action: Action | None = None
        self.action_start = 0.0
        self.last_active = now
        self.next_idle = now + self.rng.uniform(4, 8)
        self.next_blink = now + self.rng.uniform(2, 5)
        self.blink_until = 0.0
        self.bang_until = 0.0
        self._last_v = neutral()

    # ------------------------------------------------------------------ events
    def update(self, state: str, events: list[str], now: float) -> None:
        """state: 'idle' | 'queued' | 'working' | 'waiting'; events: runs that just ended."""
        working = state == "working"
        if state in ("working", "waiting"):
            self.last_active = now
        reaction = None if working else strongest_event(events)
        prev, self.state = self.state, state
        if working != self.working:
            self.working = working
            self._interrupt()
            if working:
                self.bang_until = now + 1.0
                if abs(self.x) > 0.01:
                    self._begin(self._walk(0.0), now)
        if reaction:
            self.start(REACTIONS[reaction], now)
        elif state != prev and state == "waiting":
            self.start("wave", now)

    def set_working(self, working: bool, now: float) -> None:
        self.update("working" if working else "idle", [], now)

    def poke(self, now: float) -> None:
        self.last_active = now
        if self.action is None or self.action.name != "jump":
            self._interrupt()
            self._begin(self._jump(self.x), now)

    def start(self, name: str, now: float) -> None:
        self._interrupt()
        builders = {
            "look": self._look,
            "walk": lambda: self._walk(self._pick_target()),
            "jump": lambda: self._jump(self._pick_target()),
            "wave": self._wave,
            "stretch": self._stretch,
            "gym": self._gym,
            "sleep": self._sleep,
            "celebrate": self._celebrate,
            "facepalm": self._facepalm,
            "shrug": self._shrug,
        }
        self._begin(builders[name](), now)

    # ------------------------------------------------------------------ internals
    def _begin(self, action: Action, now: float) -> None:
        self.action = action
        self.action_start = now
        self.next_idle = now + action.duration + self.rng.uniform(*STATE_GAPS.get(self.state, STATE_GAPS["idle"]))

    def _interrupt(self) -> None:
        if self.action is not None:
            self.x = self._last_v["x"]
            self.action = None

    def _pick_target(self) -> float:
        if self.x < -4 and self.rng.random() < 0.4:
            return 0.0
        for _ in range(10):
            t = round(self.rng.uniform(WALK_MIN_X, WALK_MAX_X))
            if abs(t - self.x) >= 6:
                return float(t)
        return 0.0 if self.x < -6 else WALK_MIN_X

    def _maybe_start_idle(self, now: float) -> None:
        if self.action is not None or now < self.next_idle:
            return
        if self.working:
            return
        if self.state == "idle" and now - self.last_active > SLEEP_AFTER and self.rng.random() < 0.4:
            self.start("sleep", now)
            return
        names, weights = zip(*STATE_CHOICES.get(self.state, IDLE_CHOICES))
        self.start(self.rng.choices(names, weights)[0], now)

    # ------------------------------------------------------------------ actions
    def _look(self) -> Action:
        tl = Timeline()
        # article: eyes x -3, body rotation -3 / x -3 / y -5, legs rotate + stretch; 0.4s power2.out, all on "<"
        tl.to({"edx": -1.0}, 0.4, "power2.out")
        tl.to({"brot": -3.0, "bdx": -0.5, "bdy": -0.75}, 0.4, "power2.out", "<")
        tl.to({**{f"leg{i}_rot": r for i, r in enumerate((-7, -8, -8, -9))},
               **{f"leg{i}_sy": s for i, s in enumerate((1.35, 1.3, 1.2, 1.15))}}, 0.4, "power2.out", "<")
        tl.wait(0.9)
        to_neutral(tl, 0.4, "power2.out")
        tl.wait(0.35)
        tl.to({"edx": 1.0}, 0.4, "power2.out")
        tl.to({"brot": 3.0, "bdx": 0.5, "bdy": -0.75}, 0.4, "power2.out", "<")
        tl.to({**{f"leg{i}_rot": r for i, r in enumerate((9, 8, 8, 7))},
               **{f"leg{i}_sy": s for i, s in enumerate((1.15, 1.2, 1.3, 1.35))}}, 0.4, "power2.out", "<")
        tl.wait(0.9)
        to_neutral(tl, 0.4, "power2.out")
        return Action("look", tl)

    def _walk(self, target: float) -> Action:
        start_x = self.x
        dist = target - start_x
        direction = 1.0 if dist > 0 else -1.0
        dur = max(0.3, abs(dist) / WALK_SPEED)
        tl = Timeline()
        tl.to({"x": start_x}, 0.0, "none")
        tl.to({"edx": direction}, 0.2, "power2.out")
        walk_start = tl.end
        tl.to({"x": target}, dur, "sine.inOut")
        tl.to({"edx": 0.0}, 0.25, "power2.out")

        def legs(t: float, pose: Pose) -> None:
            u = t - walk_start
            if not 0 <= u <= dur:
                return
            ramp = min(1.0, u / 0.2, (dur - u) / 0.2)
            ph = 2 * math.pi * u / STEP_PERIOD
            swing = 16 * math.sin(ph) * ramp
            for i in LEGS:  # legs pivot from the hip; diagonal pairs alternate
                pose.v[f"leg{i}_rot"] = swing if i in (0, 2) else -swing
            pose.v["bdy"] = -0.6 * abs(math.sin(ph)) * ramp
            pose.v["brot"] = 1.5 * direction * ramp
            pose.left_arm = "low" if math.sin(ph) > 0 else "rest"
            pose.right_arm = "rest" if math.sin(ph) > 0 else "low"

        return Action("walk", tl, legs)

    def _jump(self, target: float) -> Action:
        tl = Timeline()
        direction = 0.0 if abs(target - self.x) < 0.5 else (1.0 if target > self.x else -1.0)
        tl.to({"x": self.x, "edx": direction}, 0.0, "none")
        # crouch: body and hands dip in 0.1s, power3.in
        tl.to({"bdy": 1.2}, 0.1, "power3.in")
        tl.to({"lh_dy": 0.3, "rh_dy": 0.3}, 0.1, "power3.in", "<")
        j = tl.end
        tl.to({"x": target}, 0.85, "power1.inOut", j)
        tl.to({"y": -JUMP_HEIGHT}, 0.42, "sine.out", j)
        tl.to({"y": 0.0}, 0.2, "power3.in", j + 0.6)
        tl.to({"bdy": 0.0, "lh_dy": -0.6, "rh_dy": -0.6}, 0.15, "power2.out", j)
        tl.to({f"leg{i}_sy": 0.75 for i in LEGS}, 0.15, "power2.out", j)
        tl.to({f"leg{i}_sy": 1.0 for i in LEGS}, 0.2, "power2.in", j + 0.55)
        land = j + 0.8
        # landing: squash and a hand overshoot for 0.05s, then settle
        tl.to({"bdy": 0.8, "lh_dy": 1.2, "rh_dy": 1.2}, 0.05, "power2.out", land)
        tl.to({"bdy": 0.0, "lh_dy": 0.0, "rh_dy": 0.0, "edx": 0.0}, 0.15, "power2.out", land + 0.05)
        return Action("jump", tl)

    def _wave(self) -> Action:
        tl = Timeline().wait(1.8)

        def arm(t: float, pose: Pose) -> None:
            pose.left_arm = "wave1" if int(t * 5) % 2 else "wave2"

        return Action("wave", tl, arm)

    def _stretch(self) -> Action:
        tl = Timeline()
        tl.to({"bdy": -0.5}, 0.3, "power2.out", 0.2).wait(1.0)
        tl.to({"bdy": 0.0}, 0.3, "power2.inOut")

        def body(t: float, pose: Pose) -> None:
            if 0.2 < t < 1.5:
                pose.stretch = True
                pose.left_arm = pose.right_arm = "up"
                pose.v["eh"] = 0.0

        return Action("stretch", tl, body)

    def _sleep(self) -> Action:
        tl = Timeline().wait(self.rng.uniform(20, 45))

        def snooze(t: float, pose: Pose) -> None:
            pose.v["eh"] = 0.0
            pose.squash = 1 if (t % 3.0) > 1.5 else 0
            pose.zzz_phase = (t % 2.4) / 2.4

        return Action("sleep", tl, snooze)

    def _gym(self) -> Action:
        # Frame sequence with per-frame holds, after the article's Gym Claude:
        # base 0.085s, effort at the top 0.27s, 0.4s between reps, 1.5s on the last frame.
        rep = [("db_low2", 0.085), ("db_mid", 0.085), ("db_high", 0.085), ("db_up", 0.27), ("db_up", 0.27),
               ("db_high", 0.085), ("db_mid", 0.085), ("db_low2", 0.085), ("db_low", 0.4)]
        seq = [("db_low", 0.5)] + rep + rep + [("db_low", 1.5)]
        times: list[tuple[float, str]] = []
        t = 0.0
        for frame, hold in seq:
            times.append((t, frame))
            t += hold
        tl = Timeline().wait(t)

        def frames(u: float, pose: Pose) -> None:
            frame = times[0][1]
            for start, f in times:
                if u >= start:
                    frame = f
            pose.left_arm = frame
            pose.dumbbell = DUMBBELL_AT[frame]
            if frame == "db_up":
                pose.v["eh"] = 0.0
                pose.v["bdy"] = 0.4
            pose.v["edx"] = -1.0

        return Action("gym", tl, frames)

    def _facepalm(self) -> Action:
        # a run failed: slump, hand to the face, slow head shake
        tl = Timeline()
        tl.to({"bdy": 1.0, "edy": 1.0}, 0.3, "power2.out").wait(1.6)
        tl.to({"bdy": 0.0, "edy": 0.0}, 0.4, "power2.inOut")

        def body(t: float, pose: Pose) -> None:
            if 0.15 < t < 2.0:
                pose.left_arm = "facepalm"
                pose.v["eh"] = 0.0
                pose.v["brot"] = 2.0 * math.sin(t * 6)

        return Action("facepalm", tl, body)

    def _shrug(self) -> Action:
        # a run was interrupted or cancelled: shrug and glance aside
        tl = Timeline()
        tl.to({"bdy": -0.6, "edx": -1.0}, 0.15, "power2.out").wait(0.9)
        tl.to({"bdy": 0.0, "edx": 0.0}, 0.3, "power2.inOut")

        def arms(t: float, pose: Pose) -> None:
            if 0.1 < t < 1.1:
                pose.left_arm = pose.right_arm = "shrug"

        return Action("shrug", tl, arms)

    def _celebrate(self) -> Action:
        # Confetti Claude: 8 stomp frames on a 125ms loop; two bursts, the first one frame in
        # (hand at the top), the second at frame 6, mirrored from the other hand.
        loops = 3
        tl = Timeline().wait(8 * loops * CONFETTI_FRAME)
        rng = random.Random(self.rng.random())
        particles = [(rng.uniform(-2.6, -0.5), rng.uniform(0.45, 1.0), rng.randrange(6)) for _ in range(18)]
        bursts = [(1 + 8 * k, 1) for k in range(loops - 1)] + [(6 + 8 * k, -1) for k in range(loops - 1)]
        stomp = [
            dict(brot=-5.0, bdy=0.0, legs=(0.8, 0.85, 1.0, 1.0), l="rest", r="rest"),
            dict(brot=-2.0, bdy=-1.0, legs=(1.0, 1.0, 1.0, 1.0), l="rest", r="up"),
            dict(brot=0.0, bdy=-1.0, legs=(1.0, 1.0, 1.0, 1.0), l="rest", r="up"),
            dict(brot=0.0, bdy=0.0, legs=(1.0, 1.0, 1.0, 1.0), l="rest", r="rest"),
            dict(brot=5.0, bdy=0.0, legs=(1.0, 1.0, 0.85, 0.8), l="rest", r="rest"),
            dict(brot=2.0, bdy=-1.0, legs=(1.0, 1.0, 1.0, 1.0), l="up", r="rest"),
            dict(brot=0.0, bdy=-1.0, legs=(1.0, 1.0, 1.0, 1.0), l="up", r="rest"),
            dict(brot=0.0, bdy=0.0, legs=(1.0, 1.0, 1.0, 1.0), l="rest", r="rest"),
        ]

        def frame(t: float, pose: Pose) -> None:
            n = int(t / CONFETTI_FRAME)
            f = stomp[n % 8]
            pose.v["brot"], pose.v["bdy"] = f["brot"], f["bdy"]
            for i in LEGS:
                pose.v[f"leg{i}_sy"] = f["legs"][i]
            pose.left_arm, pose.right_arm = f["l"], f["r"]
            pose.v["eh"] = 0.0 if f["bdy"] < 0 else 1.0  # happy squint at the top
            for start, side in bursts:
                k = n - start
                if not 0 <= k < 8:
                    continue
                ox, oy = (25.0, 8.0) if side > 0 else (3.0, 8.0)
                visible = int(len(particles) * CONFETTI_VISIBLE[k])
                for ang, speed, color in particles[:visible]:
                    r = CONFETTI_R[k] * speed
                    a = ang if side > 0 else -math.pi - ang
                    pose.confetti.append((ox + math.cos(a) * r * 1.3, oy + math.sin(a) * r * 0.6 + CONFETTI_Y[k] + 9, color))

        return Action("celebrate", tl, frame, blocks_typing=False)

    # ------------------------------------------------------------------ per frame
    def pose(self, now: float) -> Pose:
        if self.action and now - self.action_start >= self.action.duration:
            self.x = self._last_v["x"] if self.action.tl.tweens.get("x") is None else self._final_x(self.action)
            self.action = None
        self._maybe_start_idle(now)

        pose = Pose()
        pose.v["x"] = self.x
        act = self.action
        if act:
            t = now - self.action_start
            act.tl.sample(t, pose.v)
            if act.extra:
                act.extra(t, pose)

        # blinking
        if now >= self.next_blink:
            self.blink_until = now + 0.14
            self.next_blink = now + self.rng.uniform(2.0, 6.0)
        if now < self.blink_until:
            pose.v["eh"] = 0.0

        if act is None:
            pose.squash = 1 if (now % 1.6) > 0.8 else 0  # breathing

        if self.working:
            pose.laptop_open = True
            pose.screen_phase = int(now * 3) % 4
            at_desk = abs(pose.v["x"]) < 0.01 and (act is None or not act.blocks_typing)
            if at_desk and act is None:
                fast = int(now * 9)
                pose.right_arm = "type_down" if fast % 2 else "type_up"
                pose.left_arm = "low" if (fast // 2) % 2 else "rest"
                pose.v["edx"] = 1.0
                pose.v["brot"] = 1.5  # lean into the screen
                pose.squash = 0 if (now % 0.9) > 0.45 else 1
                r = random.Random(int(now * 8))
                pose.sparks = [(r.randint(27, 33), r.randint(20, 21)) for _ in range(r.randint(0, 2))]
            elif act is None and abs(pose.v["x"]) >= 0.01:
                self._begin(self._walk(0.0), now)
        pose.question = self.state == "waiting"
        pose.bang = now < self.bang_until and (int((self.bang_until - now) * 6) % 3 != 0)

        self._last_v = pose.v
        return pose

    @staticmethod
    def _final_x(action: Action) -> float:
        v = neutral()
        action.tl.sample(action.duration + 1.0, v)
        return v["x"]


DUMBBELL_AT = {
    "db_low": (2.5, 18.5),
    "db_low2": (2.5, 17.0),
    "db_mid": (2.5, 13.5),
    "db_high": (3.0, 9.5),
    "db_up": (4.0, 5.0),
}
