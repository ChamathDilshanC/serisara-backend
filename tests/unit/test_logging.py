"""
Module: test_logging.py

Description:
    Log redaction and format.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import json

from app.core.logging import configure_logging, get_logger


def test_sensitive_fields_are_redacted_in_json_output(capsys):
    configure_logging("INFO")
    get_logger("test").info("event", token="abc", lat=6.9, route="/v1/x")
    line = json.loads(capsys.readouterr().out)
    assert line["token"] == line["lat"] == "[redacted]"
    assert line["route"] == "/v1/x"
    assert line["level"] == "info"
