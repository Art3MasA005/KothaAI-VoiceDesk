import logging
from types import SimpleNamespace as E

from agent.watchdog import ResponseWatchdog


def state(new, old, at):
    return E(new_state=new, old_state=old, created_at=at)


def test_warns_when_the_agent_stays_silent_after_the_customer(caplog):
    w = ResponseWatchdog(timeout=10)
    w.on_agent_state(state("listening", "speaking", 1.0))
    w.on_user_state(state("listening", "speaking", 5.0))
    w.check(14.0)
    assert not caplog.records
    with caplog.at_level(logging.WARNING, logger="kothabot.watchdog"):
        w.check(15.5)
        w.check(20.0)  # warns once per stall
    assert len(caplog.records) == 1 and "no agent response" in caplog.text


def test_a_prompt_answer_is_not_a_stall():
    w = ResponseWatchdog(timeout=10)
    w.on_agent_state(state("listening", "speaking", 1.0))
    w.on_user_state(state("listening", "speaking", 5.0))
    w.on_agent_state(state("thinking", "listening", 6.0))
    w.check(30.0)
    assert not w.warned and w.stalls == []


def test_recovery_time_is_measured_from_the_first_unanswered_stop():
    w = ResponseWatchdog(timeout=10)
    w.on_agent_state(state("listening", "speaking", 1.0))
    w.on_user_state(state("listening", "speaking", 5.0))
    w.check(16.0)
    w.on_user_state(state("speaking", "listening", 30.0))  # "can you hear me?"
    w.on_user_state(state("listening", "speaking", 31.0))
    w.on_agent_state(state("speaking", "listening", 45.0))
    assert w.stalls == [40.0]


def test_speech_while_the_agent_is_answering_is_ignored():
    w = ResponseWatchdog(timeout=10)
    w.on_agent_state(state("speaking", "thinking", 1.0))
    w.on_user_state(state("listening", "speaking", 2.0))  # a backchannel over the answer
    w.check(30.0)
    assert not w.warned
