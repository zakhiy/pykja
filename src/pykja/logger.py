import logging
import os
import sys

import structlog


_LOG_LEVELS = {
    "CRITICAL": logging.CRITICAL,
    "ERROR": logging.ERROR,
    "WARNING": logging.WARNING,
    "INFO": logging.INFO,
    "DEBUG": logging.DEBUG,
}

_CONFIGURED = False


def _get_renderer() -> structlog.typing.Processor:
    log_format = os.getenv("PYKJA_LOG_FORMAT", "auto").lower().strip()

    if log_format == "json":
        return structlog.processors.JSONRenderer()
    if log_format == "console":
        return structlog.dev.ConsoleRenderer()
    if sys.stderr.isatty():
        return structlog.dev.ConsoleRenderer()
    return structlog.processors.KeyValueRenderer(sort_keys=True)


def configure_logging() -> None:
    global _CONFIGURED

    if _CONFIGURED:
        return

    level_name = os.getenv("PYKJA_LOG_LEVEL", "WARNING").upper().strip()
    level = _LOG_LEVELS.get(level_name, logging.WARNING)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.StackInfoRenderer(),
            structlog.dev.set_exc_info,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _get_renderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )

    _CONFIGURED = True


def get_logger(name: str | None = None) -> structlog.typing.FilteringBoundLogger:
    configure_logging()
    logger = structlog.get_logger(name)
    if name is not None:
        return logger.bind(component=name)
    return logger
