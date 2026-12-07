"""L1 draft queue: two confirmations required before anything can be published."""

from __future__ import annotations

import json
import threading

import pytest

from show_notes.queue import PublishBlocked, ReviewQueue, assert_publishable

from datetime import datetime, timezone

FIXED_NOW = datetime(2026, 12, 7, 0, 0, 0, tzinfo=timezone.utc)


def test_queue_entry_is_l1_draft_and_blocked(ep01, tmp_path):
    path = tmp_path / "queue.jsonl"
    queue = ReviewQueue(path)
    entry = queue.append(ep01["document"], 1, FIXED_NOW)
    assert entry["status"] == "L1_DRAFT_PENDING_REVIEW"
    assert entry["staff_confirmed"] is False
    assert entry["guest_confirmed"] is False
    assert entry["publish_blocked"] is True
    assert entry["draft_id"].startswith("l1-")
    stored = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert stored["draft_id"] == entry["draft_id"]


def test_queue_deduplicates_same_document(ep01, tmp_path):
    path = tmp_path / "queue.jsonl"
    queue = ReviewQueue(path)
    queue.append(ep01["document"], 1, FIXED_NOW)
    queue.append(ep01["document"], 1, FIXED_NOW)
    assert len([line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]) == 1


def test_publish_requires_both_confirmations(ep01, tmp_path):
    entry = ReviewQueue(tmp_path / "queue.jsonl").append(ep01["document"], 1, FIXED_NOW)
    with pytest.raises(PublishBlocked):
        assert_publishable(entry, staff_confirmed=False, guest_confirmed=False)
    with pytest.raises(PublishBlocked):
        assert_publishable(entry, staff_confirmed=True, guest_confirmed=False)
    assert assert_publishable(entry, staff_confirmed=True, guest_confirmed=True) is True


def test_delivery_flags_are_enforced(ep01):
    document = json.loads(json.dumps(ep01["document"], ensure_ascii=False))
    document["delivery"]["publish_blocked"] = False
    from show_notes.postcheck import check_delivery_flags

    violations = check_delivery_flags(document)
    assert any(item.code == "delivery_flag" for item in violations)


def test_concurrent_appends_are_atomic(ep01, tmp_path):
    path = tmp_path / "queue.jsonl"
    queue = ReviewQueue(path)
    workers, per_worker = 8, 50
    barrier = threading.Barrier(workers)
    errors: list[Exception] = []

    def worker(worker_id: int) -> None:
        barrier.wait()
        for index in range(per_worker):
            document = json.loads(json.dumps(ep01["document"], ensure_ascii=False))
            document["episode_id"] = f"FX-CONC-{worker_id}-{index}"
            try:
                queue.append(document, 1, FIXED_NOW)
            except Exception as exc:  # noqa: BLE001 - collected for assertion
                errors.append(exc)

    threads = [threading.Thread(target=worker, args=(worker_id,)) for worker_id in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == workers * per_worker
    for line in lines:
        payload = json.loads(line)
        assert payload["status"] == "L1_DRAFT_PENDING_REVIEW"
