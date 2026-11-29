<img src="assets/icon.png" width="128" height="128" alt="">

# Clawd-Desktop

A pixel-art desktop pet. Clawd sits on your desktop and **types on his laptop while any
[T3 Code](https://t3.codes) thread is working**. When nothing is running he closes the
laptop and does idle things: blinks, leans to look around, walks, leaps across the desk,
waves, stretches, lifts weights, and naps after a couple of quiet minutes. When the last
thread finishes he stomps and throws confetti.

The motion (lean, crouch-and-leap arc, confetti stomp, weight-lifting holds) follows the
timings and easings from
[Reverse-Engineering Claude AI's Mascot Animations with SVG and GSAP](https://tympanus.net/codrops/2026/05/05/reverse-engineering-claude-ais-mascot-animations-with-svg-and-gsap/)
(Codrops), rebuilt as tweens in Python.

Runs on **Windows and Linux** (Python + Qt/PySide6).

## Two looks

- **Original sprites (default when available).** If the Claude desktop app is installed, the pet
  reads Clawd's own pixel animations from it at startup: the laptop typing loop, putting the
  laptop away, confetti, and idle clips such as looking around, waving, swaying, thinking,
  dancing and meditating. The sprites are decoded in memory from the app's `app.asar`;
  **nothing from the Claude app is copied into this repository**, and nothing is written to disk.
  They are Anthropic's artwork, so keep it that way and don't commit or redistribute them.
- **Built-in animation (fallback).** Used when the Claude app isn't found (Claude Desktop has no
  official Linux build), when its format changes, or with `--classic`.

Where it looks for the app: the Microsoft Store and Squirrel installs on Windows,
`/Applications/Claude.app` on macOS, and common community packages on Linux
(`/usr/lib/claude-desktop*`, `/opt/Claude*`, Flatpak). Point it elsewhere with
`--claude-asar PATH` or `CLAWD_CLAUDE_ASAR`.

## Run

Windows:

```bat
run.cmd
```

Linux:

```sh
./run.sh
```

The first run creates `.venv/` and installs `PySide6-Essentials`. Requires Python 3.10+.

Both scripts start Clawd in the background and return. He stays hidden while T3 Code is
closed and appears when it starts (he watches for the T3 server process named in
`~/.t3/userdata/server-runtime.json`). Quit him from his right-click menu or from the tray icon. Only one Clawd runs at a time.
Without a system tray he stays visible. On Linux his output goes to `~/.cache/clawd.log`.

Manual:

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt   # Windows: .venv\Scripts\python
.venv/bin/python -m clawd_pet
```

Options: `--scale N` (pixel size, 2-8), `--interval SECONDS` (poll rate, default 1.5),
`--t3-home PATH` (default `$T3CODE_HOME` or `~/.t3`), `--classic` (built-in animation),
`--claude-asar PATH` (Claude app's `app.asar`), `--always-show` (stay visible while T3 Code is closed;
also a toggle in the tray menu, remembered).

## Controls

- **Drag** to move him. The position is remembered.
- **Click** to poke him (he hops).
- **Right-click** for a menu: size, always-on-top, tricks (every animation the current look has), quit.
- **Hover** to see how many T3 threads are waiting for you, working or queued.
- **Tray icon**: status on hover; menu to keep him visible while T3 Code is closed, and quit.

## Session states

| T3 Code | Clawd (original sprites) | Clawd (built-in) |
| --- | --- | --- |
| A thread waits for you (approval or question pending, or run `waiting`) | puts the laptop away, "?" over his head, points and waves at you | "?" over his head, waves and hops |
| A run is `preparing` / `starting` / `running` | unpacks the laptop and types | opens the laptop and types |
| Only queued runs | thinks, looks around | looks around |
| Nothing open | idle clips, meditates after 2 quiet minutes | idle tricks, naps after 2 quiet minutes |
| A run just `completed` | confetti | confetti stomp |
| A run just `failed` | facepalm | facepalm |
| A run was `interrupted` / `cancelled` | disappointed | shrug |

"Waiting for you" wins over "working", so a blocked session gets your attention even while
others still run. End-of-run reactions play once nothing else is working.

## How it reads T3 Code

Every 1.5 s it opens `~/.t3/userdata/statev2.sqlite` **read-only**: open runs from
`orchestration_v2_projection_runs`, pending rows from `orchestration_v2_projection_runtime_requests`,
and the final status of runs that closed since the last poll. If the T3 server process in
`server-runtime.json` is gone, runs left over from a crash are ignored. Nothing is ever
written to T3 Code's data.

Debug the detector on its own:

```sh
python -m clawd_pet.t3status
```

## Linux notes

- Transparency needs a compositing window manager (GNOME, KDE, and most modern desktops have one).
- On Wayland the pet runs through XWayland (`QT_QPA_PLATFORM=xcb`), because Wayland doesn't let
  apps place or drag their own windows. Install `libxcb-cursor0` (Debian/Ubuntu) or `xcb-util-cursor`
  (Fedora/Arch) if Qt complains about the xcb plugin. Set `QT_QPA_PLATFORM=wayland` yourself to override.
- Debian/Ubuntu need `python3-venv` for `run.sh`.

## Start with your session

- Windows: press `Win+R`, run `shell:startup`, and put a shortcut to `run.cmd` there.
- Linux: create `~/.config/autostart/clawd.desktop`:

  ```ini
  [Desktop Entry]
  Type=Application
  Name=Clawd
  Exec=/path/to/clawd-desktop/run.sh
  X-GNOME-Autostart-enabled=true
  ```

## Layout

| File | Purpose |
| --- | --- |
| `clawd_pet/t3status.py` | Read-only T3 Code state watcher |
| `clawd_pet/claude_sprites.py` | Finds the Claude app, reads `app.asar`, decodes the clawd-quest sprites and clips |
| `clawd_pet/engines.py` | `ClaudeSpriteEngine` (original sprites) and `ClassicEngine` (built-in), same interface |
| `clawd_pet/animation.py` | GSAP-style tween timelines and the idle/working state machine; produces a `Pose` per frame |
| `clawd_pet/sprite.py` | Renderer: rectangles on a 64x36 grid, scaled, legs clipped at the ground |
| `clawd_pet/app.py` | Transparent, frameless, always-on-top Qt window |
