"""Behavioral checks for a rollout across multiple turns of a support ticket."""

from lab.canary import StickyRouter


def test_existing_stable_ticket_does_not_switch_when_rollout_increases(monkeypatch):
    router = StickyRouter()
    monkeypatch.setattr(router, "bucket", lambda session_id: 20)
    router.set_percent(5)
    assert router.assign("open-ticket") == "stable"

    # The bucket now falls in canary, but an existing ticket keeps its release.
    router.set_percent(25)
    assert router.assign("open-ticket") == "stable"
    assert router.assign("new-ticket") == "canary"
    router.set_percent(50)
    assert router.assign("open-ticket") == "stable"
    assert router.assign("new-ticket") == "canary"


def test_abort_returns_sorted_drain_list_and_preserves_open_canary_tickets():
    router = StickyRouter()
    router.set_percent(100)
    assert router.assign("ticket-z") == "canary"
    assert router.assign("ticket-a") == "canary"
    router.set_percent(0)
    assert router.assign("stable-ticket") == "stable"

    assert router.abort() == ["ticket-a", "ticket-z"]
    assert router.aborted is True
    assert router.canary_percent == 0
    assert router.assign("ticket-a") == "canary"
    assert router.assign("stable-ticket") == "stable"
    assert router.assign("after-abort") == "stable"

    # Changing the configured percentage does not silently reactivate an abort.
    router.set_percent(100)
    assert router.assign("another-new-ticket") == "stable"
    router.end_session("ticket-a")
    assert router.assign("ticket-a") == "stable"
    assert router.abort() == ["ticket-z"]


def test_closed_ticket_assignment_can_be_released_for_a_new_session():
    router = StickyRouter()
    assert router.assign("ticket") == "stable"
    router.set_percent(100)
    assert router.assign("ticket") == "stable"
    router.end_session("ticket")
    router.end_session("already-gone")
    assert router.assign("ticket") == "canary"


def test_reducing_canary_percentage_does_not_move_existing_canary():
    router = StickyRouter()
    router.set_percent(100)
    assert router.assign("open-canary") == "canary"
    router.set_percent(0)
    assert router.assign("open-canary") == "canary"
    assert router.assign("new-stable") == "stable"
