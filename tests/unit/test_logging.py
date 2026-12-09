import json

from agentflow.logging import (
    configure_logging,
    get_correlation_id,
    get_logger,
    new_correlation_id,
    set_correlation_id,
)


def _last_line(capsys) -> dict:
    out = capsys.readouterr().out.strip().splitlines()
    assert out, "nothing was logged"
    return json.loads(out[-1])


def test_new_correlation_id_is_bound_and_returned():
    cid = new_correlation_id()
    assert get_correlation_id() == cid
    assert len(cid) == 12


def test_correlation_id_can_be_set_and_cleared():
    set_correlation_id("abc123")
    assert get_correlation_id() == "abc123"
    set_correlation_id(None)
    assert get_correlation_id() is None


def test_log_line_is_json_with_level_and_event(capsys):
    configure_logging("INFO")
    set_correlation_id(None)
    get_logger("t").info("hello", extra_field=1)
    payload = _last_line(capsys)
    assert payload["event"] == "hello"
    assert payload["level"] == "info"
    assert payload["extra_field"] == 1
    assert "timestamp" in payload


def test_log_line_carries_bound_correlation_id(capsys):
    configure_logging("INFO")
    set_correlation_id("wf123")
    get_logger("t").info("with-id")
    assert _last_line(capsys)["correlation_id"] == "wf123"


def test_log_line_omits_correlation_id_when_unset(capsys):
    configure_logging("INFO")
    set_correlation_id(None)
    get_logger("t").info("bare")
    assert "correlation_id" not in _last_line(capsys)


def test_request_urls_carrying_credentials_are_never_logged(caplog):
    # httpx logs "HTTP Request: GET <full url>" at INFO. SerpApi and Geoapify take
    # their key as a query parameter, so a real run wrote both keys to the log.
    import logging

    import httpx

    saved = {name: logging.getLogger(name).level for name in ("httpx", "httpcore")}
    try:
        caplog.set_level(logging.INFO)
        configure_logging("INFO")
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
        with httpx.Client(transport=transport) as client:
            client.get("https://serpapi.com/search.json", params={"api_key": "SECRET-KEY-123"})
        logged = " ".join(record.getMessage() for record in caplog.records)
        assert "SECRET-KEY-123" not in logged
        assert "api_key" not in logged
    finally:
        for name, level in saved.items():
            logging.getLogger(name).setLevel(level)


def test_the_url_loggers_stay_quiet_even_at_debug():
    import logging

    saved = {name: logging.getLogger(name).level for name in ("httpx", "httpcore")}
    try:
        configure_logging("DEBUG")
        for name in ("httpx", "httpcore"):
            assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING
    finally:
        for name, level in saved.items():
            logging.getLogger(name).setLevel(level)


def test_level_filtering_suppresses_debug(capsys):
    configure_logging("INFO")
    set_correlation_id(None)
    get_logger("t").debug("should-not-appear")
    assert capsys.readouterr().out.strip() == ""
