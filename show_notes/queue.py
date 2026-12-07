"""L1 draft review queue: generated output is never publishable without two confirmations."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterator

_PROCESS_LOCK = threading.Lock()


class PublishBlocked(PermissionError):
    """Raised when code tries to publish an L1 draft without both confirmations."""


def _utc_iso(now: datetime) -> str:
    return now.isoformat().replace("+00:00", "Z")


@contextmanager
def queue_lock(path: str | Path, timeout: float = 30.0) -> Iterator[None]:
    """Cross-process exclusive lock for one queue file.

    Threads in this process are serialized by a module lock, and other processes
    by an OS file lock: msvcrt.locking on a sibling .lock file (Windows) or
    fcntl.flock (POSIX). The lock is held for the whole read-dedupe-append
    sequence, so partial JSONL lines cannot interleave.
    """
    lock_path = Path(str(path) + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with _PROCESS_LOCK:
        handle = lock_path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt

                deadline = time.monotonic() + timeout
                while True:
                    try:
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise TimeoutError(f"could not lock review queue within {timeout}s: {lock_path}")
                        time.sleep(0.005)
                try:
                    yield
                finally:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


@dataclass
class ReviewQueue:
    """Append-only JSONL queue; duplicate draft ids are ignored on re-runs."""

    path: Path

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _existing_ids(self) -> set[str]:
        if not self.path.exists():
            return set()
        ids: set[str] = set()
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict) and payload.get("draft_id"):
                ids.add(str(payload["draft_id"]))
        return ids

    def append(self, document: dict, attempts: int, now: datetime) -> dict:
        canonical = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        draft_id = "l1-" + digest[:12]
        entry = {
            "draft_id": draft_id,
            "episode_id": document.get("episode_id", ""),
            "prompt_version": document.get("prompt_version", ""),
            "status": "L1_DRAFT_PENDING_REVIEW",
            "staff_confirmed": False,
            "guest_confirmed": False,
            "publish_blocked": True,
            "attempts": attempts,
            "created_at": _utc_iso(now),
            "output_sha256": digest,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with queue_lock(self.path):
            if draft_id not in self._existing_ids():
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry


def assert_publishable(entry: dict, staff_confirmed: bool, guest_confirmed: bool) -> bool:
    """Guard for any downstream publisher; raises unless both confirmations are true."""
    if not staff_confirmed or not guest_confirmed:
        raise PublishBlocked("draft " + str(entry.get("draft_id")) + " needs staff_confirmed and guest_confirmed before publishing")
    return True
