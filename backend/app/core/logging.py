"""Worker logs omit message arguments and tracebacks, which may contain health data."""

import json
import logging


class MinimizedWorkerFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps(
            {
                "event": "worker_log",
                "severity": record.levelname,
                "component": record.name,
                "error_type": type(record.exc_info[1]).__name__ if record.exc_info else None,
            }
        )


def configure_worker_logging(**kwargs):
    handler = logging.StreamHandler()
    handler.setFormatter(MinimizedWorkerFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.WARNING)
    for name in ["celery", "celery.task", "celery.worker", "multiprocessing"]:
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
