"""Centralized application logging and uncaught-exception handling."""

from __future__ import annotations

import asyncio
import logging
import logging.handlers
import sys
import threading
from pathlib import Path
from typing import Callable

from paths import app_data_dir


LOG_DIR = Path(app_data_dir()) / "logs"
LOG_PATH = LOG_DIR / "qdoc.log"
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


def _level(value: str) -> int:
    return getattr(logging, value.upper(), logging.INFO)


def configure_logging(level: str = "INFO", debug: bool = False) -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    root_logger = logging.getLogger()
    root_logger.setLevel(_level(level))
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)

    formatter = logging.Formatter(LOG_FORMAT)
    file_handler = logging.handlers.RotatingFileHandler(
        LOG_PATH,
        maxBytes=1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)

    if not getattr(sys, "frozen", False) or debug:
        stream = getattr(sys, "stderr", None)
        if stream is not None:
            console_handler = logging.StreamHandler(stream)
            console_handler.setFormatter(formatter)
            root_logger.addHandler(console_handler)
    return LOG_PATH


def install_exception_hooks(
    *,
    fatal_callback: Callable[[str], None] | None = None,
) -> None:
    logger = logging.getLogger("qdoc")

    def report(message: str, exc_type: type[BaseException], value: BaseException, tb: object, show_fatal: bool) -> None:
        logger.critical(message, exc_info=(exc_type, value, tb))
        if show_fatal and fatal_callback is not None:
            fatal_callback(str(LOG_PATH))

    def excepthook(exc_type: type[BaseException], value: BaseException, tb: object) -> None:
        report("Unhandled exception on main thread", exc_type, value, tb, True)

    def thread_hook(args: threading.ExceptHookArgs) -> None:
        report(f"Unhandled exception in thread {args.thread.name}", args.exc_type, args.exc_value, args.exc_traceback, False)

    def loop_hook(loop: asyncio.AbstractEventLoop, context: dict[str, object]) -> None:
        exception = context.get("exception")
        if isinstance(exception, BaseException):
            logger.critical(
                "Unhandled asyncio exception",
                exc_info=(type(exception), exception, exception.__traceback__),
            )
        else:
            logger.critical("Unhandled asyncio error: %s", context.get("message", "unknown error"))

    sys.excepthook = excepthook
    threading.excepthook = thread_hook
    asyncio.get_event_loop_policy().get_event_loop().set_exception_handler(loop_hook)


def recent_log_lines(count: int = 20) -> list[str]:
    try:
        with LOG_PATH.open("r", encoding="utf-8", errors="replace") as log_file:
            return log_file.readlines()[-count:]
    except OSError:
        return []
