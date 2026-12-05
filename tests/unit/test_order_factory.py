import json
import random
import uuid
from decimal import Decimal

import pytest
from app.core import spec
from app.core.errors import BadRequest
from app.services import catalog, order_factory

MERCHANT_ID = str(uuid.uuid4())


@pytest.fixture
def menu():
    return json.loads(order_factory.EXAMPLE_PATH.read_text(encoding="utf-8"))


def build(menu, order_type="DELIVERY", payment="CREDIT", seed=1, **extra):
    return order_factory.build_order(
        menu,
        merchant_id=MERCHANT_ID,
        order_type=order_type,
        display_id="0001",
        app_id=str(uuid.uuid4()),
        payment=payment,
        delivery_fee=Decimal("5.00"),
        rng=random.Random(seed),
        **extra,
    )


def money(value):
    return Decimal(str(value))


def test_example_menu_follows_spec_and_offers_all_types(menu):
    assert spec.errors("Merchant", menu) == []
    assert set(catalog.offered_types(menu)) == {"DELIVERY", "TAKEOUT", "INDOOR"}


@pytest.mark.parametrize("order_type", ["DELIVERY", "TAKEOUT", "INDOOR"])
@pytest.mark.parametrize("payment", ["CREDIT", "CASH", "PIX"])
def test_orders_follow_spec_and_totals_match(menu, order_type, payment):
    for seed in range(15):
        order = build(menu, order_type, payment, seed)

        assert spec.errors("Order", order) == []
        items = sum(money(item["totalPrice"]["value"]) for item in order["items"])
        fees = sum(money(fee["price"]["value"]) for fee in order.get("otherFees", []))
        total = money(order["total"]["orderAmount"]["value"])
        assert money(order["total"]["itemsPrice"]["value"]) == items
        assert total == items + fees
        assert sum(money(m["value"]) for m in order["payments"]["methods"]) == total
        assert fees == (5 if order_type == "DELIVERY" else 0)
        for item in order["items"]:
            unit = money(item["unitPrice"]["value"]) + money(item["optionsPrice"]["value"])
            assert money(item["totalPrice"]["value"]) == money(item["quantity"]) * unit


def test_optional_flags_by_order_type(menu):
    delivery, takeout = build(menu), build(menu, "TAKEOUT")
    marketplace = build(menu, delivered_by="MARKETPLACE")

    assert (delivery["sendPreparing"], delivery["sendDelivered"]) == (False, True)
    assert (takeout["sendPreparing"], takeout["sendPickedUp"]) == (True, True)
    assert marketplace["sendDelivered"] is False


def test_price_method_example_from_spec():
    """item 25,00 + avg(5, 10) + max(15, 35) + 3 = 70,50."""
    totals = {
        "AVG": [Decimal(5), Decimal(10)],
        "MAX": [Decimal(15), Decimal(35)],
        "SUM": [Decimal(3)],
    }

    assert Decimal(25) + order_factory._options_price(totals) == Decimal("70.50")


def test_type_not_offered_is_rejected(menu):
    menu["services"] = [s for s in menu["services"] if s["serviceType"] != "INDOOR"]

    with pytest.raises(BadRequest, match="INDOOR"):
        build(menu, "INDOOR")


def test_unavailable_items_are_not_offered(menu):
    for item in menu["items"]:
        item["status"] = "UNAVAILABLE"

    assert catalog.eligible_offers(menu, "DELIVERY") == []
    with pytest.raises(BadRequest):
        build(menu)
