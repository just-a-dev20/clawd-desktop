"""Detect whether any T3 Code thread is currently working.

T3 Code keeps its state in ``<T3CODE_HOME>/userdata/statev2.sqlite``. A thread
is "working" while it has a row in ``orchestration_v2_projection_runs`` with
``status = 'running'``. The database is opened read-only, so the pet never
interferes with T3 Code.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path

ACTIVE_STATUSES = ("running", "starting", "queued", "pending")

QUERY = f"""
SELECT COUNT(DISTINCT r.thread_id)
FROM orchestration_v2_projection_runs r
JOIN orchestration_v2_projection_threads t ON t.thread_id = r.thread_id
WHERE r.status IN ({",".join("?" * len(ACTIVE_STATUSES))})
  AND t.deleted_at IS NULL
"""


def default_t3_home() -> Path:
    env = os.environ.get("T3CODE_HOME")
    return Path(env).expanduser() if env else Path.home() / ".t3"


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


class T3Watcher:
    """Polls the T3 Code state database on a background thread."""

    def __init__(self, t3_home: Path | None = None, interval: float = 1.5):
        self.home = t3_home or default_t3_home()
        self.db_path = self.home / "userdata" / "statev2.sqlite"
        self.runtime_path = self.home / "userdata" / "server-runtime.json"
        self.interval = interval
        self.active_threads = 0
        self.error: str | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="t3-watcher", daemon=True)

    @property
    def working(self) -> bool:
        return self.active_threads > 0

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _server_running(self) -> bool:
        # Runs left as 'running' by a crashed server must not keep the pet typing.
        try:
            data = json.loads(self.runtime_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return True  # unknown: trust the database
        pid = data.get("pid")
        return pid_alive(int(pid)) if isinstance(pid, int) else True

    def poll_once(self) -> int:
        if not self.db_path.exists():
            raise FileNotFoundError(f"T3 Code database not found: {self.db_path}")
        if not self._server_running():
            return 0
        uri = self.db_path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=1.0)
        try:
            (count,) = conn.execute(QUERY, ACTIVE_STATUSES).fetchone()
        finally:
            conn.close()
        return int(count or 0)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.active_threads = self.poll_once()
                self.error = None
            except Exception as exc:  # keep polling; T3 Code may start later
                self.active_threads = 0
                self.error = str(exc)
            self._stop.wait(self.interval)


if __name__ == "__main__":
    w = T3Watcher()
    while True:
        try:
            print(time.strftime("%H:%M:%S"), "working threads:", w.poll_once())
        except Exception as e:
            print("error:", e)
        time.sleep(2)
