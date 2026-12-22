import logging
import sys

import structlog

from .configfile import get_setting


_LOG_LEVELS = {
    "CRITICAL": logging.CRITICAL,
    "ERROR": logging.ERROR,
    "WARNING": logging.WARNING,
    "INFO": logging.INFO,
    "DEBUG": logging.DEBUG,
}

_CONFIGURED = False


def _get_renderer() -> structlog.typing.Processor:
    log_format = (get_setting("PYKJA_LOG_FORMAT") or "auto").lower().strip()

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

    level_name = (get_setting("PYKJA_LOG_LEVEL") or "WARNING").upper().strip()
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


class _LazyLogger:
    """Configures logging on first use, so importing pykja reads no settings."""

    def __init__(self, name: str | None):
        self._name = name
        self._logger: structlog.typing.FilteringBoundLogger | None = None

    def __getattr__(self, attr: str):
        if self._logger is None:
            configure_logging()
            logger = structlog.get_logger(self._name)
            if self._name is not None:
                logger = logger.bind(component=self._name)
            self._logger = logger
        return getattr(self._logger, attr)


def get_logger(name: str | None = None) -> structlog.typing.FilteringBoundLogger:
    return _LazyLogger(name)  # type: ignore[return-value]
