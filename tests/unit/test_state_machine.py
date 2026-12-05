import pytest
from app.core.errors import InvalidTransition
from app.services import state_machine

DELIVERY = {"type": "DELIVERY", "sendPreparing": False, "sendDelivered": True}
MARKETPLACE = {"type": "DELIVERY", "delivery": {"deliveredBy": "MARKETPLACE"}}
TAKEOUT = {"type": "TAKEOUT", "sendPreparing": True, "sendPickedUp": True}


def apply(action, status, order, pending=None, denied=False):
    return state_machine.apply(
        action, status=status, order=order, cancel_pending=pending, cancel_denied=denied
    )


@pytest.mark.parametrize(
    ("action", "status", "order", "event"),
    [
        ("confirm", "CREATED", DELIVERY, "CONFIRMED"),
        ("preparing", "CONFIRMED", TAKEOUT, "PREPARING"),
        ("readyForPickup", "CONFIRMED", DELIVERY, "READY_FOR_PICKUP"),
        ("readyForPickup", "PREPARING", TAKEOUT, "READY_FOR_PICKUP"),
        ("dispatch", "CONFIRMED", DELIVERY, "DISPATCHED"),
        ("dispatch", "READY_FOR_PICKUP", DELIVERY, "DISPATCHED"),
        ("pickedUp", "READY_FOR_PICKUP", TAKEOUT, "PICKED_UP"),
        ("delivered", "DISPATCHED", DELIVERY, "DELIVERED"),
        ("appDelivered", "DISPATCHED", MARKETPLACE, "DELIVERED"),
        ("conclude", "DELIVERED", DELIVERY, "CONCLUDED"),
        ("conclude", "PICKED_UP", TAKEOUT, "CONCLUDED"),
        ("conclude", "READY_FOR_PICKUP", TAKEOUT, "CONCLUDED"),
        ("appCancel", "DISPATCHED", DELIVERY, "CANCELLED"),
    ],
)
def test_valid_transitions(action, status, order, event):
    outcome = apply(action, status, order)

    assert (outcome.event_type, outcome.status) == (event, event)


@pytest.mark.parametrize(
    ("action", "status", "order"),
    [
        ("preparing", "CONFIRMED", DELIVERY),  # decisão do usuário
        ("confirm", "CONFIRMED", DELIVERY),
        ("dispatch", "CREATED", DELIVERY),
        ("dispatch", "CONFIRMED", TAKEOUT),
        ("pickedUp", "READY_FOR_PICKUP", DELIVERY),
        ("delivered", "DISPATCHED", MARKETPLACE),
        ("appDelivered", "DISPATCHED", DELIVERY),
        ("conclude", "READY_FOR_PICKUP", DELIVERY),
        ("confirm", "CANCELLED", DELIVERY),
        ("appCancel", "CONCLUDED", DELIVERY),
        ("acceptCancellation", "CREATED", DELIVERY),
    ],
)
def test_invalid_transitions(action, status, order):
    with pytest.raises(InvalidTransition):
        apply(action, status, order)


def test_cancellation_requested_by_software_service():
    asked = apply("requestCancellation", "CONFIRMED", DELIVERY)
    denied = apply("appDenyCancellation", "CONFIRMED", DELIVERY, pending="SS")

    assert (asked.status, asked.cancel_pending) == ("CONFIRMED", "SS")
    assert (denied.event_type, denied.cancel_pending, denied.cancel_denied) == (
        "CANCELLATION_REQUEST_DENIED",
        None,
        True,
    )


@pytest.mark.parametrize(
    ("status", "denied", "expected"),
    [
        ("CANCELLED", False, "CANCELLED"),
        ("CONCLUDED", False, "CANCELLATION_REQUEST_DENIED"),
        ("CONFIRMED", True, "CANCELLATION_REQUEST_DENIED"),
    ],
)
def test_decided_cancellation_reports_its_status(status, denied, expected):
    with pytest.raises(InvalidTransition) as error:
        apply("requestCancellation", status, DELIVERY, denied=denied)

    assert error.value.extra == {"cancellationStatus": expected}


def test_pending_request_blocks_another_one():
    with pytest.raises(InvalidTransition):
        apply("appCancelRequest", "CONFIRMED", DELIVERY, pending="SS")


def test_software_service_answers_app_request():
    accepted = apply("acceptCancellation", "CONFIRMED", DELIVERY, pending="APP")
    denied = apply("denyCancellation", "CONFIRMED", DELIVERY, pending="APP")

    assert (accepted.status, accepted.cancel_pending) == ("CANCELLED", None)
    assert (denied.event_type, denied.status) == ("CANCELLED_DENIED", "CONFIRMED")
