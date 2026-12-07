"""L1 draft review queue: generated output is never publishable without two confirmations."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


class PublishBlocked(PermissionError):
    """Raised when code tries to publish an L1 draft without both confirmations."""


def _utc_iso(now: datetime) -> str:
    return now.isoformat().replace("+00:00", "Z")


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
        if draft_id not in self._existing_ids():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry


def assert_publishable(entry: dict, staff_confirmed: bool, guest_confirmed: bool) -> bool:
    """Guard for any downstream publisher; raises unless both confirmations are true."""
    if not staff_confirmed or not guest_confirmed:
        raise PublishBlocked("draft " + str(entry.get("draft_id")) + " needs staff_confirmed and guest_confirmed before publishing")
    return True
