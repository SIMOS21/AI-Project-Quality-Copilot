"""Dedicated background worker for long-running controlled Agent missions."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.session import SessionLocal
from app.services.agent_service import execute_queued_agent_run, fail_stale_agent_runs
from app.workers.agent_queue import AgentQueueError, dequeue_agent_run

configure_logging()
logger = get_logger(__name__)
settings = get_settings()


def _recover_stale_runs() -> None:
    with SessionLocal() as db:
        recovered = fail_stale_agent_runs(db, settings=settings)
        if recovered:
            logger.warning("Recovered %s stale Agent mission(s).", recovered)


def _worker_loop(worker_index: int) -> None:
    last_recovery = 0.0
    logger.info("Agent worker slot %s ready.", worker_index)
    while True:
        now = time.monotonic()
        if worker_index == 0 and now - last_recovery >= max(30, settings.agent_stale_heartbeat_seconds // 2):
            try:
                _recover_stale_runs()
            except Exception:  # pragma: no cover - worker must stay alive
                logger.exception("Agent stale-run recovery failed.")
            last_recovery = now

        try:
            run_id = dequeue_agent_run(settings)
        except AgentQueueError:
            logger.exception("Agent queue read failed; retrying.")
            time.sleep(min(5, settings.agent_worker_poll_seconds))
            continue

        if run_id is None:
            continue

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
            logger.exception("Agent mission %s failed unexpectedly (worker=%s).", run_id, worker_index)


def run_forever() -> None:
    logger.info(
        "Agent worker started (queue=%s, release=%s, concurrency=%s).",
        settings.agent_queue_key,
        settings.app_release,
        settings.agent_worker_concurrency,
    )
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
