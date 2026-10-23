from ultron.events import Activity, ErrorEvent, Event, EventBus, Reply, TextInput


def test_subscribe_publish_and_unsubscribe(bus: EventBus) -> None:
    seen: list[Event] = []
    unsubscribe = bus.subscribe(TextInput, seen.append)

    assert bus.publish(TextInput(text="hi")) == 1
    assert bus.publish(Reply(text="ignored")) == 0
    assert len(seen) == 1

    unsubscribe()
    assert bus.publish(TextInput(text="again")) == 0
    assert len(seen) == 1


def test_base_class_subscription_sees_subclasses(bus: EventBus) -> None:
    seen: list[Event] = []
    bus.subscribe(Event, seen.append)
    bus.publish(TextInput(text="a"))
    bus.publish(Activity(kind="x", message="y"))
    assert [type(event) for event in seen] == [TextInput, Activity]


def test_failing_handler_is_reported_not_raised(bus: EventBus) -> None:
    errors: list[ErrorEvent] = []
    bus.subscribe(ErrorEvent, errors.append)  # type: ignore[arg-type]

    def boom(event: Event) -> None:
        raise RuntimeError("kaboom")

    bus.subscribe(TextInput, boom)
    bus.publish(TextInput(text="x"))

    assert len(errors) == 1
    assert "kaboom" in errors[0].message
    assert errors[0].source == "event_bus"


def test_failing_error_handler_does_not_recurse(bus: EventBus) -> None:
    calls = 0

    def bad_error_handler(event: Event) -> None:
        nonlocal calls
        calls += 1
        raise RuntimeError("still broken")

    bus.subscribe(ErrorEvent, bad_error_handler)
    bus.publish(ErrorEvent(message="first"))
    assert calls == 1


def test_events_are_immutable() -> None:
    event = Reply(text="x")
    try:
        event.text = "y"  # type: ignore[misc]
    except AttributeError:
        return
    raise AssertionError("Reply should be frozen")
