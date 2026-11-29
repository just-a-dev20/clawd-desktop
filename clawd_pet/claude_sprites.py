"""Load Clawd's original pixel animations from the locally installed Claude desktop app.

Nothing is copied into this project: the sprites are read at runtime from the user's own
Claude install (``app.asar`` -> ``clawdQuestEngine-*.js``) and kept in memory only. If the
app is missing or its format changed, ``load_library`` returns None and the pet falls back
to its own hand-built animation.

Sprite format (from the app's clawd-quest engine): each sprite has a palette, a base frame
(one base-36 palette index per pixel, "." = transparent) and per-frame deltas
("<index base36><value>" items, comma separated) applied cumulatively. ``a0`` is the box of
the standing body; its bottom centre is the anchor used to line sprites up.
"""

from __future__ import annotations

import glob
import json
import os
import re
import struct
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtGui import QColor, QImage

ENGINE_RE = re.compile(r"clawdQuestEngine-[\w-]+\.js$")


# --------------------------------------------------------------------------- locating Claude


def _windows_store_location() -> list[Path]:
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "(Get-AppxPackage -Name Claude).InstallLocation"],
            capture_output=True, text=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [Path(line.strip()) / "app" / "resources" / "app.asar" for line in out.splitlines() if line.strip()]


def candidate_asars() -> list[Path]:
    env = os.environ.get("CLAWD_CLAUDE_ASAR")
    if env:
        return [Path(env).expanduser()]
    found: list[str] = []
    home = Path.home()
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local"))
        found += sorted(glob.glob(os.path.join(local, "AnthropicClaude", "app-*", "resources", "app.asar")), reverse=True)
        found += [str(p) for p in _windows_store_location()]
    elif sys.platform == "darwin":
        found += ["/Applications/Claude.app/Contents/Resources/app.asar",
                  str(home / "Applications/Claude.app/Contents/Resources/app.asar")]
    else:  # Linux: community packages of Claude Desktop
        for pattern in ("/usr/lib/claude-desktop*/app.asar", "/usr/lib/claude-desktop*/resources/app.asar",
                        "/usr/lib64/claude-desktop*/app.asar", "/opt/[Cc]laude*/resources/app.asar",
                        "/usr/share/claude-desktop*/app.asar", str(home / ".local/share/claude-desktop*/**/app.asar"),
                        "/var/lib/flatpak/app/*laude*/current/active/files/**/app.asar",
                        str(home / ".local/share/flatpak/app/*laude*/current/active/files/**/app.asar")):
            found += glob.glob(pattern, recursive=True)
    return [Path(p) for p in dict.fromkeys(found) if Path(p).is_file()]


# --------------------------------------------------------------------------- asar


def _read_from_asar(asar: Path, name_re: re.Pattern[str]) -> bytes | None:
    with open(asar, "rb") as f:
        _, header_size, _, json_len = struct.unpack("<4I", f.read(16))
        header = json.loads(f.read(json_len))
        base = 8 + header_size

        def walk(node: dict, path: str):
            for k, v in node.get("files", {}).items():
                p = f"{path}/{k}"
                if "files" in v:
                    yield from walk(v, p)
                else:
                    yield p, v

        for path, entry in walk(header, ""):
            if not name_re.search(path):
                continue
            if entry.get("unpacked"):
                return (Path(str(asar) + ".unpacked") / path.lstrip("/")).read_bytes()
            f.seek(base + int(entry["offset"]))
            return f.read(int(entry["size"]))
    return None


# --------------------------------------------------------------------------- data model


