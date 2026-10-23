import time

import pytest

from ultron.app import Supervisor
from ultron.errors import ServiceError
from ultron.events import EventBus, ShutdownRequested


class FakeService:
    def __init__(self, name: str, log: list[str], fail_start: bool = False, slow_stop: float = 0.0):
        self.name = name
        self._log = log
        self._fail_start = fail_start
        self._slow_stop = slow_stop

    def start(self) -> None:
        if self._fail_start:
            raise RuntimeError(f"{self.name} cannot start")
        self._log.append(f"start {self.name}")

    def stop(self, timeout: float) -> None:
        time.sleep(self._slow_stop)
        self._log.append(f"stop {self.name}")


def test_starts_in_order_and_stops_in_reverse(bus: EventBus) -> None:
    log: list[str] = []
    supervisor = Supervisor(bus)
    supervisor.add(FakeService("a", log))
    supervisor.add(FakeService("b", log))
    supervisor.add(FakeService("c", log))

    supervisor.start()
    assert log == ["start a", "start b", "start c"]
    assert [service.name for service in supervisor.running] == ["a", "b", "c"]

    reports = supervisor.stop()
    assert log[3:] == ["stop c", "stop b", "stop a"]
    assert all(report.ok for report in reports)
    assert supervisor.running == ()


def test_failed_start_rolls_back_and_raises(bus: EventBus) -> None:
    log: list[str] = []
    supervisor = Supervisor(bus)
    supervisor.add(FakeService("a", log))
    supervisor.add(FakeService("b", log, fail_start=True))
    supervisor.add(FakeService("c", log))

    with pytest.raises(ServiceError, match="b failed to start"):
        supervisor.start()
    assert log == ["start a", "stop a"]
    assert supervisor.running == ()


def test_slow_stop_is_reported_as_a_leak(bus: EventBus) -> None:
    log: list[str] = []
    supervisor = Supervisor(bus, stop_timeout=0.05)
    supervisor.add(FakeService("slow", log, slow_stop=0.15))
    supervisor.add(FakeService("fine", log))
    supervisor.start()

    reports = {report.name: report for report in supervisor.stop()}
    assert reports["fine"].ok
    assert not reports["slow"].ok
    assert "took" in reports["slow"].error


def test_stop_exception_does_not_skip_other_services(bus: EventBus) -> None:
    class Broken(FakeService):
        def stop(self, timeout: float) -> None:
            raise OSError("device busy")

    log: list[str] = []
    supervisor = Supervisor(bus)
    supervisor.add(FakeService("first", log))
    supervisor.add(Broken("broken", log))
    supervisor.start()

    reports = {report.name: report for report in supervisor.stop()}
    assert not reports["broken"].ok
    assert "device busy" in reports["broken"].error
    assert reports["first"].ok
    assert "stop first" in log


def test_shutdown_event_sets_flag(bus: EventBus) -> None:
    supervisor = Supervisor(bus)
    assert not supervisor.stop_requested.is_set()
    bus.publish(ShutdownRequested(reason="test"))
    assert supervisor.stop_requested.is_set()


def test_rejects_objects_that_are_not_services(bus: EventBus) -> None:
    with pytest.raises(TypeError):
        Supervisor(bus).add(object())  # type: ignore[arg-type]
