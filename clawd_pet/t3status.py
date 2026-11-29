"""Watch T3 Code session states.

T3 Code keeps its state in ``<T3CODE_HOME>/userdata/statev2.sqlite``. The database is
opened read-only, so the pet never interferes with T3 Code.

- Runs (``orchestration_v2_projection_runs.status``) move through
  ``queued`` -> ``preparing`` / ``starting`` -> ``running`` (``waiting`` while blocked) and
  end as ``completed``, ``failed``, ``interrupted`` or ``cancelled``.
- Approvals and questions for the user are rows in
  ``orchestration_v2_projection_runtime_requests`` with ``status = 'pending'``.

The watcher reduces this to one pet state (see ``Snapshot.state``) plus events for runs
that just ended.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

WORKING_STATUSES = ("preparing", "starting", "running")
WAITING_STATUSES = ("waiting",)
QUEUED_STATUSES = ("queued",)
OPEN_STATUSES = WORKING_STATUSES + WAITING_STATUSES + QUEUED_STATUSES
# terminal run status -> event name
END_EVENTS = {"completed": "completed", "failed": "failed", "interrupted": "interrupted", "cancelled": "interrupted"}

OPEN_RUNS_SQL = f"""
SELECT r.run_id, r.thread_id, r.status
FROM orchestration_v2_projection_runs r
JOIN orchestration_v2_projection_threads t ON t.thread_id = r.thread_id
WHERE r.status IN ({",".join("?" * len(OPEN_STATUSES))})
  AND t.deleted_at IS NULL
"""
PENDING_REQUESTS_SQL = """
SELECT DISTINCT q.thread_id
FROM orchestration_v2_projection_runtime_requests q
JOIN orchestration_v2_projection_threads t ON t.thread_id = q.thread_id
WHERE q.status = 'pending' AND t.deleted_at IS NULL
"""


@dataclass
class Snapshot:
    working: int = 0  # threads with a run in progress
    waiting: int = 0  # threads waiting for the user (pending approval/question, or run 'waiting')
    queued: int = 0  # threads whose next run is queued

    @property
    def state(self) -> str:
        """'waiting' beats 'working' beats 'queued' beats 'idle': the user's attention comes first."""
        if self.waiting:
            return "waiting"
        if self.working:
            return "working"
        if self.queued:
            return "queued"
        return "idle"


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
        self.snapshot = Snapshot()
        self.error: str | None = None
        self.t3_running: bool | None = None  # None until the first poll
        self._open_runs: dict[str, str] | None = None  # run_id -> status at the last poll
        self._events: list[str] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="t3-watcher", daemon=True)

    # kept for callers that only care about "busy or not"
    @property
    def working(self) -> bool:
        return self.snapshot.working > 0

    @property
    def active_threads(self) -> int:
        return self.snapshot.working

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def drain_events(self) -> list[str]:
        """Events since the last call: 'completed', 'failed' or 'interrupted', one per ended run."""
        with self._lock:
            events, self._events = self._events, []
        return events

    def _server_running(self) -> bool:
        # Runs left open by a crashed server must not keep the pet busy.
        try:
            data = json.loads(self.runtime_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return True  # unknown: trust the database
        pid = data.get("pid")
        return pid_alive(int(pid)) if isinstance(pid, int) else True

    def server_present(self) -> bool:
        """True while a T3 Code server is up: its runtime file names a live process.

        Strict, unlike ``_server_running``: an unreadable file or one without a pid counts as down.
        """
        try:
            pid = json.loads(self.runtime_path.read_text(encoding="utf-8")).get("pid")
            return isinstance(pid, int) and pid_alive(pid)
        except Exception:  # never let a bad runtime file kill the watcher thread
            return False

    def poll_once(self) -> tuple[Snapshot, list[str]]:
        if not self.db_path.exists():
            raise FileNotFoundError(f"T3 Code database not found: {self.db_path}")
        if not self._server_running():
            self._open_runs = {}
            return Snapshot(), []
        uri = self.db_path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=1.0)
        try:
            rows = conn.execute(OPEN_RUNS_SQL, OPEN_STATUSES).fetchall()
            pending = {tid for (tid,) in conn.execute(PENDING_REQUESTS_SQL)}

            open_runs = {run_id: status for run_id, _, status in rows}
            events: list[str] = []
            if self._open_runs is not None:
                ended = [rid for rid in self._open_runs if rid not in open_runs]
                if ended:
                    marks = ",".join("?" * len(ended))
                    for (status,) in conn.execute(
                        f"SELECT status FROM orchestration_v2_projection_runs WHERE run_id IN ({marks})", ended
                    ):
                        if status in END_EVENTS:
                            events.append(END_EVENTS[status])
            self._open_runs = open_runs
        finally:
            conn.close()

        def threads(statuses: tuple[str, ...]) -> set[str]:
            return {tid for _, tid, st in rows if st in statuses}

        waiting = threads(WAITING_STATUSES) | pending
        working = threads(WORKING_STATUSES)
        queued = threads(QUEUED_STATUSES) - working - waiting
        snap = Snapshot(
            working=len(working - waiting),
            waiting=len(waiting),
            queued=len(queued),
        )
        return snap, events

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.t3_running = self.server_present()
            try:
                snap, events = self.poll_once()
                self.snapshot = snap
                self.error = None
                if events:
                    with self._lock:
                        self._events.extend(events)
            except Exception as exc:  # keep polling; T3 Code may start later
                self.snapshot = Snapshot()
                self.error = str(exc)
            self._stop.wait(self.interval)


if __name__ == "__main__":
    w = T3Watcher()
    while True:
        try:
            s, ev = w.poll_once()
            print(time.strftime("%H:%M:%S"), "t3 up" if w.server_present() else "t3 down", s.state, s, ev or "")
        except Exception as e:
            print("error:", e)
        time.sleep(2)
