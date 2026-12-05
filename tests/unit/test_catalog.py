import json

import pytest
from app.services import catalog, order_factory


@pytest.fixture
def menu() -> dict:
    return json.loads(order_factory.EXAMPLE_PATH.read_text(encoding="utf-8"))


def test_offers_follow_the_menu_of_each_service(menu):
    for order_type in ("DELIVERY", "TAKEOUT", "INDOOR"):
        offers = catalog.eligible_offers(menu, order_type)
        assert [o.offer["id"] for o in offers] == [o["id"] for o in menu["itemOffers"]]


def test_menu_without_the_requested_type(menu):
    menu["services"] = [s for s in menu["services"] if s["serviceType"] != "INDOOR"]
    assert catalog.offered_types(menu) == ["DELIVERY", "TAKEOUT"]
    assert catalog.eligible_offers(menu, "INDOOR") == []


def test_unavailable_service_is_not_offered(menu):
    menu["services"][0]["status"] = "UNAVAILABLE"
    assert "DELIVERY" not in catalog.offered_types(menu)
    assert catalog.eligible_offers(menu, "DELIVERY") == []


@pytest.mark.parametrize("entity", ["categories", "itemOffers", "items"])
def test_unavailable_entities_are_left_out(menu, entity):
    for value in menu[entity]:
        value["status"] = "UNAVAILABLE"
    assert catalog.eligible_offers(menu, "DELIVERY") == []


def test_impossible_required_group_removes_the_offer(menu):
    required = next(g for g in menu["optionGroups"] if g["minPermitted"] > 0)
    required["status"] = "UNAVAILABLE"
    remaining = {o.offer["id"] for o in catalog.eligible_offers(menu, "DELIVERY")}
    affected = {
        o["id"] for o in menu["itemOffers"] if required["id"] in o.get("optionGroupsId", [])
    }
    assert affected
    assert not remaining & affected
