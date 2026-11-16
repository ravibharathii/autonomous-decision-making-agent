"""Make the API's own log lines visible. Logs stay content-free (Slice 2 AC-06, ADR 0003)."""

import logging
import sys
from collections.abc import Mapping

LOGGER_NAME = "study_planner_api"
LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
_HANDLER_NAME = "study_planner_api.stderr"


class LoggingConfigurationError(ValueError):
    """Raised at startup when LOG_LEVEL is invalid."""


def configure_logging(env: Mapping[str, str]) -> None:
    """Write `study_planner_api` records to stderr at LOG_LEVEL (default INFO). Idempotent.

    Only the application logger is configured, so uvicorn's own request lines are not duplicated.
    """
    level = env.get("LOG_LEVEL", "INFO").strip().upper()
    if level not in LEVELS:
        raise LoggingConfigurationError(f"LOG_LEVEL must be one of {', '.join(LEVELS)}")
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    if not any(handler.get_name() == _HANDLER_NAME for handler in logger.handlers):
        handler = logging.StreamHandler(sys.stderr)
        handler.set_name(_HANDLER_NAME)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(handler)
