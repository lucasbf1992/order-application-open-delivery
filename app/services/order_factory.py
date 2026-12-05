"""Gera um `Order` da spec a partir de um cardápio (ARQUITETURA §8). Sem I/O de banco ou rede."""

import random
import uuid
from collections import Counter
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from app.core import clock, spec
from app.core.errors import BadRequest
from app.services import catalog

EXAMPLE_PATH = Path(__file__).parents[1] / "data" / "cardapio_exemplo.json"

_CURRENCY = "BRL"
_DELIVERERS = ("MERCHANT", "MARKETPLACE")
_PAYMENTS = {
    "CREDIT": {"type": "PREPAID", "method": "CREDIT", "brand": "VISA"},
    "CASH": {"type": "PENDING", "method": "CASH"},
    "PIX": {"type": "PREPAID", "method": "PIX"},
}
_DELIVERY_MINUTES = 20
_ADDRESS = {
    "country": "BR",
    "state": "BR-SP",
    "city": "São Paulo",
    "district": "Bela Vista",
    "street": "Avenida Paulista",
    "number": "1000",
    "complement": "Apto 42",
    "formattedAddress": "Avenida Paulista, 1000, Apto 42 - Bela Vista, São Paulo - SP, 01310-100",
    "postalCode": "01310100",
    "coordinates": {"latitude": -23.5649, "longitude": -46.6519},
}


def build_order(
    merchant: dict,
    *,
    merchant_id: str,
    order_type: str,
    display_id: str,
    app_id: str,
    delivered_by: str = "MERCHANT",
    payment: str = "CREDIT",
    delivery_fee: Decimal,
    rng: random.Random | None = None,
) -> dict:
    _check_parameters(merchant_id, display_id, delivered_by, payment, delivery_fee)
    rng = rng or random.Random()
    offers = _offers_for(merchant, order_type)
    chosen = rng.sample(offers, rng.randint(1, min(3, len(offers))))
    items = [_order_item(offer, index, rng) for index, offer in enumerate(chosen)]
    fee = _money(delivery_fee) if order_type == "DELIVERY" else Decimal(0)
    items_price = sum((_decimal(item["totalPrice"]) for item in items), Decimal(0))
    amount = items_price + fee
    created = clock.now()
    order = {
        "id": _uuid(rng),
        "type": order_type,
        "displayId": display_id,
        "sourceAppId": app_id,
        "category": "FOOD",
        "createdAt": clock.rfc3339(created),
        "lastEvent": "CREATED",
        "orderTiming": "INSTANT",
        "preparationStartDateTime": clock.rfc3339(created),
        "merchant": {"id": merchant_id, "name": merchant["basicInfo"]["name"]},
        "items": items,
        "total": {
            "itemsPrice": _price(items_price),
            "otherFees": _price(fee),
            "discount": _price(Decimal(0)),
            "orderAmount": _price(amount),
        },
        "payments": _payments(payment, amount),
        "sendPreparing": order_type == "TAKEOUT",
        "sendPickedUp": order_type == "TAKEOUT",
        "sendDelivered": order_type == "DELIVERY" and delivered_by == "MERCHANT",
        "sendTracking": False,
    }
    if fee:
        order["otherFees"] = [_delivery_fee(fee)]
    minutes = merchant["basicInfo"]["averagePreparationTime"]
    ready = created + timedelta(minutes=minutes)
    order.update(_type_block(order_type, delivered_by, ready, rng))
    spec.check("Order", order)
    return order


def _check_parameters(
    merchant_id: str, display_id: str, delivered_by: str, payment: str, delivery_fee: Decimal
) -> None:
    if not 36 <= len(merchant_id) <= 100:
        raise BadRequest("merchantId deve ter de 36 a 100 caracteres")
    if not display_id:
        raise BadRequest("displayId é obrigatório")
    if delivered_by not in _DELIVERERS:
        raise BadRequest(f"Entrega inválida: use {' ou '.join(_DELIVERERS)}")
    if payment not in _PAYMENTS:
        raise BadRequest(f"Pagamento inválido: use {', '.join(_PAYMENTS)}")
    if not delivery_fee.is_finite() or delivery_fee < 0:
        raise BadRequest("Taxa de entrega deve ser um valor maior ou igual a zero")


def _offers_for(merchant: dict, order_type: str) -> list[catalog.Offer]:
    types = catalog.offered_types(merchant)
    if order_type not in types:
        offered = ", ".join(types) or "nenhum"
        raise BadRequest(f"Tipo de pedido {order_type} não oferecido pelo cardápio ({offered})")
    if offers := catalog.eligible_offers(merchant, order_type):
        return offers
    raise BadRequest(f"Nenhum item disponível no cardápio para pedido {order_type}")


