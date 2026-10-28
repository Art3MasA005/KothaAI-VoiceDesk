from types import SimpleNamespace as E

from agent.barge_in import BargeInTimer


def user(new, old, at):
    return E(new_state=new, old_state=old, created_at=at)


def agent(new, old, at):
    return E(new_state=new, old_state=old, created_at=at)


def test_measures_the_time_from_customer_speech_to_the_agent_stopping():
    t = BargeInTimer()
    t.on_agent_state(agent("speaking", "thinking", 10.0))
    t.on_user_state(user("speaking", "listening", 12.0))
    t.on_agent_state(agent("listening", "speaking", 12.21))
    assert t.samples_ms == [210]


def test_customer_speech_while_the_agent_is_silent_is_not_a_barge_in():
    t = BargeInTimer()
    t.on_user_state(user("speaking", "listening", 5.0))
    t.on_agent_state(agent("thinking", "listening", 5.5))
    assert t.samples_ms == []


def test_the_agent_finishing_on_its_own_is_not_counted():
    t = BargeInTimer()
    t.on_agent_state(agent("speaking", "thinking", 10.0))
    t.on_user_state(user("speaking", "listening", 11.0))
    t.on_agent_state(agent("listening", "speaking", 16.0))  # 5 s later: it just finished
    assert t.samples_ms == []


def test_each_barge_in_is_measured_separately():
    t = BargeInTimer()
    for start, stop in ((2.0, 2.3), (8.0, 8.1)):
        t.on_agent_state(agent("speaking", "thinking", start - 1))
        t.on_user_state(user("speaking", "listening", start))
        t.on_agent_state(agent("listening", "speaking", stop))
    assert t.samples_ms == [300, 100]
