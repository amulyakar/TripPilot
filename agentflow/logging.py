"""Structured JSON logging with a request/workflow correlation id.

Every line carries `correlation_id` when one is bound, so a single workflow's
output can be pulled out of an interleaved run. Lines are JSON because the
alternative — grepping prose — stops working the moment two workflows overlap.
"""

import logging
import sys
import uuid
from contextvars import ContextVar
from typing import Any

import structlog

_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)

_CID_LENGTH = 12

#: Libraries that log full request URLs, query-string credentials included.
_URL_LOGGING_LIBRARIES = ("httpx", "httpcore")


def new_correlation_id() -> str:
    """Generate a fresh id, bind it to this context, and return it."""
    cid = uuid.uuid4().hex[:_CID_LENGTH]
    _correlation_id.set(cid)
    return cid


def set_correlation_id(cid: str | None) -> None:
    _correlation_id.set(cid)


def get_correlation_id() -> str | None:
    return _correlation_id.get()


def _add_correlation_id(_logger: Any, _name: str, event_dict: dict) -> dict:
    cid = _correlation_id.get()
    if cid:
        event_dict["correlation_id"] = cid
    return event_dict


def _level_of(name: str) -> int:
    return getattr(logging, name.upper(), logging.INFO)


def configure_logging(level: str = "INFO") -> None:
    """Install the JSON renderer and level filter.

    Safe to call more than once: logger caching is off precisely so a second
    call actually takes effect rather than handing back a logger bound to the
    previous configuration.
    """
    numeric = _level_of(level)
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=numeric)
    # httpx logs every request URL at INFO ("HTTP Request: GET https://...").
    # SerpApi and Geoapify take their key as a query parameter (api_key=, apiKey=),
    # so at INFO the key is written to the log in the clear. Keep these two quiet
    # whatever LOG_LEVEL is; the providers log their own redacted request lines.
    for noisy in _URL_LOGGING_LIBRARIES:
        logging.getLogger(noisy).setLevel(max(numeric, logging.WARNING))
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            _add_correlation_id,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str = "agentflow"):
    return structlog.get_logger(name)