def _order_item(offer: catalog.Offer, index: int, rng: random.Random) -> dict:
    quantity = rng.randint(1, 2)
    unit_price = _money(offer.offer["price"]["value"])
    options = []
    group_totals: dict[str, list[Decimal]] = {"SUM": [], "MAX": [], "AVG": []}
    for choice_group in offer.groups:
        selected = _select(choice_group, rng)
        if not selected:
            continue
        lines = [_order_option(choice, count) for choice, count in selected]
        method = choice_group.group.get("priceMethod", "SUM")
        group_totals[method].append(sum((_decimal(o["totalPrice"]) for o in lines), Decimal(0)))
        options.extend(lines)
    options_price = _options_price(group_totals)
    line = {
        **_product(offer.item),
        "index": index,
        "quantity": quantity,
        "unitPrice": _price(unit_price),
        "originalPrice": _price(_money(offer.offer["price"]["originalValue"])),
        "optionsPrice": _price(options_price),
        "totalPrice": _price(quantity * (unit_price + options_price)),
    }
    if options:
        line["options"] = [{**option, "index": position} for position, option in enumerate(options)]
    return line


def _select(group: catalog.ChoiceGroup, rng: random.Random) -> list[tuple[catalog.Choice, int]]:
    """Escolhe entre `minPermitted` e `maxPermitted` opções, respeitando o limite de cada uma."""
    slots = [
        position
        for position, choice in enumerate(group.choices)
        for _ in range(catalog.capacity(choice.option))
    ]
    most = min(group.group["maxPermitted"], len(slots))
    count = rng.randint(max(group.group["minPermitted"], 0), most)
    chosen = Counter(rng.sample(slots, count))
    return [(group.choices[position], chosen[position]) for position in sorted(chosen)]


def _order_option(choice: catalog.Choice, quantity: int) -> dict:
    price = choice.option.get("price", {})
    unit_price = _money(price.get("value", 0))
    return {
        **_product(choice.item),
        "quantity": quantity,
        "unitPrice": _price(unit_price),
        "originalPrice": _price(_money(price.get("originalValue", unit_price))),
        "totalPrice": _price(quantity * unit_price),
    }


def _options_price(group_totals: dict[str, list[Decimal]]) -> Decimal:
    """`OptionGroup.priceMethod`: soma dos SUM + maior dos MAX + média dos AVG."""
    averaged = group_totals["AVG"]
    average = sum(averaged, Decimal(0)) / len(averaged) if averaged else Decimal(0)
    highest = max(group_totals["MAX"], default=Decimal(0))
    return _money(sum(group_totals["SUM"], Decimal(0)) + highest + average)


def _product(item: dict) -> dict:
    """Campos comuns a item e opção; o id é o do `Item` no cardápio (A6)."""
    product = {key: item[key] for key in ("id", "name", "externalCode", "unit")}
    if "ean" in item:
        product["ean"] = item["ean"]
    return product


def _delivery_fee(fee: Decimal) -> dict:
    return {
        "name": "Taxa de entrega",
        "type": "DELIVERY_FEE",
        "receivedBy": "MERCHANT",
        "price": _price(fee),
    }


def _payments(payment: str, amount: Decimal) -> dict:
    method = {"value": float(amount), "currency": _CURRENCY, **_PAYMENTS[payment]}
    if payment == "CASH":
        method["changeFor"] = float((amount // 10 + 1) * 10)
    pending = method["type"] == "PENDING"
    return {
        "prepaid": 0.0 if pending else float(amount),
        "pending": float(amount) if pending else 0.0,
        "methods": [method],
    }


def _type_block(order_type: str, delivered_by: str, ready: object, rng: random.Random) -> dict:
    if order_type == "TAKEOUT":
        return {"takeout": {"mode": "DEFAULT", "takeoutDateTime": clock.rfc3339(ready)}}
    if order_type == "INDOOR":
        return {"indoor": {"mode": "DEFAULT", "indoorDateTime": clock.rfc3339(ready)}}
    estimated = ready + timedelta(minutes=_DELIVERY_MINUTES)
    return {
        "customer": {
            "id": _uuid(rng),
            "name": "Cliente de Teste",
            "documentNumber": "12345678909",
            "phone": {"number": "11999990000"},
            "ordersCountOnMerchant": rng.randint(0, 20),
        },
        "delivery": {
            "deliveredBy": delivered_by,
            "deliveryAddress": {**_ADDRESS, "coordinates": dict(_ADDRESS["coordinates"])},
            "estimatedDeliveryDateTime": clock.rfc3339(estimated),
        },
    }


def _uuid(rng: random.Random) -> str:
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


def _money(value: Decimal | float | int) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _price(value: Decimal) -> dict:
    return {"value": float(_money(value)), "currency": _CURRENCY}


def _decimal(price: dict) -> Decimal:
    return _money(price["value"])