@dataclass
class Sprite:
    name: str
    w: int
    h: int
    palette: list[QColor]
    frames: list[list[int]]
    ax: float  # anchor: bottom centre of the standing body
    ay: float
    _images: dict[int, QImage] = field(default_factory=dict, repr=False)

    def image(self, index: int) -> QImage:
        index = max(0, min(index, len(self.frames) - 1))
        img = self._images.get(index)
        if img is None:
            img = QImage(self.w, self.h, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(0)
            for i, c in enumerate(self.frames[index]):
                if c != 255 and c < len(self.palette):
                    img.setPixelColor(i % self.w, i // self.w, self.palette[c])
            self._images[index] = img
        return img


@dataclass
class Clip:
    key: str
    sprite: str
    start: int
    fps: int
    end: int | None = None
    loop: tuple[int, int] | None = None
    one_shot: bool = False

    def frame_at(self, t: float) -> tuple[int, bool]:
        """Frame index at t seconds into the clip, and whether a one-shot clip has finished."""
        f = self.start + int(t * self.fps)
        if self.loop is not None:
            lo, hi = self.loop
            if f > hi:
                f = lo + (f - lo) % (hi - lo + 1)
            return f, False
        end = self.end if self.end is not None else self.start
        return min(f, end), f > end

    @property
    def duration(self) -> float:
        if self.loop is not None:
            return float("inf")
        return ((self.end or self.start) - self.start + 1) / self.fps


@dataclass
class SpriteLibrary:
    source: Path
    sprites: dict[str, Sprite]
    clips: dict[str, Clip]


# --------------------------------------------------------------------------- parsing

SPRITE_START = re.compile(r"\b([A-Z]\w*):\{cat:\"\w+\",w:(\d+),h:(\d+)")
CLIP_RE = re.compile(r"\b(\w+):\{sp:\"(\w+)\"([^}]*)\}")


def _decode_frames(base: str, deltas: list[str]) -> list[list[int]]:
    cur = [255 if ch == "." else int(ch, 36) for ch in base]
    frames = [cur[:]]
    for d in deltas:
        if d:
            for item in d.split(","):
                idx = int(item[:-1], 36)
                if idx < len(cur):  # the engine writes into a Uint8Array, which ignores out-of-range writes
                    cur[idx] = 255 if item[-1] == "." else int(item[-1], 36)
        frames.append(cur[:])
    return frames


def parse_engine(js: str) -> tuple[dict[str, Sprite], dict[str, Clip]]:
    sprites: dict[str, Sprite] = {}
    starts = list(SPRITE_START.finditer(js))
    for n, m in enumerate(starts):
        seg = js[m.start(): starts[n + 1].start() if n + 1 < len(starts) else m.start() + 500_000]
        try:
            name, w, h = m.group(1), int(m.group(2)), int(m.group(3))
            palette = [QColor(c) for c in json.loads(re.search(r"palette:(\[[^\]]*\])", seg).group(1))]
            base = re.search(r'base:"([^"]*)"', seg).group(1)
            dm = re.search(r'deltas:(?:"([^"]*)"\.split\("(.)"\)|(\[[^\]]*\]))', seg)
            deltas = dm.group(1).split(dm.group(2)) if dm.group(1) is not None else json.loads(dm.group(3))
            am = re.search(r"a0:\[(\d+),(\d+),(\d+),(\d+)\]", seg)
            ax0, ay0, aw, ah = (int(v) for v in am.groups()) if am else (0, 0, w, h)
            if aw <= 0:
                ax0, ay0, aw, ah = 0, 0, w, h
            if len(base) != w * h:
                continue
            sprites[name] = Sprite(name, w, h, palette, _decode_frames(base, deltas), ax0 + aw / 2, ay0 + ah)
        except (AttributeError, ValueError, TypeError):
            continue

    clips: dict[str, Clip] = {}
    for m in CLIP_RE.finditer(js):
        key, sp, body = m.groups()
        if sp not in sprites:
            continue
        start = re.search(r"start:(\d+)", body)
        fps = re.search(r"fps:(\d+)", body)
        if not (start and fps):
            continue
        end = re.search(r"end:(\d+)", body)
        loop = re.search(r"loop:\[(\d+),(\d+)\]", body)
        clips[key] = Clip(
            key, sp, int(start.group(1)), int(fps.group(1)),
            end=int(end.group(1)) if end else None,
            loop=(int(loop.group(1)), int(loop.group(2))) if loop else None,
            one_shot="oneShot" in body,
        )
    return sprites, clips


REQUIRED_CLIPS = ("laptop", "laptopOut")


def load_library(asar: Path | None = None) -> SpriteLibrary | None:
    for path in [asar] if asar else candidate_asars():
        try:
            data = _read_from_asar(path, ENGINE_RE)
        except (OSError, ValueError, struct.error):
            continue
        if not data:
            continue
        sprites, clips = parse_engine(data.decode("utf-8", errors="replace"))
        if all(k in clips for k in REQUIRED_CLIPS) and "LookingAround" in sprites:
            return SpriteLibrary(path, sprites, clips)
    return None
