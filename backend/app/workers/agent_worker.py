"""Dedicated background worker for long-running controlled Agent missions."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.redis_client import get_redis_client
from app.db.session import SessionLocal
from app.repositories.agent_repository import AgentRepository
from app.services.agent_service import execute_queued_agent_run, fail_stale_agent_runs
from app.workers.agent_queue import AgentQueueError, dequeue_agent_run, enqueue_agent_run

configure_logging()
logger = get_logger(__name__)
settings = get_settings()


def _publish_worker_heartbeat() -> None:
    """Publish a short-lived process heartbeat used by 007O readiness checks."""
    try:
        client = get_redis_client()
        client.set(
            settings.agent_worker_heartbeat_key,
            str(time.time()),
            ex=settings.agent_worker_heartbeat_ttl_seconds,
        )
    except Exception:  # pragma: no cover - queue handling below remains authoritative
        logger.exception("Agent worker heartbeat publish failed.")


def _heartbeat_loop() -> None:
    interval = max(2.0, settings.agent_worker_heartbeat_ttl_seconds / 3)
    while True:
        _publish_worker_heartbeat()
        time.sleep(interval)


def _recover_stale_runs() -> None:
    with SessionLocal() as db:
        recovered = fail_stale_agent_runs(db, settings=settings)
        if recovered:
            logger.warning("Recovered %s stale Agent mission(s).", recovered)


def _reconcile_queued_runs() -> int:
    """Restore queued DB runs into Redis after transport loss/restart.

    A Redis restart or a worker crash immediately after BLPOP must not leave a
    QUEUED row blocking the project forever. Duplicate queue messages are safe:
    execute_queued_agent_run ignores any run that is no longer QUEUED.
    """
    restored = 0
    with SessionLocal() as db:
        queued = AgentRepository(db).list_queued_runs()
        for run in queued:
            if enqueue_agent_run(settings, run.id):
                restored += 1
    if restored:
        logger.warning("Restored %s queued Agent mission(s) into Redis.", restored)
    return restored


def _worker_loop(worker_index: int) -> None:
    last_recovery = 0.0
    logger.info("Agent worker slot %s ready.", worker_index)
    while True:
        _publish_worker_heartbeat()
        now = time.monotonic()
        recovery_interval = max(30, settings.agent_stale_heartbeat_seconds // 2)
        if worker_index == 0 and now - last_recovery >= recovery_interval:
            try:
                _recover_stale_runs()
                _reconcile_queued_runs()
            except Exception:  # pragma: no cover - worker must stay alive
                logger.exception("Agent queue/stale-run recovery failed.")
            last_recovery = now

        try:
            run_id = dequeue_agent_run(settings)
        except AgentQueueError:
            logger.exception("Agent queue read failed; retrying.")
            time.sleep(min(5, settings.agent_worker_poll_seconds))
            continue

        if run_id is None:
            continue

        _publish_worker_heartbeat()

        try:
            with SessionLocal() as db:
                result = execute_queued_agent_run(db, settings=settings, run_id=run_id)
                logger.info(
                    "Agent mission %s finished with status=%s (worker=%s).",
                    run_id,
                    result.status.value,
                    worker_index,
                )
        except Exception:  # pragma: no cover - service persists a safe failure state
            logger.exception(
                "Agent mission %s failed unexpectedly (worker=%s).", run_id, worker_index
            )


def run_forever() -> None:
    logger.info(
        "Agent worker started (queue=%s, release=%s, concurrency=%s).",
        settings.agent_queue_key,
        settings.app_release,
        settings.agent_worker_concurrency,
    )
    heartbeat_thread = threading.Thread(
        target=_heartbeat_loop,
        name="aqc-agent-heartbeat",
        daemon=True,
    )
    heartbeat_thread.start()
    with ThreadPoolExecutor(
        max_workers=settings.agent_worker_concurrency,
        thread_name_prefix="aqc-agent",
    ) as executor:
        futures = [
            executor.submit(_worker_loop, index)
            for index in range(settings.agent_worker_concurrency)
        ]
        for future in futures:
            future.result()


if __name__ == "__main__":
    run_forever()
