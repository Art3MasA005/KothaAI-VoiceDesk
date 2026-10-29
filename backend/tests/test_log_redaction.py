"""Every log record is redacted (S8), whoever logs it."""

import logging

from agent_core.redaction import install_log_redaction


def test_message_args_and_extras_are_redacted(caplog):
    install_log_redaction()
    log = logging.getLogger("some.third_party.library")
    with caplog.at_level(logging.INFO):
        log.info(
            "caller 01712345678 wrote %s with code %s",
            "rahim@example.com",
            "482913",
            extra={"note": "call 01812345678", "lk.pii.arguments": '{"phone_last4": "5678"}'},
        )
    (record,) = caplog.records
    text = record.getMessage()
    assert "01712345678" not in text and "rahim@example.com" not in text and "482913" not in text
    assert record.note == "call 01•••••••78"
    assert getattr(record, "lk.pii.arguments") == "[redacted]"


def test_loggers_created_before_install_are_covered(caplog):
    early = logging.getLogger("created.at.import.time")
    install_log_redaction()
    with caplog.at_level(logging.INFO):
        early.info("OTP is 123456")
    assert "123456" not in caplog.records[0].getMessage()


def test_install_is_idempotent():
    install_log_redaction()
    first = logging.Logger.makeRecord
    install_log_redaction()
    assert logging.Logger.makeRecord is first
