"""Frameless, transparent, always-on-top window hosting Clawd."""

from __future__ import annotations

import argparse
import getpass
import os
import sys
import time
from pathlib import Path

if sys.platform.startswith("linux") and os.environ.get("WAYLAND_DISPLAY") and "QT_QPA_PLATFORM" not in os.environ:
    # Wayland forbids apps from positioning or dragging their own windows;
    # XWayland (xcb) lets the pet sit where you put it.
    os.environ["QT_QPA_PLATFORM"] = "xcb"

from PySide6.QtCore import QDir, QLockFile, QPoint, QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QGuiApplication, QIcon, QPainter
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from .claude_sprites import load_library
from .engines import ClassicEngine, ClaudeSpriteEngine
from .t3status import T3Watcher, default_t3_home

FRAME_MS = 50
DRAG_THRESHOLD = 4
# A frozen build (PyInstaller) unpacks bundled data under sys._MEIPASS.
ICON_PATH = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "assets" / "icon.ico"


class PetWindow(QWidget):
    def __init__(self, watcher: T3Watcher, engine: ClassicEngine | ClaudeSpriteEngine, scale: int | None = None,
                 always_show: bool = False):
        super().__init__(None)
        self.watcher = watcher
        self.engine = engine
        self.always_show = always_show
        self.tray: QSystemTrayIcon | None = None
        self.settings = QSettings("clawd-desktop", "clawd-pet")
        self.on_top = self.settings.value("on_top", True, type=bool)
        self.scale = scale or self.settings.value("scale", 4, type=int)

        self._apply_flags()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Clawd")
        self._apply_scale()

        self._press_pos: QPoint | None = None
        self._press_window_pos = QPoint()
        self._dragging = False

        self._restore_position()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(FRAME_MS)

    # -- window setup -----------------------------------------------------
    def _apply_flags(self) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.NoDropShadowWindowHint
        if self.on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    def _apply_scale(self) -> None:
        w, h = self.engine.size
        self.setFixedSize(w * self.scale, h * self.scale)

    def _restore_position(self) -> None:
        pos = self.settings.value("pos")
        screen = QGuiApplication.primaryScreen().availableGeometry()
        if isinstance(pos, QPoint) and any(s.availableGeometry().contains(pos) for s in QGuiApplication.screens()):
            self.move(pos)
        else:
            self.move(screen.right() - self.width() - 24, screen.bottom() - self.height())

    # -- animation --------------------------------------------------------
    def _tick(self) -> None:
        now = time.monotonic()
        snap = self.watcher.snapshot
        self.engine.update(snap.state, self.watcher.drain_events(), now)
        if self.watcher.error:
            tip = f"Clawd: can't read T3 Code state\n{self.watcher.error}"
        else:
            parts = [f"{n} {label}" for n, label in ((snap.waiting, "waiting for you"), (snap.working, "working"),
                                                     (snap.queued, "queued")) if n]
            headline = {"waiting": "Clawd needs you", "working": "Clawd is typing",
                        "queued": "Clawd is thinking", "idle": "Clawd is chilling"}[snap.state]
            tip = f"{headline} — " + (", ".join(parts) + " (T3 threads)" if parts else "no T3 threads active")
        if tip != self.toolTip():
            self.setToolTip(tip)
            if self.tray:
                self.tray.setToolTip(tip)
        self._sync_visibility()
        if self.isVisible():
            self.update()

    def _sync_visibility(self) -> None:
        """Show Clawd while T3 Code runs, hide him while it's closed."""
        running = self.watcher.t3_running
        if running is None:  # no poll yet
            return
        want = running or self.always_show
        if want and not self.isVisible():
            self.show()
        elif not want and self.isVisible() and self._press_pos is None:
            self.hide()

    def make_tray(self) -> None:
        """Tray icon, so Clawd can be quit while he's hidden."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            # Without a tray a hidden Clawd could only be killed, so keep him visible.
            print("clawd: no system tray, staying visible while T3 Code is closed", file=sys.stderr)
            self.always_show = True
            return
        self.tray = QSystemTrayIcon(QApplication.windowIcon(), self)
        self.tray.setToolTip("Clawd")
        menu = QMenu(self)
        show = QAction("Show when T3 Code is closed", menu, checkable=True, checked=self.always_show)
        show.triggered.connect(self._set_always_show)
        menu.addAction(show)
        menu.addSeparator()
        menu.addAction("Quit", QApplication.quit)
        self.tray.setContextMenu(menu)
        self.tray.show()

    def _set_always_show(self, checked: bool) -> None:
        self.always_show = checked
        self.settings.setValue("always_show", checked)
        self._sync_visibility()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.GlobalColor.transparent)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        self.engine.paint(p, self.scale, time.monotonic())
        p.end()

    # -- mouse: drag to move, click to poke --------------------------------
    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._press_pos = e.globalPosition().toPoint()
            self._press_window_pos = self.pos()
            self._dragging = False

    def mouseMoveEvent(self, e) -> None:
        if self._press_pos is None:
            return
        delta = e.globalPosition().toPoint() - self._press_pos
        if self._dragging or delta.manhattanLength() > DRAG_THRESHOLD:
            self._dragging = True
            self.move(self._press_window_pos + delta)

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton or self._press_pos is None:
            return
        if self._dragging:
            self.settings.setValue("pos", self.pos())
        else:
            self.engine.poke(time.monotonic())
        self._press_pos = None
        self._dragging = False

    def contextMenuEvent(self, e) -> None:
        menu = QMenu(self)
        status = menu.addAction(self.toolTip().splitlines()[0] if self.toolTip() else "Clawd")
        status.setEnabled(False)
        menu.addSeparator()

        size_menu = menu.addMenu("Size")
        group = QActionGroup(size_menu)
        for s in (2, 3, 4, 5, 6, 8):
            act = QAction(f"{s}x", size_menu, checkable=True, checked=(s == self.scale))
            act.triggered.connect(lambda _=False, s=s: self._set_scale(s))
            group.addAction(act)
            size_menu.addAction(act)

        top = QAction("Always on top", menu, checkable=True, checked=self.on_top)
        top.triggered.connect(self._toggle_on_top)
        menu.addAction(top)
        tricks = menu.addMenu("Tricks")
        for label, name in self.engine.tricks:
            tricks.addAction(label, lambda n=name: self.engine.start(n, time.monotonic()))
        menu.addSeparator()
        menu.addAction("Quit", QApplication.quit)
        menu.exec(e.globalPos())

    def _set_scale(self, s: int) -> None:
        bottom_right = self.geometry().bottomRight()
        self.scale = s
        self.settings.setValue("scale", s)
        self._apply_scale()
        self.move(bottom_right.x() - self.width() + 1, bottom_right.y() - self.height() + 1)
        self.settings.setValue("pos", self.pos())

    def _toggle_on_top(self, checked: bool) -> None:
        self.on_top = checked
        self.settings.setValue("on_top", checked)
        pos = self.pos()
        self._apply_flags()
        self.move(pos)
        self.show()  # setWindowFlags hides the window; the next tick hides it again if T3 Code is closed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="clawd-pet", description="Clawd desktop pet for T3 Code")
    parser.add_argument("--t3-home", type=Path, default=None, help=f"T3 Code home (default: {default_t3_home()})")
    parser.add_argument("--scale", type=int, default=None, help="pixel scale (2-8)")
    parser.add_argument("--classic", action="store_true", help="use the built-in animation, not the Claude app's sprites")
    parser.add_argument("--claude-asar", type=Path, default=None, help="path to the Claude desktop app's app.asar")
    parser.add_argument("--interval", type=float, default=1.5, help="seconds between T3 state polls")
    parser.add_argument("--always-show", action="store_true", default=None,
                        help="stay visible while T3 Code is closed (default: hide)")
    args = parser.parse_args(argv)

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Clawd")
    app.setWindowIcon(QIcon(str(ICON_PATH)))
    app.setQuitOnLastWindowClosed(False)  # Clawd hides while T3 Code is closed; quit from his menu or the tray

    # One Clawd at a time: he starts hidden, so a second launch is easy to make by accident.
    # per user: /tmp is shared on Linux
    lock = QLockFile(QDir.temp().filePath(f"clawd-desktop-{getpass.getuser()}.lock"))
    if not lock.tryLock(0):
        print("clawd: already running", file=sys.stderr)
        return 0

    watcher = T3Watcher(args.t3_home, args.interval)
    watcher.start()
    lib = None if args.classic else load_library(args.claude_asar)
    now = time.monotonic()
    engine = ClaudeSpriteEngine(lib, now) if lib else ClassicEngine(now)
    if lib:
        print(f"clawd: using sprites from {lib.source}", file=sys.stderr)
    elif not args.classic:
        print("clawd: Claude desktop app not found, using built-in animation", file=sys.stderr)
    always_show = args.always_show or QSettings("clawd-desktop", "clawd-pet").value("always_show", False, type=bool)
    pet = PetWindow(watcher, engine, args.scale, always_show)
    pet.make_tray()  # the window shows itself once the first poll finds T3 Code running
    code = app.exec()
    watcher.stop()
    return code
