import logging

from dataguard.services.events import EventBus, log_event


def test_every_listener_gets_every_event():
    first, second = [], []
    bus = EventBus()
    bus.subscribe(first.append)
    bus.subscribe(second.append)

    bus.publish("r1", "lift", "started")
    bus.publish("r1", "lift", "finished")

    assert [(e.stage, e.kind) for e in first] == [("lift", "started"), ("lift", "finished")]
    assert first == second


def test_a_failing_listener_does_not_stop_the_others(caplog):
    received = []

    def broken(event):
        raise RuntimeError("listener bug")

    bus = EventBus()
    bus.subscribe(broken)
    bus.subscribe(received.append)

    bus.publish("r1", "lift", "started")

    assert len(received) == 1
    assert "A listener failed" in caplog.text


def test_log_listener_writes_the_stage(caplog):
    bus = EventBus()
    bus.subscribe(log_event)

    with caplog.at_level(logging.INFO):
        bus.publish("r1", "validate", "finished")

    assert "run r1: validate finished" in caplog.text
