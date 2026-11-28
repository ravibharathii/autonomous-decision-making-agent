"""The API's own log lines (plan_created, explainer_fallback) must be visible at INFO."""

import logging

import pytest

from study_planner_api.logging_config import LoggingConfigurationError, configure_logging


@pytest.fixture
def app_logger() -> logging.Logger:
    logger = logging.getLogger("study_planner_api")
    saved = (logger.level, list(logger.handlers), logger.propagate)
    logger.handlers.clear()
    yield logger
    logger.setLevel(saved[0])
    logger.handlers[:] = saved[1]
    logger.propagate = saved[2]


def test_info_lines_are_written_to_stderr_by_default(
    app_logger: logging.Logger, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging({})
    app_logger.info("plan_created correlation_id=abc")

    err = capsys.readouterr().err
    assert "INFO study_planner_api plan_created correlation_id=abc" in err


def test_configuring_twice_does_not_duplicate_lines(
    app_logger: logging.Logger, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging({})
    configure_logging({})
    app_logger.info("once")

    assert capsys.readouterr().err.count("once") == 1


def test_log_level_can_be_raised(
    app_logger: logging.Logger, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging({"LOG_LEVEL": "warning"})
    app_logger.info("hidden")
    app_logger.warning("shown")

    err = capsys.readouterr().err
    assert "hidden" not in err and "shown" in err


def test_invalid_log_level_stops_startup(app_logger: logging.Logger) -> None:
    with pytest.raises(LoggingConfigurationError, match="LOG_LEVEL"):
        configure_logging({"LOG_LEVEL": "loud"})
