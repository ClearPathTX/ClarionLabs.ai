"""Worker bootstrap smoke test.

Verifies every Celery-registered task module can be imported cleanly at
worker startup. If any module fails to import (raises an exception at
module load time — e.g. a `mkdir` PermissionError, a missing env var, a
network call that times out), we abort the worker process with a single
aggregated error listing every failure.

Why this exists. The previous behaviour was silent-and-deadly: a single
`PermissionError` in `app.ml.model_versioning` (called at module import
time) took down the entire worker bootstrap. Beat kept firing tasks into
a dead worker; ~60 scheduled tasks went silently un-executed for an
unknown number of days, and the failure was buried mid-stdout.

This smoke test surfaces import-time failures loudly:
    - One traceback per failed module (not just the first one Celery hits)
    - A single `RuntimeError` raised after all modules have been attempted
    - The container exits non-zero, so ECS / docker-compose treats it as
      unhealthy and restarts it (visible in alarms instead of hidden in
      logs).

Usage:
    from app.core.worker_bootstrap import verify_task_modules_importable
    verify_task_modules_importable(INCLUDE_MODULES)
    celery_app = Celery(..., include=INCLUDE_MODULES)
"""

from __future__ import annotations

import importlib
import traceback
from typing import Iterable, List, Tuple

from loguru import logger


class WorkerBootstrapError(RuntimeError):
    """Raised when one or more task modules fail to import at worker boot."""


def verify_task_modules_importable(
    modules: Iterable[str],
    skip: Iterable[str] = (),
) -> None:
    """Import every module in `modules`; raise WorkerBootstrapError on failure.

    `skip` is for the calling module itself — passing your own dotted path
    avoids a redundant re-import attempt (the module that calls this
    function is, by definition, already importable).
    """
    skip_set = set(skip)
    failures: List[Tuple[str, BaseException, str]] = []
    attempted = 0

    for name in modules:
        if name in skip_set:
            continue
        attempted += 1
        try:
            importlib.import_module(name)
        except BaseException as exc:
            tb = traceback.format_exc()
            failures.append((name, exc, tb))
            logger.error(
                "WORKER BOOTSTRAP: failed to import {} — {}: {}",
                name, type(exc).__name__, exc,
            )

    if failures:
        summary_lines = [
            f"  - {name}: {type(exc).__name__}: {exc}"
            for name, exc, _ in failures
        ]
        full_tracebacks = "\n\n".join(
            f"=== {name} ===\n{tb}" for name, _, tb in failures
        )
        raise WorkerBootstrapError(
            f"{len(failures)} of {attempted} task modules failed to import.\n"
            f"Failures:\n" + "\n".join(summary_lines) + "\n\n"
            f"Full tracebacks:\n{full_tracebacks}\n\n"
            f"Refusing to start worker — beat would otherwise fire tasks "
            f"into a dead worker. Fix the import errors above and restart."
        )

    logger.info("WORKER BOOTSTRAP: all {} task modules imported cleanly", attempted)
