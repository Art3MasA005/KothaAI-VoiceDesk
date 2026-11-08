"""Private credential intake preserves unrelated configuration and never echoes secrets."""

import pytest
from dotenv import dotenv_values

from backend.app.services.telephony_setup import SetupError
from scripts import twilio_setup


def test_account_intake_preserves_existing_env_and_hides_token(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(twilio_setup, "ROOT", tmp_path)
    env = tmp_path / ".env"
    env.write_text("EXISTING_KEY='keep-me'\n", encoding="utf-8")
    sid = "AC" + "a" * 32
    token = "private-account-token"
    monkeypatch.setattr("builtins.input", lambda _: sid)
    monkeypatch.setattr(twilio_setup.getpass, "getpass", lambda _: token)
    twilio_setup.configure_account()
    values = dotenv_values(env)
    assert values["EXISTING_KEY"] == "keep-me"
    assert values["TWILIO_ACCOUNT_SID"] == sid and values["TWILIO_AUTH_TOKEN"] == token
    assert values["CALLING_PROVIDER"] == "twilio"
    assert token not in capsys.readouterr().out


def test_malformed_account_id_does_not_write_any_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(twilio_setup, "ROOT", tmp_path)
    env = tmp_path / ".env"
    env.write_text("EXISTING_KEY='keep-me'\n", encoding="utf-8")
    before = env.read_bytes()
    monkeypatch.setattr("builtins.input", lambda _: "wrong-account")
    monkeypatch.setattr(twilio_setup.getpass, "getpass", lambda _: "private-token")
    with pytest.raises(SetupError, match="INVALID_ACCOUNT_CONFIGURATION"):
        twilio_setup.configure_account()
    assert env.read_bytes() == before


def test_sip_intake_keeps_account_token_and_hides_password(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(twilio_setup, "ROOT", tmp_path)
    env = tmp_path / ".env"
    env.write_text("TWILIO_AUTH_TOKEN='keep-account-token'\n", encoding="utf-8")
    answers = iter(["TK" + "b" * 32, "+12025550123", "test-sip-user"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr(twilio_setup.getpass, "getpass", lambda _: "private-sip-password")
    twilio_setup.configure_trunk()
    values = dotenv_values(env)
    assert values["TWILIO_AUTH_TOKEN"] == "keep-account-token"
    assert values["TWILIO_SIP_PASSWORD"] == "private-sip-password"
    assert "private-sip-password" not in capsys.readouterr().out


def test_newline_injection_cannot_write_another_env_key(tmp_path, monkeypatch):
    monkeypatch.setattr(twilio_setup, "ROOT", tmp_path)
    with pytest.raises(SetupError, match="INVALID_CONFIGURATION_VALUE"):
        twilio_setup.save_values({"TWILIO_AUTH_TOKEN": "token\nEXTRA_KEY=bad"})
    assert not (tmp_path / ".env").exists()
