"""Máquina de estados do pedido (ARQUITETURA §9). Tabela de dados, sem I/O.

O estado é o último evento de andamento; eventos de cancelamento só mudam o estado em CANCELLED.
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.core.errors import InvalidTransition

Condition = Callable[[str, dict], bool]
FINAL = ("CONCLUDED", "CANCELLED")
ACTIVE = (
    "CREATED",
    "CONFIRMED",
    "PREPARING",
    "READY_FOR_PICKUP",
    "DISPATCHED",
    "PICKED_UP",
    "DELIVERED",
)


@dataclass(frozen=True)
class Outcome:
    event_type: str
    status: str
    cancel_pending: str | None
    cancel_denied: bool


@dataclass(frozen=True)
class Rule:
    event_type: str
    sources: tuple[str, ...] = ACTIVE
    allowed: Condition = lambda _status, _order: True
    changes_status: bool = True
    # Quem precisa ter um cancelamento pendente para a ação valer.
    answers: str | None = None
    # Quem passa a ter um cancelamento pendente depois da ação.
    opens: str | None = None
    denies: bool = False


def _flag(name: str) -> Condition:
    """Ações opcionais só valem quando o pedido as pede (decisão do usuário, Q2)."""
    return lambda _status, order: order.get(name) is True


def _is_delivery(_status: str, order: dict) -> bool:
    return order["type"] == "DELIVERY"


def _marketplace(_status: str, order: dict) -> bool:
    return order.get("delivery", {}).get("deliveredBy") == "MARKETPLACE"


def _can_conclude(status: str, order: dict) -> bool:
    return status != "READY_FOR_PICKUP" or order["type"] != "DELIVERY"


RULES: dict[str, Rule] = {
    # Software Service
    "confirm": Rule("CONFIRMED", ("CREATED",)),
    "preparing": Rule("PREPARING", ("CONFIRMED",), _flag("sendPreparing")),
    "readyForPickup": Rule("READY_FOR_PICKUP", ("CONFIRMED", "PREPARING")),
    "dispatch": Rule("DISPATCHED", ("CONFIRMED", "PREPARING", "READY_FOR_PICKUP"), _is_delivery),
    "pickedUp": Rule("PICKED_UP", ("READY_FOR_PICKUP",), _flag("sendPickedUp")),
    "delivered": Rule("DELIVERED", ("DISPATCHED",), _flag("sendDelivered")),
    "requestCancellation": Rule("CANCELLATION_REQUESTED", changes_status=False, opens="SS"),
    "acceptCancellation": Rule("CANCELLED", answers="APP"),
    "denyCancellation": Rule("CANCELLED_DENIED", changes_status=False, answers="APP"),
    # App
    "conclude": Rule("CONCLUDED", ("DELIVERED", "PICKED_UP", "READY_FOR_PICKUP"), _can_conclude),
    "appDelivered": Rule("DELIVERED", ("DISPATCHED",), _marketplace),
    "appAcceptCancellation": Rule("CANCELLED", answers="SS"),
    "appDenyCancellation": Rule(
        "CANCELLATION_REQUEST_DENIED", changes_status=False, answers="SS", denies=True
    ),
    "appCancelRequest": Rule("ORDER_CANCELLATION_REQUEST", changes_status=False, opens="APP"),
    "appCancel": Rule("CANCELLED"),
}


def apply(
    action: str, *, status: str, order: dict, cancel_pending: str | None, cancel_denied: bool
) -> Outcome:
    rule = RULES[action]
    if action == "requestCancellation":
        _check_not_decided(status, cancel_denied)
    if status not in rule.sources or not rule.allowed(status, order):
        raise InvalidTransition(f"Ação {action} não permitida para o pedido em {status}")
    if rule.answers and cancel_pending != rule.answers:
        raise InvalidTransition("Não há pedido de cancelamento aguardando esta resposta")
    if rule.opens and cancel_pending:
        raise InvalidTransition("Já existe um pedido de cancelamento aguardando resposta")
    new_status = rule.event_type if rule.changes_status else status
    pending = rule.opens or (None if rule.answers else cancel_pending)
    return Outcome(
        event_type=rule.event_type,
        status=new_status,
        cancel_pending=None if new_status in FINAL else pending,
        cancel_denied=cancel_denied or rule.denies,
    )


def _check_not_decided(status: str, cancel_denied: bool) -> None:
    if status not in FINAL and not cancel_denied:
        return
    decided = "CANCELLED" if status == "CANCELLED" else "CANCELLATION_REQUEST_DENIED"
    raise InvalidTransition(
        "O cancelamento deste pedido não pode mais ser pedido", cancellationStatus=decided
    )
